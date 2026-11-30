"""Private S3 export storage. The server chooses buckets; the browser sees a local download route."""
import re
from .security import Problem, demand

def object_key(ws,job,variant):
    demand(re.fullmatch(r"[a-f0-9]{32}",ws) and re.fullmatch(r"[a-f0-9]{32}",job) and 1<=variant<=10,
           "Unknown export.",404)
    return f"launchpad/exports/{ws}/{job}/{variant}.mp4"

def client():
    try:
        import boto3
        return boto3.client("s3")
    except Exception:
        raise Problem(503,"Configure the private S3 export client and task role.") from None

def upload(bucket,ws,job,variant,path):
    key=object_key(ws,job,variant); service=client()
    try:
        with path.open("rb") as stream:
            service.put_object(Bucket=bucket,Key=key,Body=stream,ContentType="video/mp4",ServerSideEncryption="AES256",IfNoneMatch="*")
    except Exception as exc:
        if getattr(exc,"response",{}).get("Error",{}).get("Code") not in ("PreconditionFailed","412"):
            raise Problem(502,"Private export upload failed. Check the configured S3 role.") from None

def download(bucket,ws,job,variant,byte_range=None):
    args={"Bucket":bucket,"Key":object_key(ws,job,variant)}
    if byte_range:
        demand(re.fullmatch(r"bytes=(?:\d+-\d*|-\d+)",byte_range),"Invalid byte range.",416)
        args["Range"]=byte_range
    try:
        result=client().get_object(**args)
    except Exception as exc:
        code=getattr(exc,"response",{}).get("Error",{}).get("Code")
        if code in ("NoSuchKey","404"): raise Problem(404,"Export no longer exists.") from None
        if code in ("InvalidRange","416"): raise Problem(416,"Range outside file.") from None
        raise Problem(502,"Private export download unavailable.") from None
    headers=[("Content-Type","video/mp4"),("Content-Length",str(result["ContentLength"])),("Accept-Ranges","bytes"),
             ("Content-Disposition",f'attachment; filename="Launchpad-{variant}.mp4"')]
    if result.get("ContentRange"): headers.append(("Content-Range",result["ContentRange"]))
    def blocks():
        stream=result["Body"]
        try:
            while chunk:=stream.read(65536): yield chunk
        finally:
            stream.close()
    return 206 if result.get("ContentRange") else 200,headers,blocks()

def discard(bucket,ws,job,count):
    if not bucket or not count: return
    items=[{"Key":object_key(ws,job,n)} for n in range(1,count+1)]
    try:
        result=client().delete_objects(Bucket=bucket,Delete={"Objects":items,"Quiet":True})
        if result.get("Errors"): raise ValueError("partial deletion")
    except Exception:
        raise Problem(502,"Private export deletion incomplete. Retry before deleting the record.") from None
