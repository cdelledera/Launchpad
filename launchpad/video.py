"""Private media ingestion, reproducible edits and asynchronous CPU rendering."""
import json
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from .db import data_dir, db, dump, uid
from . import export_store
from .jobs import submit
from .security import Problem, demand
from .workspace import bounded_text, owned

LIMIT=100*1024*1024
FONT_PATHS={"Sans":["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf","/System/Library/Fonts/Supplemental/Arial.ttf"],
            "Bold":["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf","/System/Library/Fonts/Supplemental/Arial Bold.ttf"],
            "Serif":["/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf","/System/Library/Fonts/Supplemental/Georgia.ttf"]}

def directory(ws):
    demand(re.fullmatch("[a-f0-9]{32}",ws),"Invalid workspace.",400)
    folder=data_dir()/"media"/ws
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    return folder

def binaries():
    demand(shutil.which("ffmpeg") and shutil.which("ffprobe"),"Install FFmpeg and FFprobe to use the video editor.",503)

def ingest_asset(d,ws,stream,length,name):
    binaries()
    demand(32<=length<=LIMIT,"Choose an MP4, MOV or WebM file up to 100 MB.",413)
    folder=directory(ws)
    used=sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    demand(used+length<2*1024**3,"This workspace has reached its 2 GB media limit.",413)
    item=uid(); path=folder/(item+".media"); thumb=folder/(item+".jpg")
    try:
        with path.open("xb") as f:
            head=stream.read(min(32,length))
            demand(head[4:8]==b"ftyp" or head.startswith(bytes.fromhex("1a45dfa3")),"Unsupported video container.")
            f.write(head); left=length-len(head)
            while left:
                block=stream.read(min(65536,left)); demand(block,"Incomplete upload.")
                f.write(block); left-=len(block)
        info=subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,webm",
                             "-show_streams","-show_format","-of","json",str(path)],capture_output=True,timeout=20,check=True)
        data=json.loads(info.stdout); streams=data["streams"]
        video=next((s for s in streams if s.get("codec_type")=="video" and not s.get("disposition",{}).get("attached_pic")),None)
        dur=float(data["format"].get("duration",0))
        demand(video and 0<dur<=900 and 0<video.get("width",0)<=4096 and 0<video.get("height",0)<=4096,"Video limit is 15 minutes and 4096 pixels per side.")
        subprocess.run(["ffmpeg","-v","error","-nostdin","-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,webm",
                        "-i",str(path),"-frames:v","1","-vf","scale=240:-2","-y",str(thumb)],capture_output=True,timeout=25,check=True)
        d.run("INSERT INTO assets VALUES(?,?,?,?,?,?,?)",(item,ws,name[:150] or "Video",dur,int(any(s["codec_type"]=="audio" for s in streams)),length,time.time()))
    except Exception as exc:
        path.unlink(missing_ok=True); thumb.unlink(missing_ok=True)
        if isinstance(exc,Problem): raise
        raise Problem(422,"Unable to decode this video.") from None
    return {"id":item,"duration":dur}

def number(b,k,default,low,high):
    n=b.get(k,default)
    demand(isinstance(n,(int,float)) and not isinstance(n,bool) and math.isfinite(n) and low<=n<=high,f"Invalid {k} setting.")
    return n

def timeline(d,ws,b):
    clips=b.get("clips",[]); overlays=b.get("overlays",[])
    demand(isinstance(clips,list) and len(clips)<=20 and isinstance(overlays,list) and len(overlays)<=12,"Use up to 20 clips and 12 overlays.")
    cleaned=[]; duration=0
    for c in clips:
        asset=owned(d,"assets",ws,c.get("asset"))
        a=number(c,"start",0,0,asset["duration"])
        end=number(c,"end",asset["duration"],a,asset["duration"]+.001)
        demand(end-a>=.1,"Clips must be at least 0.1 seconds.")
        cleaned.append(dict(asset=asset["id"],start=a,end=end,volume=number(c,"volume",1,0,2)))
        duration+=end-a
    demand(duration<=300,"The edited timeline limit is five minutes.")
    aspect=b.get("aspect","9:16"); resolution=b.get("resolution",720); intensity=b.get("intensity","Low")
    demand(aspect in ("9:16","1:1","16:9") and resolution in (480,720,1080) and intensity in ("Low","Medium","High"),"Choose a valid export preset.")
    layers=[]
    for o in overlays:
        text=bounded_text(o,"text",300); style=o.get("style","Subtitle"); font=o.get("font","Sans")
        demand(text and style in ("Subtitle","Bold","Hook","Snapchat","Outline","Panel") and font in FONT_PATHS,"Check the overlay style and text.")
        a=number(o,"start",0,0,300); end=number(o,"end",duration,a,300)
        demand(end>a and end<=duration+.001,"Place overlays inside the timeline.")
        color=o.get("color","#ffffff")
        demand(re.fullmatch("#[A-Fa-f0-9]{6}",color),"Invalid text color.")
        layers.append(dict(text=text,style=style,font=font,color=color,start=a,end=end,
                           size=number(o,"size",44,14,120),x=number(o,"x",.5,0,1),y=number(o,"y",.8,0,1)))
    variants=number(b,"variations",1,1,10)
    demand(type(variants) is int,"Choose a whole number of exports.")
    return dict(clips=cleaned,overlays=layers,aspect=aspect,resolution=resolution,intensity=intensity,variations=variants,
                zoom=number(b,"zoom",1,1,2),x=number(b,"x",.5,0,1),y=number(b,"y",.5,0,1),
                brightness=number(b,"brightness",0,-.3,.3),contrast=number(b,"contrast",1,.5,1.5),
                saturation=number(b,"saturation",1,0,2),attribution=bounded_text(b,"attribution",200),
                remove_private=b.get("remove_private",True) is not False)

def save_timeline(d,ws,b,item=None):
    data=timeline(d,ws,b); name=bounded_text(b,"name",80) or "Untitled edit"
    if item:
        owned(d,"timelines",ws,item)
        d.run("UPDATE timelines SET name=?,data=?,updated=? WHERE id=? AND ws=?",(name,dump(data),time.time(),item,ws))
    else:
        item=uid(); d.run("INSERT INTO timelines VALUES(?,?,?,?,?)",(item,ws,name,dump(data),time.time()))
    return {"id":item}

def queue_render(d,ws,item):
    binaries(); row=owned(d,"timelines",ws,item); cfg=json.loads(row["data"])
    demand(cfg["clips"],"Add a clip first.")
    demand(d.one("SELECT COUNT(*) n FROM jobs WHERE ws=? AND kind='render' AND status IN ('Queued','Running')",(ws,))["n"]<2,
           "Two renders are already queued.",429)
    cfg.update(timeline_id=item,seed=int(uid()[:12],16),object_bucket=os.getenv("LAUNCHPAD_EXPORT_BUCKET",""))
    return {"id":submit(d,ws,"render",row["name"],cfg)}

def dimensions(cfg):
    side=cfg["resolution"]
    long=round(side*16/9/2)*2
    return {"9:16":(side,long),"1:1":(side,side),"16:9":(long,side)}[cfg["aspect"]]

def overlay_image(layer,w,h,path):
    from PIL import Image,ImageDraw,ImageFont
    image=Image.new("RGBA",(w,h)); draw=ImageDraw.Draw(image)
    paths=FONT_PATHS["Bold" if layer["style"] in ("Hook","Bold") else layer["font"]]
    font=ImageFont.truetype(next((p for p in paths if Path(p).exists()),"DejaVuSans.ttf"),max(10,round(layer["size"]*w/720)))
    lines=[]
    for paragraph in layer["text"].splitlines():
        line=""
        for word in paragraph.split():
            if line and draw.textlength(line+" "+word,font=font)>w*.9:
                lines.append(line); line=""
            line=(line+" "+word).strip()
        lines.append(line)
    text="\n".join(lines); xy=(w*layer["x"],h*layer["y"])
    bbox=draw.multiline_textbbox(xy,text,font=font,anchor="mm",align="center")
    if layer["style"] in ("Panel","Snapchat"):
        x0,top,x1,bottom=bbox
        if layer["style"]=="Snapchat": x0,x1=0,w
        draw.rectangle((x0-8,top-6,x1+8,bottom+6),fill=(0,0,0,170))
    draw.multiline_text(xy,text,font=font,anchor="mm",align="center",fill=layer["color"],stroke_fill="black",
                        stroke_width=3 if layer["style"] in ("Bold","Outline","Hook") else 1)
    image.save(path)

def render_job(job):
    ws=job["ws"]; cfg=json.loads(job["config"]); folder=directory(ws); item=job["id"]
    w,h=dimensions(cfg); started=time.monotonic(); finished=0
    def heartbeat():
        with db() as d:
            row=d.one("SELECT canceled,owner FROM jobs WHERE id=?",(item,))
            demand(row and row["owner"]==job["owner"] and not row["canceled"],"Render canceled.",409)
            d.run("UPDATE jobs SET lease=? WHERE id=? AND owner=?",(time.time()+240,item,job["owner"]))
        demand(time.monotonic()-started<1800,"Render exceeded the 30-minute limit.",408)
    def run(args):
        heartbeat()
        proc=subprocess.Popen(["ffmpeg","-hide_banner","-loglevel","error","-nostdin","-y",*args],stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            while proc.poll() is None:
                try: proc.wait(timeout=1)
                except subprocess.TimeoutExpired: heartbeat()
            demand(proc.returncode==0,"FFmpeg could not render this edit.",422)
        finally:
            if proc.poll() is None:
                proc.kill(); proc.wait()
    try:
        with tempfile.TemporaryDirectory(dir=folder,prefix="edit-") as tmp:
            scratch=Path(tmp)
            for i,layer in enumerate(cfg["overlays"]): overlay_image(layer,w,h,scratch/f"text{i}.png")
            for idx in range(cfg["variations"]):
                heartbeat()
                dst=folder/f"{item}-{idx+1}.mp4"
                if dst.exists():
                    if cfg.get("object_bucket"):
                        export_store.upload(cfg["object_bucket"],ws,item,idx+1,dst)
                    finished+=1
                    continue
                rand=random.Random(cfg["seed"]+idx); strength={"Low":.025,"Medium":.06,"High":.12}[cfg["intensity"]] if idx else 0
                zoom=cfg["zoom"]+rand.uniform(0,strength); x=max(0,min(1,cfg["x"]+rand.uniform(-strength,strength)))
                light=cfg["brightness"]+rand.uniform(-strength/3,strength/3)
                sw,sh=round(w*zoom/2)*2,round(h*zoom/2)*2
                vf=f"scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={w}:{h}:(iw-ow)*{x}:(ih-oh)*{cfg['y']},setsar=1,fps=30,eq=brightness={light}:contrast={cfg['contrast']}:saturation={cfg['saturation']},format=yuv420p"
                for j,c in enumerate(cfg["clips"]):
                    with db() as d: asset=owned(d,"assets",ws,c["asset"])
                    args=["-ss",str(c["start"]),"-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,webm","-i",str(folder/(asset["id"]+".media"))]
                    if not asset["has_audio"]: args+=["-f","lavfi","-i","anullsrc=cl=stereo:r=48000"]
                    run(args+["-t",str(c["end"]-c["start"]),"-map","0:v:0","-map","0:a:0" if asset["has_audio"] else "1:a:0",
                              "-vf",vf,"-af",f"volume={c['volume']},apad","-c:v","libx264","-threads","2","-preset","veryfast","-c:a","aac",
                              "-ar","48000","-ac","2","-map_metadata","-1" if cfg["remove_private"] else "0",str(scratch/f"seg{j}.mp4")])
                # The concat manifest contains only internally generated relative basenames.
                (scratch/"segments.txt").write_text("".join(f"file 'seg{j}.mp4'\n" for j in range(len(cfg["clips"]))))
                args=["-f","concat","-safe","1","-i",str(scratch/"segments.txt")]
                filters=[]; prev="0:v"
                for j,layer in enumerate(cfg["overlays"]):
                    args+=["-i",str(scratch/f"text{j}.png")]
                    filters.append(f"[{prev}][{j+1}:v]overlay=0:0:enable='between(t,{layer['start']},{layer['end']})'[v{j}]"); prev=f"v{j}"
                if filters: args+=["-filter_complex",";".join(filters),"-map",f"[{prev}]","-map","0:a","-c:v","libx264","-threads","2","-c:a","copy"]
                else: args+=["-c","copy"]
                tmpfile=scratch/"output.mp4"
                run(args+["-map_metadata","-1" if cfg["remove_private"] else "0","-metadata","artist="+cfg["attribution"],
                          "-movflags","+faststart",str(tmpfile)])
                os.replace(tmpfile,dst)
                if cfg.get("object_bucket"):
                    export_store.upload(cfg["object_bucket"],ws,item,idx+1,dst)
                finished+=1
                with db() as d: d.run("UPDATE jobs SET saved=? WHERE id=? AND owner=?",(finished,item,job["owner"]))
        status,note="Complete",f"{finished} exports. Processing time {time.monotonic()-started:.1f} seconds."
    except Exception as exc:
        status="Canceled" if isinstance(exc,Problem) and exc.status==409 else "Failed"
        note=str(exc) if isinstance(exc,Problem) else "Video processing failed. Check FFmpeg, Pillow and available disk space."
    with db() as d:
        d.run("UPDATE jobs SET status=?,note=?,saved=?,finished=?,lease=0,owner=NULL WHERE id=? AND owner=?",
              (status,note,finished,time.time(),item,job["owner"]))
