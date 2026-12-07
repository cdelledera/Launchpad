import {$,$$,S,esc,fmt,date,api,ensureUser,on,page,render,head,panel,empty,badge,field,area,select,checked,button,form,dialog,closeDialog,notify,ask,fault} from "./ui.js";
const defaults=()=>({name:"Untitled edit",clips:[],overlays:[],aspect:"9:16",resolution:720,intensity:"Low",variations:1,zoom:1,x:.5,y:.5,brightness:0,contrast:1,saturation:1,attribution:"",remove_private:true});
let edit=defaults(),project=null,studio={assets:[],projects:[],jobs:[]},undo=[],redo=[],selected=0,playIndex=0,drag=null,drawerTimer=null,scope=null,playhead=0;
const copy=v=>JSON.parse(JSON.stringify(v));
function checkpoint(){undo.push(copy(edit));if(undo.length>50)undo.shift();redo=[]}
function ref(id){return studio.assets.find(a=>a.id===id)}
function duration(){return edit.clips.reduce((a,c)=>a+(c.end-c.start),0)}
function length(s){return Math.floor(s/60)+":"+Math.floor(s%60).toString().padStart(2,"0")}
function offset(i){return edit.clips.slice(0,i).reduce((sum,c)=>sum+(c.end-c.start),0)}
function clipIndex(time){
  let end=0;
  for(const [i,c] of edit.clips.entries()){end+=c.end-c.start;if(time<end-.00001)return i}
  return Math.max(0,edit.clips.length-1);
}
function shiftClip(from,to){
  if(to<0||to>=edit.clips.length||from===to)return;
  checkpoint();edit.clips.splice(to,0,edit.clips.splice(from,1)[0]);selected=to;playhead=offset(to);redraw();
}
function redraw(){
  const root=$("#video-work");if(!root)return;
  selected=Math.min(Math.max(0,selected),Math.max(0,edit.clips.length-1));
  playhead=Math.min(Math.max(0,playhead),duration());
  root.innerHTML=editorBody();if(edit.clips.length)previewAt(playhead,false);
}
function num(label,name,value,min,max,step){return field(label,name,value,"number",`min="${min}" max="${max}" step="${step}"`)}
function timelineUI(){
  const total=duration(),percent=t=>total?t/total*100:0;
  const scale=total<=15?1:total<=55?5:total<=140?10:30;
  const ticks=[];
  for(let t=0;t<=total&&total;t+=scale)ticks.push(`<span style="left:${percent(t)}%">${length(t)}</span>`);
  const clips=edit.clips.map((c,i)=>`<button type="button" class="timeline-clip ${selected===i?"selected":""}" data-clip="${i}" aria-pressed="${selected===i}" aria-label="Select clip ${i+1}: ${esc(ref(c.asset)?.name)}" style="width:${percent(c.end-c.start)}%"><img src="/api/assets/${c.asset}/thumbnail" alt="" draggable="false"><span>${esc(ref(c.asset)?.name||"Clip")}<small>${fmt(c.end-c.start)}s</small></span></button>`).join("");
  const layers=edit.overlays.map(o=>`<span class="timeline-overlay" style="left:${percent(o.start)}%;width:${percent(o.end-o.start)}%" title="${esc(o.text)}">${esc(o.text)}</span>`).join("");
  return `<div class="timeline-tools"><div class="actions">${button("Undo","video-undo","","small")}${button("Redo","video-redo","","small")}</div>
    <div class="actions">${edit.clips.length?button("Trim","edit-clip",selected,"small")+button("Cut range","cut-range","","small")+button("Split at playhead","split-playhead","","small")+button("Delete clip","delete-selected","","small danger"):""}</div><output id="timeline-clock">${fmt(playhead)}s / ${fmt(total)}s</output></div>
    ${total?`<label class="scrub-control">Playhead<input aria-label="Timeline playhead" type="range" id="timeline-seek" min="0" max="${total}" step=".01" value="${playhead}"></label>
    <div class="track-scroll"><div class="track-canvas" style="min-width:max(100%,${Math.ceil(total*22)}px)">
    <div class="track-ruler" data-seek-track>${ticks.join("")}</div><div class="video-track">${clips}</div>
    ${layers?`<div class="text-track">${layers}</div>`:""}<i id="timeline-cursor" style="left:${percent(playhead)}%"></i></div></div>
    <div class="card-head"><span class="hint">Clip ${selected+1} of ${edit.clips.length} · Drag clips to reorder</span><div class="actions">${button("Move earlier","move-earlier",selected,"small")}${button("Move later","move-later",selected,"small")}</div></div>`:empty("Your timeline is empty","Add a source video to start editing.")}`;
}
function editorBody(){
 const clips=edit.clips,recentExports=studio.jobs.map(j=>`<article class="record"><div class="card-head"><strong>${esc(j.name)}</strong>${badge(j.status,true)}</div><p class="hint">${j.saved} / ${j.config.variations} exports · ${esc(j.note)}</p><div class="actions">${Array.from({length:j.saved},(_,i)=>`<a class="button small" download href="/api/exports/${j.id}/${i+1}">Download ${i+1}</a>`).join("")}${["Queued","Running"].includes(j.status)?button("Cancel","cancel-render",j.id,"small"):button("Delete exports","delete-render",j.id,"quiet small")}</div></article>`).join("");
 return `<div class="studio-layout"><div class="studio-preview">${panel("Preview",`<div class="tools">${field("Project name","video-name",edit.name)}
  ${clips.length?`<div class="player" id="player-wrap" style="aspect-ratio:${edit.aspect.replace(":","/")}"><video id="edit-preview" preload="metadata" playsinline poster="/api/assets/${clips[clipIndex(playhead)].asset}/thumbnail"></video><div id="live-text"></div></div><div class="actions">${button("Play timeline","play-timeline")}${button("Pause","pause-timeline")}</div>`:'<div class="empty-preview">Preview</div>'}</div>`)}</div>
  <div class="studio-timeline">${panel("Timeline",timelineUI())}</div><div class="studio-inspector stack">
  ${panel("Text overlays",`<div class="tools">${edit.overlays.map((o,i)=>`<div class="record"><strong>${esc(o.text)}</strong><p class="hint">${o.start}s to ${o.end}s · ${esc(o.style)}</p>${button("Edit","edit-overlay",i,"small")}${button("Remove","remove-overlay",i,"small")}</div>`).join("")||empty("No text overlays")}${button("Add text","edit-overlay")}</div>`)}
  ${panel("Reframe and export",`<div class="tools"><div class="grid2">${select("Aspect ratio","v-aspect",["9:16","1:1","16:9"],edit.aspect)}${select("Short edge (pixels)","v-resolution",[480,720,1080],edit.resolution)}</div>
  <div>${button("Randomize framing","random-reframe","","small")}</div><div class="grid3">${num("Zoom","v-zoom",edit.zoom,1,2,.01)}${num("Horizontal position (0–1)","v-x",edit.x,0,1,.01)}${num("Vertical position (0–1)","v-y",edit.y,0,1,.01)}</div>
  <div class="grid3">${num("Brightness","v-brightness",edit.brightness,-.3,.3,.01)}${num("Contrast","v-contrast",edit.contrast,.5,1.5,.01)}${num("Saturation","v-saturation",edit.saturation,0,2,.01)}</div>
  <div class="grid2"><label class="field">Export variations <output id="var-count">${edit.variations}</output><input type="range" name="v-variations" min="1" max="10" value="${edit.variations}"></label>${select("Variation intensity","v-intensity",["Low","Medium","High"],edit.intensity)}</div>
  <p class="hint">The first export follows your edit. Additional versions vary zoom, horizontal crop and brightness using a saved seed.</p>
  ${field("Attribution / rights credit","v-attribution",edit.attribution)}${checked("Strip optional private metadata","v-remove_private",edit.remove_private)}
  <div class="actions">${button("Save project","save-video")}${button("Queue export","render-video","","primary")}</div></div>`)}</div>
  <div class="studio-library stack">${panel("Source videos",`<div class="tools"><label class="field">Video file<input type="file" id="upload-video" accept="video/mp4,video/quicktime,video/webm"></label>${checked("I own this video or have permission to edit and distribute it.","rights")}${button("Upload original","upload-video")}<p class="hint">MP4, MOV or WebM. Up to 100 MB and 15 minutes.</p></div>
  ${studio.assets.map(a=>`<div class="record"><strong>${esc(a.name)}</strong><p class="hint">${fmt(a.duration)}s</p>${button("Add clip","add-clip",a.id,"small")}</div>`).join("")}`)}
  ${panel("Saved projects",studio.projects.map(p=>`<div class="record"><strong>${esc(p.name)}</strong><p class="hint">${date(p.updated)}</p>${button("Open project","open-project",p.id,"small")}</div>`).join("")||empty("No saved projects"))}
  ${panel("Render queue",recentExports||empty("No renders queued"))}</div></div>`.replace(/^\+/gm,"");
}
page("editor",async()=>{const identity=S.user?.csrf||"";if(scope!==identity){edit=defaults();project=null;undo=[];redo=[];scope=identity}
 studio=S.user?await api("studio"):{assets:[],projects:[],jobs:[]};schedule();if(edit.clips.length&&typeof requestAnimationFrame==="function")requestAnimationFrame(()=>{if(S.route==="editor")previewAt(playhead,false)});return head("Video Editor","Trim, arrange and export videos you own or have permission to edit.",button("New project","new-video"))+'<div id="video-work">'+editorBody()+'</div>'});
function schedule(){clearTimeout(drawerTimer);if(!studio.jobs.some(j=>["Running","Queued"].includes(j.status)))return;
 drawerTimer=setTimeout(async()=>{if(S.route!=="editor"||!S.user)return;try{studio=await api("studio");const player=$("#edit-preview");if(!player||player.paused)redraw();schedule()}catch(e){fault(e)}},2500)}
function textSetting(input){
  if(input.name==="video-name")return "name";
  if(input.name==="v-attribution")return "attribution";
}
document.addEventListener("input",e=>{
  const input=e.target,key=textSetting(input);
  if(!key||!input.closest("#video-work"))return;
  if(!input.dataset.editing){checkpoint();input.dataset.editing="1"}
  edit[key]=input.value;
});
document.addEventListener("focusout",e=>{if(textSetting(e.target))delete e.target.dataset.editing});
document.addEventListener("change",e=>{if(!e.target.closest("#video-work")||textSetting(e.target))return;const n=e.target.name;
 if(!n?.startsWith("v-"))return;const k=n.slice(2);checkpoint();edit[k]=e.target.type==="checkbox"?e.target.checked:["aspect","intensity","attribution"].includes(k)?e.target.value:Number(e.target.value);
 if(k==="variations")$("#var-count").textContent=edit.variations;if(k==="aspect"&&$("#player-wrap"))$("#player-wrap").style.aspectRatio=edit.aspect.replace(":","/");if($("#edit-preview"))stylePreview($("#edit-preview"))});
on("upload-video",async()=>{const file=$("#upload-video").files[0];if(!file||!$('[name="rights"]').checked)throw Error("Choose a video and confirm editing rights.");if(file.size>100*1024**2)throw Error("Choose a file under 100 MB.");
 await ensureUser();const r=await fetch("/api/assets",{method:"POST",headers:{"X-Launchpad":"1","X-CSRF-Token":S.user.csrf,"X-Edit-Rights":"yes","X-Filename":encodeURIComponent(file.name),"Content-Type":file.type||"application/octet-stream"},body:file});
 const out=await r.json();if(!r.ok)throw Error(out.error);scope=S.user.csrf;studio=await api("studio");redraw();notify("Original uploaded.")});
on("add-clip",id=>{
  if(edit.clips.length>=20)throw Error("This project supports up to 20 clips.");
  checkpoint();playhead=duration();selected=edit.clips.length;edit.clips.push({asset:id,start:0,end:ref(id).duration,volume:1});redraw();
});
on("random-reframe",()=>{
  checkpoint();const span={Low:.15,Medium:.28,High:.45}[edit.intensity]||.15;
  const draw=(a,b)=>Math.round((a+Math.random()*(b-a))*100)/100;
  edit.zoom=draw(1.03,1+span);edit.x=draw(.5-span,.5+span);edit.y=draw(.5-span,.5+span);
  redraw();
});
on("edit-clip",id=>{const c=edit.clips[Number(id)];selected=Number(id);dialog("Trim or split clip",`<form class="tools" id="clip-form">${num("Start (seconds)","start",c.start,0,ref(c.asset).duration,.001)}${num("End (seconds)","end",c.end,0,ref(c.asset).duration,.001)}
 ${num("Volume (0 = mute)","volume",c.volume,0,2,.01)}${num("Split at source second","split",(c.start+c.end)/2,c.start,c.end,.001)}<div class="actions">${button("Apply trim","commit-clip","","primary")}${button("Split","split-clip")}${button("Remove clip","remove-clip","","danger")}</div></form>`)});
on("commit-clip",async()=>{const c=edit.clips[selected];const f=form($("#clip-form")),a=Number(f.start),b=Number(f.end),v=Number(f.volume);
 if(a<0||b-a<.1||b>ref(c.asset).duration+.001||v<0||v>2)throw Error("Check clip bounds and volume.");checkpoint();Object.assign(c,{start:a,end:b,volume:v});fitOverlays();playhead=offset(selected);await closeDialog();redraw()});
function fitOverlays(){const end=duration();edit.overlays=edit.overlays.map(o=>({...o,end:Math.min(end,o.end)})).filter(o=>o.end>o.start)}
function splitAt(i,t){
  const c=edit.clips[i];
  if(!c||t-c.start<.1||c.end-t<.1)throw Error("Place the playhead at least 0.1 seconds inside the clip.");
  if(edit.clips.length>=20)throw Error("This project supports up to 20 clips.");
  checkpoint();edit.clips.splice(i,1,{...c,end:t},{...c,start:t});selected=i+1;playhead=offset(selected);
}
function cut(i,a,b){
  const c=edit.clips[i];
  if(!c||!Number.isFinite(a)||!Number.isFinite(b)||a<c.start||b>c.end+.00001||b<=a)throw Error("Choose a range inside this clip.");
  const pieces=[];
  if(a>c.start){if(a-c.start<.1)throw Error("Keep at least 0.1 seconds before the cut.");pieces.push({...c,end:a})}
  if(b<c.end){if(c.end-b<.1)throw Error("Keep at least 0.1 seconds after the cut.");pieces.push({...c,start:b})}
  if(edit.clips.length+pieces.length-1>20)throw Error("This cut exceeds the 20-clip project limit.");
  const from=offset(i)+a-c.start,to=from+b-a;
  const ripple=t=>t<=from?t:t>=to?t-(to-from):from;
  checkpoint();edit.clips.splice(i,1,...pieces);
  edit.overlays=edit.overlays.map(o=>({...o,start:ripple(o.start),end:ripple(o.end)})).filter(o=>o.end>o.start);
  playhead=from;selected=clipIndex(playhead);
}
on("split-clip",async()=>{splitAt(selected,Number($("#clip-form").elements.split.value));await closeDialog();redraw()});
on("split-playhead",()=>{const i=clipIndex(playhead);splitAt(i,edit.clips[i].start+playhead-offset(i));redraw()});
on("delete-selected",()=>{const c=edit.clips[selected];if(c){cut(selected,c.start,c.end);redraw()}});
on("remove-clip",async()=>{const c=edit.clips[selected];cut(selected,c.start,c.end);await closeDialog();redraw()});
on("cut-range",()=>{const c=edit.clips[selected];if(!c)return;
  dialog("Cut a range from this clip",`<form class="tools" id="cut-form">${num("From source second","from",+(c.start+(c.end-c.start)/3).toFixed(3),c.start,c.end,.001)}${num("Through source second","to",+(c.start+2*(c.end-c.start)/3).toFixed(3),c.start,c.end,.001)}${button("Cut range","apply-cut","","primary")}</form>`);
});
on("apply-cut",async()=>{const f=$("#cut-form");if(!f.reportValidity())return;cut(selected,+f.elements.from.value,+f.elements.to.value);await closeDialog();redraw()});
on("move-earlier",id=>shiftClip(+id,+id-1));on("move-later",id=>shiftClip(+id,+id+1));
let skipDropClick=false;
function dropTarget(e){
  return document.elementFromPoint(e.clientX,e.clientY)?.closest("[data-clip]");
}
function endDrag(){
  drag?.from.classList.remove("dragging");
  drag?.over?.classList.remove("drop-target");
  drag=null;
}
document.addEventListener("pointerdown",e=>{
  const from=e.target.closest("[data-clip]");
  if(!from||!e.isPrimary||e.button!==0)return;
  skipDropClick=false;
  drag={from,over:null,id:e.pointerId,x:e.clientX,moved:false};
  from.setPointerCapture(e.pointerId);
});
document.addEventListener("pointermove",e=>{
  if(!drag||drag.id!==e.pointerId)return;
  if(!drag.moved&&Math.abs(e.clientX-drag.x)<6)return;
  drag.moved=true;
  drag.from.classList.add("dragging");
  const over=dropTarget(e);
  if(over!==drag.over){
    drag.over?.classList.remove("drop-target");
    if(over!==drag.from)over?.classList.add("drop-target");
    drag.over=over;
  }
});
document.addEventListener("pointerup",e=>{
  if(!drag||drag.id!==e.pointerId)return;
  const from=Number(drag.from.dataset.clip),to=dropTarget(e);
  const moved=drag.moved||Math.abs(e.clientX-drag.x)>=6;
  endDrag();
  if(moved){
    skipDropClick=true;
    if(to)shiftClip(from,Number(to.dataset.clip));
  }
});
document.addEventListener("pointercancel",e=>{if(drag?.id===e.pointerId)endDrag()});
document.addEventListener("click",e=>{
  const el=e.target.closest("[data-clip],[data-seek-track]");if(!el)return;
  if(skipDropClick&&e.detail){skipDropClick=false;return}
  const box=el.getBoundingClientRect(),fraction=e.detail?Math.max(0,Math.min(.99999,(e.clientX-box.left)/box.width)):.5;
  if(el.hasAttribute("data-clip")){
    selected=+el.dataset.clip;const c=edit.clips[selected];playhead=offset(selected)+fraction*(c.end-c.start);
  }else{playhead=fraction*duration();selected=clipIndex(playhead)}
  redraw();
});
document.addEventListener("input",e=>{if(e.target.id==="timeline-seek"){playhead=+e.target.value;previewAt(playhead,false);selectAtPlayhead()}});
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
on("open-project",id=>{const p=studio.projects.find(v=>v.id===id);edit={...defaults(),...copy(p.data),name:p.name};selected=0;playhead=0;project=p.id;undo=[];redo=[];redraw()});
on("new-video",()=>{project=null;edit=defaults();selected=0;playhead=0;undo=[];redo=[];redraw()});
function stylePreview(player){
  player.style.objectPosition=`${edit.x*100}% ${edit.y*100}%`;
  player.style.transformOrigin=`${edit.x*100}% ${edit.y*100}%`;
  player.style.transform=`scale(${edit.zoom})`;
  player.style.filter=`brightness(${1+edit.brightness}) contrast(${edit.contrast}) saturate(${edit.saturation})`;
}
function paintTime(){
  const seek=$("#timeline-seek"),clock=$("#timeline-clock"),cursor=$("#timeline-cursor");
  if(seek)seek.value=playhead;
  if(clock)clock.textContent=fmt(playhead)+"s / "+fmt(duration())+"s";
  if(cursor)cursor.style.left=(duration()?100*playhead/duration():0)+"%";
  const live=$("#live-text");if(!live)return;
  live.innerHTML=edit.overlays.filter(o=>playhead>=o.start&&playhead<o.end).map(o=>`<span class="preview-text" style="left:${o.x*100}%;top:${o.y*100}%;color:${o.color};font-size:${o.size/720*$("#player-wrap").clientWidth}px;background:${["Panel","Snapchat"].includes(o.style)?"#0009":"transparent"}">${esc(o.text)}</span>`).join("");
}
function selectAtPlayhead(){
  selected=clipIndex(playhead);
  for(const el of $$("[data-clip]")){const active=+el.dataset.clip===selected;el.classList.toggle("selected",active);el.setAttribute("aria-pressed",String(active))}
  for(const action of ["edit-clip","move-earlier","move-later"]){const b=$(".timeline-tools [data-act='"+action+"']")||$(".studio-timeline [data-act='"+action+"']");if(b)b.dataset.id=selected}
  const label=$(".studio-timeline .card-head .hint");if(label)label.textContent=`Clip ${selected+1} of ${edit.clips.length} · Drag clips to reorder`;
}
function previewAt(t,autoplay){
  const player=$("#edit-preview");if(!player||!edit.clips.length)return;
  playhead=Math.max(0,Math.min(t,duration()));const i=clipIndex(playhead),c=edit.clips[i],base=offset(i);
  const at=Math.max(c.start,Math.min(c.end-.001,c.start+playhead-base));
  playIndex=i;paintTime();stylePreview(player);player.volume=Math.min(1,c.volume);
  player.ontimeupdate=null;player.onended=null;player.onloadedmetadata=null;
  if(!autoplay)player.pause();
  const advance=()=>{player.ontimeupdate=null;player.onended=null;
    if(i+1<edit.clips.length){previewAt(offset(i+1),true);selectAtPlayhead()}
    else{player.pause();playhead=duration();paintTime()}};
  const seek=()=>{
    player.currentTime=at;
    if(!autoplay)return;
    player.onended=advance;
    player.ontimeupdate=()=>{if(player.paused||playIndex!==i)return;if(player.currentTime>=c.end-.025){advance();return}
      playhead=base+Math.max(0,player.currentTime-c.start);paintTime()};
    player.play().catch(e=>{if(e.name!=="AbortError")fault(e)});
  };
  if(player.dataset.asset===c.asset&&player.readyState>=1)seek();
  else{player.onloadedmetadata=seek;player.dataset.asset=c.asset;player.src="/api/assets/"+c.asset;}
}
on("play-timeline",()=>{previewAt(playhead>=duration()-.03?0:playhead,true);selectAtPlayhead()});
on("pause-timeline",()=>$("#edit-preview")?.pause());
