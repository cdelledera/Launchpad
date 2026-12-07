import {$,S,esc,date,api,ensureUser,on,page,render,goto,head,empty,badge,field,area,select,button,form,dialog,closeDialog,notify,ask,fault,link,breakdown} from "./ui.js";

const statuses=["Not Started","In Progress","Complete"];
const filters={q:"",status:"",type:"",sort:"updated"};
let items=[],active=null,extras=[],nextField=0,timer,chain=Promise.resolve(),changed=false,revision=0;
let referenceTimer,referenceVersion=0,reviewedReference=null;

function ideaName(i){return i.overall||i.title||i.reference?.concept||"Untitled idea"}
function planLink(value,label){
  return link(value,label,["http:","https:"])||esc(value);
}
function detail(label,content){
  return content?`<p class="plan-detail"><strong>${esc(label)}</strong> ${content}</p>`:"";
}
function cards(){
  const query=filters.q.toLowerCase();
  const list=items.filter(i=>{
    if(filters.status&&i.status!==filters.status||filters.type&&i.type!==filters.type)return false;
    const terms=[ideaName(i),i.caption,i.reference?.concept,i.reference?.concept_2,i.reference?.concept_3,i.reference?.url,i.finished_url,
      ...(i.custom_fields||[]).flatMap(f=>[f.name,f.value])];
    return !query||terms.join(" ").toLowerCase().includes(query);
  });
  list.sort((a,b)=>filters.sort==="title"?ideaName(a).localeCompare(ideaName(b)):b[filters.sort]-a[filters.sort]);
  if(!list.length)return empty("No ideas match","Start an original idea or save a reference.");
  return list.map(i=>{
    const ref=i.reference||{};
    const sampleLink=i.source_mode==="demo" &&
      /^https:\/\/www\.(?:instagram\.com\/p|tiktok\.com\/@[^/]+\/(?:video|photo))\/demo[a-f0-9]{14}\/?$/.test(ref.url);
    const notes=(i.custom_fields||[]).map(f=>detail(f.name||"Untitled field",esc(f.value))).join("");
    const content=detail("Overall idea",esc(i.overall))+detail("Caption",esc(i.caption))+
      detail("Finished link",planLink(i.finished_url,"Open finished link"))+
      detail("Reference link",sampleLink?esc(ref.url):planLink(ref.url,"Open reference"))+
      detail("Reference concept",esc(ref.concept))+detail("Reference concept 2",esc(ref.concept_2))+detail("Reference concept 3",esc(ref.concept_3))+notes;
    return `<article class="panel"><div class="badges">${i.platform?badge(i.platform):""}${badge(i.type)}${badge(i.status,true)}</div>
      <h3 class="section-gap">${esc(ideaName(i).slice(0,100))}</h3><p class="meta">Edited ${date(i.updated)}</p>
      ${content?"<details><summary>Plan details</summary>"+content+"</details>":""}
      <div class="actions">${button("Edit","edit-idea",i.id)}${button("Duplicate","duplicate-idea",i.id)}
      ${button("Log Published Post","log-idea",i.id)}${button("Delete","delete-idea",i.id,"quiet danger")}</div></article>`;
  }).join("");
}

page("organizer",async()=>{
  items=S.user?(await api("ideas")).ideas:[];
  if(S.cache.editIdea){
    const selected=items.find(x=>x.id===S.cache.editIdea);
    delete S.cache.editIdea;
    if(selected)queueMicrotask(()=>openIdea(selected));
  }
  return head("Content Organizer","Plan an original post or build from a reference.",
    button("New reference idea","new-idea","Reference")+button("New original idea","new-idea","Original","primary"))+
    `<div class="toolbar" id="idea-filters">${field("Search plans","q",filters.q)}
    ${select("Status","status",[["","All statuses"],...statuses],filters.status)}
    ${select("Type","type",[["","All types"],"Original","Reference"],filters.type)}
    ${select("Sort","sort",[["updated","Last edited"],["created","Recently created"],["title","Idea name"]],filters.sort)}
    </div><div class="post-grid" id="idea-cards">${cards()}</div>`;
});

function extraBox(x){
  return `<div class="idea-extra tools" id="idea-extra-${x.key}">
    <div class="extra-heading">${field("Field name","extra_name_"+x.key,x.name,"text",'maxlength="120" placeholder="Name this field"')}
    ${button("Remove field","remove-idea-field",x.key,"quiet small")}</div>
    <textarea name="extra_value_${x.key}" aria-label="${esc(x.name||"Field text")}" rows="2" maxlength="12000">${esc(x.value)}</textarea></div>`;
}
function additional(scope){
  return `<div class="tools" id="extra-${scope}">${extras.filter(x=>x.scope===scope).map(extraBox).join("")}</div>
    <div>${button(scope==="reference"?"Add reference field":"Add field","add-idea-field",scope,"small")}</div>`;
}
function getBody(){
  const values=form($("#idea-form"));
  const b={type:active.type,platform:active.platform??null,status:values.status||"Not Started",updated:active.updated,
    source_id:active.source_id,snapshot_id:active.snapshot_id,overall:values.overall||"",caption:values.caption||"",
    finished_url:values.finished_url||"",custom_fields:extras.map(x=>({scope:x.scope,
      name:values["extra_name_"+x.key]??x.name,value:values["extra_value_"+x.key]??x.value}))};
  if(active.type==="Reference")b.reference={url:values.ref_url||"",concept:values.ref_concept||"",
    concept_2:values.ref_concept_2||"",concept_3:values.ref_concept_3||""};
  return b;
}
function dirty(){
  changed=true;revision++;
  $("#autosave-info").textContent="Unsaved changes";
  clearTimeout(timer);timer=setTimeout(()=>saveDraft().catch(fault),900);
}
function saveDraft(){
  clearTimeout(timer);
  chain=chain.catch(()=>{}).then(async()=>{
    if(!active||!changed||!$("#idea-form"))return;
    const rev=revision,body=getBody();
    $("#autosave-info").textContent="Saving…";
    const saved=await api("ideas"+(active.id?"/"+active.id:""),active.id?"PUT":"POST",body);
    active=saved;
    if(revision===rev){changed=false;$("#autosave-info").textContent="Saved "+date(saved.updated)}
    const index=items.findIndex(i=>i.id===saved.id);
    if(index<0)items.unshift(saved);else items[index]=saved;
    if($("#idea-cards"))$("#idea-cards").innerHTML=cards();
  });
  return chain;
}
function resetReference(){
  clearTimeout(referenceTimer);
  referenceVersion++;
  reviewedReference=null;
  const result=$("#reference-result");
  if(result)result.replaceChildren();
}
async function showReference(id,version){
  const {lookup}=await api("ideas/"+id+"/reference-score");
  const out=$("#reference-result");
  if(version!==referenceVersion||active?.id!==id||!out||!lookup)return;
  const busy=["Queued","Running"].includes(lookup.status);
  out.innerHTML=busy?`<p role="status">${esc(lookup.status)} · Checking the Instagram post…</p>`:
    (lookup.breakdown?breakdown(lookup.breakdown):"")+
    (lookup.note?`<p class="hint">${esc(lookup.note)}</p>`:"")+
    `<p class="meta">${lookup.mode==="demo"?"Demo fixture":"Live Apify"} · ${esc(lookup.status)} · ${date(lookup.finished||lookup.created)}</p>`;
  if(busy)referenceTimer=setTimeout(()=>showReference(id,version).catch(fault),1200);
}
on("score-reference",async()=>{
  const url=$("#idea-form").elements.ref_url.value.trim();
  if(!url)throw Error("Enter an Instagram post or Reel link to calculate a score.");
  if(!active.id)changed=true;
  clearTimeout(referenceTimer);
  const version=++referenceVersion;
  await saveDraft();
  if(version!==referenceVersion||!active)return;
  const id=active.id,base="ideas/"+id;
  const q=await api(base+"/reference-quote","POST",{reference_url:url});
  if(version!==referenceVersion||active?.id!==id)return;
  if(!q.ready)throw Error(q.reason);
  clearTimeout(referenceTimer);
  if(!reviewedReference)reviewedReference={request_id:crypto.randomUUID(),reference_url:url};
  Object.assign(reviewedReference,{price_version:q.version,max_credits:q.max_credits,funding:q.source});
  const price=q.source==="demo"?"Demo fixture · 0 credits · No Apify charge":
    `${q.estimated_credits} estimated credits · ${q.unlimited?"Unlimited test balance":"Maximum reservation "+q.max_credits+" credits"}`;
  $("#reference-result").innerHTML=`<p>${price}</p>`+
    button("Run reference score","run-reference","","primary");
});
on("run-reference",async()=>{
  if(!reviewedReference||!active?.id)return;
  const version=referenceVersion,id=active.id;
  await api("ideas/"+id+"/reference-score","POST",reviewedReference);
  if(version!==referenceVersion||active?.id!==id)return;
  reviewedReference=null;
  await showReference(id,version);
});
function openIdea(i){
  resetReference();
  active=i;changed=false;revision=0;chain=Promise.resolve();clearTimeout(timer);
  extras=(i.custom_fields||[]).map(f=>({...f,key:++nextField}));
  const ref=i.reference||{};
  const reference=i.type==="Reference"?`<fieldset class="reference-fields tools"><legend>Reference idea</legend>
      ${field("Reference link","ref_url",ref.url||"","text",'inputmode="url" maxlength="12000"')}
      ${area("Reference concept","ref_concept",ref.concept||"",2)}
      ${area("Reference concept 2","ref_concept_2",ref.concept_2||"",2)}
      ${area("Reference concept 3","ref_concept_3",ref.concept_3||"",2)}${additional("reference")}
      <details><summary>Reference video score</summary><div class="tools section-gap">
      <p class="hint">Score a public Instagram post or Reel. Any reference link still saves with your idea.</p>
      <div>${button("Calculate reference score","score-reference")}</div><div id="reference-result" aria-live="polite"></div>
      </div></details>
    </fieldset>`:"";
  const grade=i.breakdown?'<details><summary>Original saved score</summary>'+breakdown(i.breakdown)+'</details>':"";
  dialog((i.id?"Edit ":"New ")+i.type.toLowerCase()+" idea",
    `<form id="idea-form" class="tools"><div class="${reference?"idea-columns":"tools"}">${reference}<fieldset class="tools plan-fields">${reference?"<legend>Your new idea</legend>":""}${area("Overall idea","overall",i.overall||"",3)}
      ${area("Caption","caption",i.caption||"",2)}
      <div class="grid2">${select("Status","status",statuses,i.status)}
      ${field("Finished link","finished_url",i.finished_url||"","text",'inputmode="url" maxlength="12000"')}</div>
      ${additional("plan")}</fieldset></div>${grade}
      <div class="actions">${button("Save draft","save-idea","","primary")}<span class="hint" id="autosave-info" aria-live="polite">
      ${i.id?"Saved "+date(i.updated):"Draft autosaves after your first edit."}</span></div></form>`,
    async()=>{await saveDraft();resetReference();active=null});
  if(i.type==="Reference"&&i.id)void showReference(i.id,referenceVersion).catch(fault);
}
document.addEventListener("input",e=>{
  if(e.target.closest("#idea-filters")){
    filters[e.target.name]=e.target.value;$("#idea-cards").innerHTML=cards();
  }
  if(!e.target.closest("#idea-form"))return;
  if(e.target.name==="ref_url")resetReference();
  if(e.target.name?.startsWith("extra_name_")){
    const key=e.target.name.slice("extra_name_".length);
    const value=$("#idea-form").elements["extra_value_"+key];
    value?.setAttribute("aria-label",e.target.value||"Field text");
  }
  dirty();
});
on("new-idea",async type=>{await ensureUser();openIdea({type,status:"Not Started"})});
on("edit-idea",id=>openIdea(items.find(i=>i.id===id)));
on("add-idea-field",scope=>{
  if(extras.length>=100)throw Error("Use up to 100 additional fields.");
  const x={key:++nextField,scope,name:"",value:""};
  extras.push(x);
  $("#extra-"+scope).insertAdjacentHTML("beforeend",extraBox(x));
  $("#idea-form").elements["extra_name_"+x.key]?.focus();
  dirty();
});
on("remove-idea-field",id=>{
  extras=extras.filter(x=>String(x.key)!==String(id));
  $("#idea-extra-"+id)?.remove();
  dirty();
});
on("save-idea",async()=>{changed=true;await closeDialog();await render();notify("Draft saved.")});
on("duplicate-idea",async id=>{
  const i=items.find(i=>i.id===id);
  const b={type:i.type,platform:i.platform,status:i.status,overall:ideaName(i)+" (copy)",caption:i.caption,
    finished_url:i.finished_url,source_id:i.source_id,snapshot_id:i.snapshot_id,reference:i.reference,custom_fields:i.custom_fields};
  if(i.breakdown){b.metrics=i.breakdown.metrics;b.reasons=i.breakdown.states}
  await api("ideas","POST",b);await render();
});
on("delete-idea",id=>ask("Delete this idea?",async()=>{await api("ideas/"+id,"DELETE");await render()}));
on("log-idea",id=>{
  const i=items.find(i=>i.id===id);
  S.cache.publishIdea={id:i.id,platform:i.platform,url:i.finished_url||"",title:ideaName(i),source_id:i.source_id};
  goto("analytics");
});
