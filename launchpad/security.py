import base64
import hashlib
import hmac
import os
import re
import secrets
import subprocess
import tempfile
import time
from http.cookies import SimpleCookie
from pathlib import Path
from .db import ROOT, data_dir, dump, uid
from . import credential_files

GUEST_DAYS = 180

class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status

def demand(condition, message, status=400):
    if not condition:
        raise Problem(status, message)

def rate(d, bucket, maximum, seconds):
    window = int(time.time() // seconds)
    key = hashlib.sha256(f"{bucket}:{window}".encode()).hexdigest()
    d.run("DELETE FROM throttles WHERE expires<?",(time.time(),))
    row = d.one("INSERT INTO throttles VALUES(?,1,?) ON CONFLICT(id) DO UPDATE SET n=throttles.n+1 RETURNING n",
                (key,(window+1)*seconds))
    demand(row["n"]<=maximum, "Too many requests. Try again later.", 429)

def password_hash(password, salt):
    return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**17,r=8,p=1,maxmem=192*1024*1024).hex()

def account(d, email, password, create=False, guest=False):
    email = str(email or "").strip().lower()
    if not guest:
        demand(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) and len(email)<=254, "Enter a valid email.")
        demand(isinstance(password,str) and 1<=len(password)<=256, "Enter your password.")
    if create or guest:
        demand(guest or len(password)>=12,"Use at least 12 characters for your password.")
        user, ws, salt = uid(), uid(), secrets.token_hex(16)
        token = None if guest else salt + ":" + password_hash(password,salt)
        added = d.run("INSERT INTO users VALUES(?,?,?,?,?) ON CONFLICT(email) DO NOTHING",
                      (user,None if guest else email,token,int(guest),time.time()))
        demand(added.rowcount, "Unable to create an account with these details.",409)
        d.run("INSERT INTO spaces VALUES(?,?)",(ws,"Practice workspace" if guest else "Creator workspace"))
        d.run("INSERT INTO members VALUES(?,?,'owner')",(user,ws))
    else:
        row=d.one("SELECT * FROM users WHERE email=?",(email,))
        salt, stored = row["password_hash"].split(":") if row else ("00"*16,"00"*64)
        good = hmac.compare_digest(password_hash(password,salt),stored)
        demand(row and good, "Email or password is incorrect.",401)
        user=row["id"]
    raw=secrets.token_urlsafe(32)
    d.run("INSERT INTO sessions VALUES(?,?,?)",(digest(raw),user,time.time()+86400*(GUEST_DAYS if guest else 7)))
    return raw

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def cookie_token(cookie, name="lp_session"):
    jar=SimpleCookie()
    try:
        jar.load(cookie or "")
        return jar[name].value
    except (KeyError,ValueError):
        return None

def session(d, cookie, name="lp_session"):
    raw=cookie_token(cookie,name)
    if not raw: return None
    row=d.one("""SELECT u.id,u.email,u.guest,m.ws FROM sessions s JOIN users u ON u.id=s.user_id
                 JOIN members m ON m.user_id=u.id WHERE s.digest=? AND s.expires>?""",(digest(raw),time.time()))
    if row:
        row.update(csrf=digest("csrf:"+raw),digest=digest(raw))
    return row

def private_value(target, size):
    """Install once atomically so concurrent first-use requests see identical bytes."""
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as temp:
            temp.write(secrets.token_bytes(size))
            tmp=Path(temp.name)
        try:
            try:
                os.link(tmp,target)
            except FileExistsError:
                pass
        finally:
            tmp.unlink()
    if target.is_symlink() or target.stat().st_mode & 0o077:
        raise RuntimeError("Private key files require owner-only permissions.")
    value=target.read_bytes()
    if len(value)!=size:
        raise RuntimeError("Invalid local key material.")
    return value

def key_material():
    supplied=os.getenv("LAUNCHPAD_MASTER_KEY")
    path = os.getenv("LAUNCHPAD_MASTER_KEY_FILE")
    if supplied or path:
        raw=base64.b64decode((supplied or Path(path).read_text()).strip(),validate=True)
        if len(raw)!=32:
            raise RuntimeError("Invalid master key configuration.")
        return raw
    if os.getenv("LAUNCHPAD_ORIGIN","").startswith("https://"):
        raise RuntimeError("Configure a separate production master key.")
    home=data_dir()
    legacy=home/"master.key"
    if legacy.is_file():
        return private_value(legacy,32)
    archive=credential_files.private_root()/"vault-keys"
    secrets_dir=Path(os.getenv("LAUNCHPAD_KEY_DIR",archive)).resolve()
    if secrets_dir.is_relative_to(ROOT) or secrets_dir.is_relative_to(home):
        raise RuntimeError("Use a master key directory outside the repository and database folders.")
    secrets_dir.mkdir(mode=0o700,parents=True,exist_ok=True)
    if secrets_dir.stat().st_mode & 0o077:
        raise RuntimeError("The secret directory requires owner-only permissions.")
    vault_id=private_value(home/"vault.id",16).hex()
    return private_value(secrets_dir/(vault_id+".key"),32)

def vault(op, value, ws, item):
    key=key_material()
    aad=f"launchpad:apify:{ws}:{item}".encode()
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        # Standard Node crypto provides the same AES-GCM format for offline local development.
        payload=dump({"operation":op,"key":base64.b64encode(key).decode(),
                      "aad":aad.decode(),"value":value})
        result=subprocess.run(["node",str(ROOT/"launchpad/vault.mjs")],input=payload,
                              capture_output=True,text=True,timeout=5)
        if result.returncode:
            raise RuntimeError("Credential vault unavailable.")
        return result.stdout
    if op=="seal":
        iv=secrets.token_bytes(12)
        return base64.b64encode(iv+AESGCM(key).encrypt(iv,value.encode(),aad)).decode()
    data=base64.b64decode(value,validate=True)
    return AESGCM(key).decrypt(data[:12],data[12:],aad).decode()

def key_info(d, ws):
    rows=d.all("SELECT id,label,created FROM credentials WHERE ws=? AND provider='apify' ORDER BY created,id",(ws,))
    return [dict(row,role="Primary" if i==0 else f"Backup {i}") for i,row in enumerate(rows)]

def add_key(d, user, label, value):
    demand(isinstance(value,str) and re.fullmatch(r"[A-Za-z0-9._~-]{12,300}",value),"Enter a valid Apify token.")
    label=str(label or "Apify key").strip()[:60] or "Apify key"
    demand(value not in label and not re.search(r"apify_api_",label,re.I),"Use a label without a token.")
    d.run("UPDATE spaces SET name=name WHERE id=?",(user["ws"],))
    demand(len(key_info(d,user["ws"]))<10,"Remove an existing key before adding another.")
    item=uid()
    cipher=vault("seal",value,user["ws"],item)
    credential_files.install(d,user["ws"],item,cipher)
    d.run("INSERT INTO credentials VALUES(?,?,?,?,?,?)",(item,user["ws"],"apify",label,credential_files.FILE_MARKER,time.time()))
    d.audit(user["ws"],"credential.add")
    return {"id":item}
