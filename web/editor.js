import {$,$$,S,esc,fmt,date,api,ensureUser,on,page,render,head,panel,empty,badge,field,area,select,checked,button,form,dialog,closeDialog,notify,ask,fault} from "./ui.js";
const defaults=()=>({name:"Untitled edit",clips:[],overlays:[],aspect:"9:16",resolution:720,intensity:"Low",variations:1,zoom:1,x:.5,y:.5,brightness:0,contrast:1,saturation:1,attribution:"",remove_private:true});
let edit=defaults(),project=null,studio={assets:[],projects:[],jobs:[]},undo=[],redo=[],selected=0,playIndex=0,drag=null,drawerTimer=null,scope=null;
const copy=v=>JSON.parse(JSON.stringify(v));
function checkpoint(){undo.push(copy(edit));if(undo.length>50)undo.shift();redo=[]}
function ref(id){return studio.assets.find(a=>a.id===id)}
function duration(){return edit.clips.reduce((a,c)=>a+c.end-c.start,0)}
function length(s){return Math.floor(s/60)+":"+Math.floor(s%60).toString().padStart(2,"0")}
function shiftClip(from,to){if(to<0||to>=edit.clips.length||from===to)return;checkpoint();edit.clips.splice(to,0,edit.clips.splice(from,1)[0]);selected=to;redraw()}
function redraw(){if($("#video-work"))$("#video-work").innerHTML=editorBody()}
function num(label,name,value,min,max,step){return field(label,name,value,"number",`min="${min}" max="${max}" step="${step}"`)}
function timelineUI(){const clips=edit.clips.map((c,i)=>`<div class="clip" draggable="true" data-clip="${i}"><img src="/api/assets/${c.asset}/thumbnail" alt=""><div><strong>${esc(ref(c.asset)?.name||"Clip")}</strong><div class="meta">${fmt(c.start)}s to ${fmt(c.end)}s</div></div>${button("Edit clip","edit-clip",i,"small")}${i?button("Earlier","move-earlier",i,"small"):""}${i+1<edit.clips.length?button("Later","move-later",i,"small"):""}</div>`).join("");
  return `<div class="card-head"><span class="hint">${edit.clips.length} clips · ${length(duration())}</span><div class="actions">${button("Undo","video-undo","","small")}${button("Redo","video-redo","","small")}</div></div><div class="tools">${clips||empty("The timeline is empty","Upload a video, then add a clip to your timeline.")}</div>`;
}
function editorBody(){
 const clips=edit.clips,recentExports=studio.jobs.map(j=>`<article class="record"><div class="card-head"><strong>${esc(j.name)}</strong>${badge(j.status,true)}</div><p class="hint">${j.saved} / ${j.config.variations} exports · ${esc(j.note)}</p><div class="actions">${Array.from({length:j.saved},(_,i)=>`<a class="button small" download href="/api/exports/${j.id}/${i+1}">Download ${i+1}</a>`).join("")}${["Queued","Running"].includes(j.status)?button("Cancel","cancel-render",j.id,"small"):button("Delete exports","delete-render",j.id,"quiet small")}</div></article>`).join("");
 return `<div class="columns"><div class="stack">${panel("Timeline",`<div class="tools">${field("Project name","video-name",edit.name)}
  ${clips.length?`<div class="player" id="player-wrap" style="aspect-ratio:${edit.aspect.replace(":","/")};height:300px"><video id="edit-preview" preload="metadata" playsinline></video><div id="live-text"></div></div><div class="actions">${button("Play timeline","play-timeline")}${button("Pause","pause-timeline")}</div>`:""}${timelineUI()}</div>`)}
  ${panel("Text overlays",`<div class="tools">${edit.overlays.map((o,i)=>`<div class="record"><strong>${esc(o.text)}</strong><p class="hint">${o.start}s to ${o.end}s · ${esc(o.style)}</p>${button("Edit","edit-overlay",i,"small")}${button("Remove","remove-overlay",i,"small")}</div>`).join("")||empty("No text overlays")}${button("Add text","edit-overlay")}</div>`)}
  ${panel("Reframe and export",`<div class="tools"><div class="grid2">${select("Aspect ratio","v-aspect",["9:16","1:1","16:9"],edit.aspect)}${select("Short edge (pixels)","v-resolution",[480,720,1080],edit.resolution)}</div>
  <div class="grid3">${num("Zoom","v-zoom",edit.zoom,1,2,.01)}${num("Horizontal position (0–1)","v-x",edit.x,0,1,.01)}${num("Vertical position (0–1)","v-y",edit.y,0,1,.01)}</div>
  <div class="grid3">${num("Brightness","v-brightness",edit.brightness,-.3,.3,.01)}${num("Contrast","v-contrast",edit.contrast,.5,1.5,.01)}${num("Saturation","v-saturation",edit.saturation,0,2,.01)}</div>
  <div class="grid2"><label class="field">Export variations <output id="var-count">${edit.variations}</output><input type="range" name="v-variations" min="1" max="10" value="${edit.variations}"></label>${select("Variation intensity","v-intensity",["Low","Medium","High"],edit.intensity)}</div>
  <p class="hint">The first export follows your edit. Additional versions vary zoom, horizontal crop and brightness using a saved seed.</p>
  ${field("Attribution / rights credit","v-attribution",edit.attribution)}${checked("Strip optional private metadata","v-remove_private",edit.remove_private)}
  <div class="actions">${button("Save project","save-video")}${button("Queue export","render-video","","primary")}</div></div>`)}</div>
  <div class="rail">${panel("Source videos",`<div class="tools"><label class="field">Video file<input type="file" id="upload-video" accept="video/mp4,video/quicktime,video/webm"></label>${checked("I own this video or have permission to edit and distribute it.","rights")}${button("Upload original","upload-video")}<p class="hint">MP4, MOV or WebM. Up to 100 MB and 15 minutes.</p></div>
  ${studio.assets.map(a=>`<div class="record"><strong>${esc(a.name)}</strong><p class="hint">${fmt(a.duration)}s</p>${button("Add clip","add-clip",a.id,"small")}</div>`).join("")}`)}
  ${panel("Saved projects",studio.projects.map(p=>`<div class="record"><strong>${esc(p.name)}</strong><p class="hint">${date(p.updated)}</p>${button("Open project","open-project",p.id,"small")}</div>`).join("")||empty("No saved projects"))}
  ${panel("Render queue",recentExports||empty("No renders queued"))}</div></div>`.replace(/^\+/gm,"");
}
page("editor",async()=>{const identity=S.user?.csrf||"";if(scope!==identity){edit=defaults();project=null;undo=[];redo=[];scope=identity}
 studio=S.user?await api("studio"):{assets:[],projects:[],jobs:[]};schedule();return head("Video Editor","Trim, arrange and export videos you own or have permission to edit.",button("New project","new-video"))+'<div id="video-work">'+editorBody()+'</div>'});
function schedule(){clearTimeout(drawerTimer);if(!studio.jobs.some(j=>["Running","Queued"].includes(j.status)))return;
 drawerTimer=setTimeout(async()=>{if(S.route!=="editor"||!S.user)return;try{studio=await api("studio");const player=$("#edit-preview");if(!player||player.paused)redraw();schedule()}catch(e){fault(e)}},2500)}
document.addEventListener("change",e=>{if(!e.target.closest("#video-work"))return;const n=e.target.name;if(n==="video-name"){checkpoint();edit.name=e.target.value}
 if(!n?.startsWith("v-"))return;const k=n.slice(2);checkpoint();edit[k]=e.target.type==="checkbox"?e.target.checked:["aspect","intensity","attribution"].includes(k)?e.target.value:Number(e.target.value);
 if(k==="variations")$("#var-count").textContent=edit.variations;if(k==="aspect"&&$("#player-wrap"))$("#player-wrap").style.aspectRatio=edit.aspect.replace(":","/")});
on("upload-video",async()=>{const file=$("#upload-video").files[0];if(!file||!$('[name="rights"]').checked)throw Error("Choose a video and confirm editing rights.");if(file.size>100*1024**2)throw Error("Choose a file under 100 MB.");
 await ensureUser();const r=await fetch("/api/assets",{method:"POST",headers:{"X-Launchpad":"1","X-CSRF-Token":S.user.csrf,"X-Edit-Rights":"yes","X-Filename":encodeURIComponent(file.name),"Content-Type":file.type||"application/octet-stream"},body:file});
 const out=await r.json();if(!r.ok)throw Error(out.error);scope=S.user.csrf;studio=await api("studio");redraw();notify("Original uploaded.")});
on("add-clip",id=>{checkpoint();edit.clips.push({asset:id,start:0,end:ref(id).duration,volume:1});redraw()});
on("edit-clip",id=>{const c=edit.clips[Number(id)];selected=Number(id);dialog("Trim or split clip",`<form class="tools" id="clip-form">${num("Start (seconds)","start",c.start,0,ref(c.asset).duration,.001)}${num("End (seconds)","end",c.end,0,ref(c.asset).duration,.001)}
 ${num("Volume (0 = mute)","volume",c.volume,0,2,.01)}${num("Split at source second","split",(c.start+c.end)/2,c.start,c.end,.001)}<div class="actions">${button("Apply trim","commit-clip","","primary")}${button("Split","split-clip")}${button("Remove clip","remove-clip","","danger")}</div></form>`)});
on("commit-clip",async()=>{const c=edit.clips[selected];const f=form($("#clip-form")),a=Number(f.start),b=Number(f.end),v=Number(f.volume);
 if(a<0||b-a<.1||b>ref(c.asset).duration+.001||v<0||v>2)throw Error("Check clip bounds and volume.");checkpoint();Object.assign(c,{start:a,end:b,volume:v});await closeDialog();redraw()});
on("split-clip",async()=>{const c=edit.clips[selected];const t=Number($("#clip-form").elements.split.value);if(t-c.start<.1||c.end-t<.1)throw Error("Place the split at least 0.1 seconds inside the clip.");checkpoint();edit.clips.splice(selected,1,{...c,end:t},{...c,start:t});await closeDialog();redraw()});
on("remove-clip",async()=>{checkpoint();edit.clips.splice(selected,1);await closeDialog();redraw()});
on("move-earlier",id=>shiftClip(+id,+id-1));on("move-later",id=>shiftClip(+id,+id+1));
document.addEventListener("dragstart",e=>{const el=e.target.closest("[data-clip]");if(el)drag=Number(el.dataset.clip)});document.addEventListener("dragover",e=>{if(e.target.closest("[data-clip]"))e.preventDefault()});
document.addEventListener("drop",e=>{const el=e.target.closest("[data-clip]");if(el&&drag!=null){e.preventDefault();shiftClip(drag,Number(el.dataset.clip));drag=null}});
on("video-undo",()=>{if(!undo.length)return;redo.push(copy(edit));edit=undo.pop();redraw()});on("video-redo",()=>{if(!redo.length)return;undo.push(copy(edit));edit=redo.pop();redraw()});
on("edit-overlay",id=>{if(!edit.clips.length)throw Error("Add a clip first.");const o=id===""?{text:"",style:"Subtitle",font:"Sans",size:44,color:"#ffffff",x:.5,y:.8,start:0,end:Math.min(3,duration())}:edit.overlays[+id];
 dialog("Text overlay",`<form id="overlay-form" class="tools">${area("Overlay, hook or ending text","text",o.text)}<div class="grid2">${select("Style","style",["Subtitle","Bold","Hook","Snapchat","Outline","Panel"],o.style)}${select("Font","font",["Sans","Bold","Serif"],o.font)}</div>
 <div class="grid2">${field("Color","color",o.color,"color")}${num("Font size","size",o.size,14,120,1)}${num("Horizontal (0–1)","x",o.x,0,1,.01)}${num("Vertical (0–1)","y",o.y,0,1,.01)}
 ${num("Start time","start",o.start,0,duration(),.001)}${num("End time","end",o.end,0,duration(),.001)}</div>${button("Save overlay","commit-overlay",id,"primary")}</form>`)});
on("commit-overlay",async id=>{const f=$("#overlay-form");if(!f.reportValidity())return;const o=form(f);for(const k of ["size","x","y","start","end"])o[k]=Number(o[k]);if(!o.text.trim()||o.end<=o.start)throw Error("Add overlay text and a positive time span.");checkpoint();if(id==="")edit.overlays.push(o);else edit.overlays[+id]=o;await closeDialog();redraw()});
on("remove-overlay",id=>{checkpoint();edit.overlays.splice(+id,1);redraw()});
async function save(){await ensureUser();const p=await api("timelines"+(project?"/"+project:""),project?"PUT":"POST",edit);project=p.id;scope=S.user.csrf;studio=await api("studio");return project}
on("save-video",async()=>{await save();redraw();notify("Project saved.")});
on("render-video",async()=>{const id=await save();await api("timelines/"+id+"/render","POST");studio=await api("studio");redraw();schedule();notify("Render queued.")});
on("cancel-render",id=>ask("Cancel this render?",async()=>{await api("jobs/"+id+"/cancel","POST");schedule()}));
on("delete-render",id=>ask("Delete these rendered files?",async()=>{await api("jobs/"+id,"DELETE");studio=await api("studio");redraw()}));
on("open-project",id=>{const p=studio.projects.find(v=>v.id===id);edit={...copy(p.data),name:p.name};project=p.id;undo=[];redo=[];redraw()});
on("new-video",()=>{project=null;edit=defaults();undo=[];redo=[];redraw()});
function playClip(i){const player=$("#edit-preview");if(!player||i>=edit.clips.length)return;playIndex=i;const c=edit.clips[i];player.src="/api/assets/"+c.asset;
 player.volume=Math.min(1,c.volume);player.style.objectPosition=edit.x*100+"% "+edit.y*100+"%";player.style.transform="scale("+edit.zoom+")";player.style.filter=`brightness(${1+edit.brightness}) contrast(${edit.contrast}) saturate(${edit.saturation})`;
 player.onloadedmetadata=()=>{player.currentTime=c.start;player.play().catch(fault)};const next=()=>{player.onended=null;player.ontimeupdate=null;player.pause();playClip(i+1)};
 player.onended=next;player.ontimeupdate=()=>{if(player.currentTime>=c.end-.04){next();return}const t=edit.clips.slice(0,i).reduce((v,k)=>v+k.end-k.start,0)+player.currentTime-c.start;
 $("#live-text").innerHTML=edit.overlays.filter(o=>t>=o.start&&t<=o.end).map(o=>`<span class="preview-text" style="left:${o.x*100}%;top:${o.y*100}%;color:${o.color};font-size:${o.size/720*$("#player-wrap").clientWidth}px;background:${["Panel","Snapchat"].includes(o.style)?"#0009":"transparent"}">${esc(o.text)}</span>`).join("")}}
on("play-timeline",()=>playClip(0));on("pause-timeline",()=>$("#edit-preview")?.pause());
