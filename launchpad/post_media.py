"""Serve media from saved observations without disclosing upstream URLs or keys."""
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import HTTPSHandler, Request, build_opener
from .db import ROOT
from .providers import NoRedirect, provider_tls_context, safe_link
from .security import Problem, demand

DOMAINS = ("cdninstagram.com", "fbcdn.net", "instagram.com", "tiktok.com", "tiktokcdn.com",
           "tiktokcdn-us.com", "tiktokcdn-eu.com", "tiktokv.com", "tiktokv.us", "ibytedtos.com",
           "byteoversea.com", "muscdn.com", "apifyusercontent.com")
MAX_BYTES = 256 * 1024 * 1024


def media_url(value):
    if not safe_link(value):
        return ""
    u = urlsplit(value)
    try:
        if u.port not in (None, 443):
            return ""
    except ValueError:
        return ""
    host = u.hostname.lower()
    if host in ("api.apify.com", "api.apifyusercontent.com"):
        return value if re.fullmatch(r"/v2/key-value-stores/[^/]+/records/[^/]+", u.path) else ""
    return value if any(host == d or host.endswith("." + d) for d in DOMAINS) else ""


def assets(post):
    coming = [(c.get("kind"), media_url(c.get("url"))) for c in post.get("media_items", []) if isinstance(c,dict)]
    items = list(dict.fromkeys((k, u) for k, u in coming if k in ("image","video") and u))
    thumb, audio = media_url(post.get("thumbnail")), media_url(post.get("audio_url"))
    if not items:
        video = media_url(post.get("video_url"))
        if video:
            items = [("video", video)]
        elif thumb and post.get("media") in ("Image","Carousel","Slideshow"):
            items = [("image", thumb)]
    return items, thumb, audio


def present(post):
    items, thumb, audio = assets(post)
    video = any(k == "video" for k, _ in items)
    sample = post.get("mode") == "demo"
    sample_video = sample and post.get("media") in ("Video","Reel")
    base = "/api/post-media/" + post["snapshot_id"] + "/"
    post["downloads"] = {name: base+name for name, available in (
        ("post", sample or items), ("thumbnail", sample or thumb or items),
        ("audio", sample_video or audio or video)) if available}
    for k in ("audio_url","video_url","media_items","thumbnail"):
        post.pop(k, None)
    post["thumbnail"] = base+"preview" if "thumbnail" in post["downloads"] else ""
    return post


def record_in_store(url, store):
    u = urlsplit(url)
    match = re.fullmatch(r"/v2/key-value-stores/([A-Za-z0-9]+)/records/([^/]+)",u.path)
    if u.scheme != "https" or u.netloc != "api.apify.com" or not match or match[1] != store:
        return False
    key = unquote(match[2])
    return key not in (".","..") and bool(re.fullmatch(r"[A-Za-z0-9._~-]+",key))


def fetch_file(url, target, room, authorization=None):
    opener = build_opener(NoRedirect(), HTTPSHandler(context=provider_tls_context()))
    authorize_url = None
    for _ in range(5):
        demand(media_url(url), "This media host is unavailable.", 422)
        try:
            headers = {"User-Agent":"Launchpad/1.0"}
            if authorize_url == url and authorization and record_in_store(url,authorization[0]):
                headers["Authorization"] = "Bearer " + authorization[1]()
            with opener.open(Request(url, headers=headers), timeout=20) as res, target.open("wb") as dest:
                size = 0
                while chunk := res.read(65536):
                    size += len(chunk)
                    demand(size <= room, "The media exceeds the download size limit.", 413)
                    dest.write(chunk)
                demand(size > 0, "The provider returned an empty media file.", 422)
            return
        except HTTPError as exc:
            if exc.code in (401,403) and authorization and authorize_url != url and record_in_store(url,authorization[0]):
                authorize_url = url
                continue
            if exc.code in (301,302,303,307,308) and exc.headers.get("Location"):
                authorize_url = None
                url = urljoin(url, exc.headers["Location"])
                continue
            raise Problem(410, "Media link expired or unavailable. Run a fresh scrape to refresh the link.") from None
        except (URLError, OSError):
            raise Problem(502, "The media provider could not complete the download.") from None
    raise Problem(502, "Too many media redirects.")


def file_type(path):
    with path.open("rb") as f:
        h = f.read(48)
    if h.startswith(bytes.fromhex("ffd8ff")): return "image/jpeg", "jpg"
    if h.startswith(bytes.fromhex("89504e47")): return "image/png", "png"
    if h.startswith(b"GIF8"): return "image/gif", "gif"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP": return "image/webp", "webp"
    if h[4:8] == b"ftyp":
        if h[8:12] in (b"avif", b"avis"): return "image/avif", "avif"
        if h[8:12] in (b"M4A ", b"M4B "): return "audio/mp4", "m4a"
        return "video/mp4", "mp4"
    if h.startswith(bytes.fromhex("1a45dfa3")): return "video/webm", "webm"
    if h.startswith(b"OggS"): return "audio/ogg", "ogg"
    if h.startswith(b"ID3") or len(h)>1 and h[0]==255 and h[1]&224==224: return "audio/mpeg", "mp3"
    raise Problem(422, "The provider returned an unsupported media file.")


def convert(source, target, audio):
    demand(shutil.which("ffmpeg"), "Install FFmpeg to extract this media.", 503)
    opts = ["-map","0:a:0","-vn","-c:a","libmp3lame"] if audio else ["-map","0:v:0","-frames:v","1","-vf","scale=640:-2"]
    try:
        subprocess.run(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file,pipe",
                        "-format_whitelist","mov,matroska,webm,mp3,aac,ogg","-i",str(source),*opts,"-y",str(target)],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=100)
    except (subprocess.SubprocessError,OSError):
        raise Problem(422, "No downloadable audio track was found." if audio else "No thumbnail was available.") from None


def prepare(post, kind, tmp, authorization=None):
    items, thumb, audio = assets(post)
    movie = next((u for k,u in items if k=="video"), "")
    if post.get("mode") == "demo":
        video = post.get("media") in ("Video","Reel")
        demand(kind != "audio" or video, "This sample has no audio.", 404)
        ext = "mp3" if kind == "audio" else "mp4" if kind == "post" and video else "jpg"
        return ROOT/"demo-media"/("sample."+ext)
    if kind == "post" and len(items) > 1:
        output = tmp/"post.zip"
        room = MAX_BYTES
        with zipfile.ZipFile(output, "w") as archive:
            for i,(media_kind, url) in enumerate(items):
                source = tmp/"part"
                fetch_file(url, source, room, authorization)
                mime, ext = file_type(source)
                demand(mime.startswith(media_kind+"/"), "Unexpected post media type.", 422)
                room -= source.stat().st_size
                archive.write(source, f"{i+1:02}.{ext}")
        return output
    if kind == "audio":
        candidates = (audio, movie)
    elif kind == "thumbnail":
        candidates = (thumb, next((u for k,u in items if k=="image"), ""), movie)
    else:
        candidates = (items[0][1] if items else "",)
    urls = list(dict.fromkeys(url for url in candidates if url))
    demand(urls, "The scraper did not return this media.", 404)
    source = tmp/"source"
    for url in urls:
        try:
            fetch_file(url, source, MAX_BYTES, authorization)
            break
        except Problem as exc:
            if url == urls[-1] or exc.status != 410:
                raise
    mime, ext = file_type(source)
    if mime.startswith("video/") and kind in ("audio","thumbnail"):
        target = tmp/("track.mp3" if kind=="audio" else "cover.jpg")
        convert(source,target,kind=="audio")
        return target
    expected = {"audio": ("audio/",), "thumbnail": ("image/",), "post": ("video/","image/")}
    demand(mime.startswith(expected[kind]), "The expected media type is unavailable.", 422)
    return source.rename(tmp/("media."+ext))


def download(payload, kind, authorization=None):
    demand(kind in ("preview","thumbnail","post","audio"), "Unknown download.", 404)
    post = json.loads(payload)
    temp = tempfile.TemporaryDirectory(prefix="launchpad-download-")
    try:
        path = prepare(post,"thumbnail" if kind=="preview" else kind,Path(temp.name),authorization)
        mime, ext = ("application/zip","zip") if path.suffix==".zip" else file_type(path)
        stream = path.open("rb")
        headers = [("Content-Type",mime),("Content-Length",str(path.stat().st_size))]
        name = re.sub(r"[^A-Za-z0-9_.-]", "_", post["handle"]+"-"+post["external_id"])[:100]
        if kind != "preview":
            headers.append(("Content-Disposition",f'attachment; filename="{name}-{kind}.{ext}"'))
    except BaseException:
        temp.cleanup()
        raise
    def chunks():
        try:
            while block := stream.read(65536):
                yield block
        finally:
            stream.close()
            temp.cleanup()
    return 200, headers, chunks()
