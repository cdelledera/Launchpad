"""In-process test transport for node:test. No sockets or provider credentials."""
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from launchpad.app import application
from launchpad.db import initialize
from launchpad.jobs import tick
from tests.apify_fixtures import mock_apify

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        os.environ.update(LAUNCHPAD_REQUIRE_CREDITS="0",APIFY_TOKEN="",APIFY_BACKUP_TOKENS="",LAUNCHPAD_DATA=str(Path(folder)/"data"),LAUNCHPAD_KEY_DIR=str(Path(folder)/"keys"),
                          DATABASE_URL="",LAUNCHPAD_ORIGIN="",LAUNCHPAD_MASTER_KEY="",LAUNCHPAD_MASTER_KEY_FILE="")
        initialize()
        with mock_apify():
            for line in sys.stdin:
                req=json.loads(line); payload=req.get("body","").encode()
                path,_,query=req["path"].partition("?")
                env={"PATH_INFO":path,"QUERY_STRING":query,"REQUEST_METHOD":req["method"],"HTTP_HOST":"127.0.0.1:8800",
                     "REMOTE_ADDR":"127.0.0.1","CONTENT_LENGTH":str(len(payload)),"CONTENT_TYPE":"application/json",
                     "HTTP_ORIGIN":"http://127.0.0.1:8800","HTTP_COOKIE":req.get("cookie",""),"wsgi.input":io.BytesIO(payload)}
                for k,v in req["headers"].items(): env["HTTP_"+k.upper().replace("-","_")]=v
                for _ in range(25):
                    if not tick(): break
                result=[]
                output=b"".join(application(env,lambda status,headers:result.extend([int(status.split()[0]),dict(headers)])))
                print(json.dumps({"status":result[0],"headers":result[1],"data":json.loads(output)}),flush=True)
