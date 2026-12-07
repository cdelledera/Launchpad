import {$,$$,S,PLATFORMS,FORMATS,FIELDS,LABELS,METHODS,esc,fmt,date,api,ensureUser,on,page,render,goto,head,panel,empty,badge,field,area,select,checked,button,form,val,dialog,closeDialog,notify,ask,fault,link,breakdown,csvFile,profileFacts,scoreFields} from "./ui.js";
const state={platform:"Instagram",handles:[],media:["All"],limit:10,days:"30",start:"",end:"",lookup:false,funding:"auto",mode:"demo",name:""};
let recent=[],groups=[],current=null,results=[],runProfiles=[],timer,historySearch="",handleText="",selected=new Set(),pageNo=0;
let historyOffset=0,historyNext=null,searchTimer;
let creditsRequired=false;
const filters={q:"",platform:"",creator:"",media:"",method:"",group:"",min:"",max:"",sort:"score"};
const updateLists=async()=>{[groups,recent]=S.user?await Promise.all([api("groups").then(x=>x.groups),api("jobs").then(x=>x.jobs)]):[[],[]]};
const split=s=>[...new Set(s.split(/[\s,;]+/).map(x=>x.trim().toLowerCase().replace(/^@/,"")).filter(Boolean))];
const groupLabel=g=>g.name+" ("+g.handles.length+")";
function addHandles(s){const incoming=split(s);if(incoming.some(x=>!/^[a-z0-9._]{1,30}$/.test(x)))throw Error("Check the spelling of your handles.");const next=[...new Set([...state.handles,...incoming])];state.handles=next}
function chips(){return state.handles.map(h=>button("@"+h+" ×","remove-handle",h,"chip")).join("")}
function mediaBoxes(){return ["All",...FORMATS[state.platform]].map(m=>`<label class="check"><input data-media="${m}" type="checkbox" ${state.media.includes(m)?"checked":""}>${m}</label>`).join("")}
function configForm(){return `<form id="scrape-form" class="tools">
  <div class="grid2">${select("Platform","platform",PLATFORMS,state.platform)}${select("Data source","mode",[["demo","Demo fixtures"],["live","Live Apify"]],state.mode)}</div>
  ${select("Add a saved group","group",[["","Choose a group"],...groups.filter(g=>g.platform===state.platform).map(g=>[g.id,groupLabel(g)])])}
  ${area("Creator usernames","handles",handleText,2)}
  <div class="actions">${button("Add handles","add-handles","","small")}<small class="muted">Separate with commas or new lines.</small></div><div class="chips" id="handles-list">${chips()}</div>
  <fieldset><legend>Media types</legend><div class="inline" id="media-boxes">${mediaBoxes()}</div></fieldset>
  <div class="grid2">${select("Post age","days",[["7","Past 7 days"],["30","Past 30 days"],["90","Past 90 days"],["all","Any date"],["custom","Custom range"]],state.days)}
  ${field("Posts per creator","limit",state.limit,"number",'min="1" max="'+(state.platform==="Instagram"?12:100)+'" required')}</div>
  ${state.platform==="Instagram"?'<p class="hint">Each profile includes up to 12 recent posts. Date and media filters narrow this set.</p>':""}
  <div class="grid2" id="custom-range" ${state.days==="custom"?"":"hidden"}>${field("From (UTC)","start",state.start,"date")}${field("Through (UTC)","end",state.end,"date")}</div>
  ${field("Run name (optional)","name",state.name,"text",'maxlength="100"')}
  <div class="tools" id="live-options" ${state.mode==="live"&&creditsRequired?"":"hidden"}>${creditsRequired?select("Live payment source","funding",[["auto","Automatic"],["workspace","Workspace credits"],["shared","Shared trial credits"]],state.funding):""}</div>
  <div class="actions"><button class="primary" type="submit">Start collection</button><output id="start-credit-estimate" class="credit-estimate" aria-live="polite">${creditLabel()}</output>${button("Try sample scrape","sample-scrape")}${button("Save creator group","save-current-group")}</div>
  </form>`.replace(/^\+/gm,"")}
function readConfig(){
  const f=$("#scrape-form");
  if(!f)return;
  const v=form(f);
  Object.assign(state,{platform:v.platform,mode:v.mode,days:v.days,limit:Number(v.limit),start:v.start,end:v.end,
    name:v.name,funding:v.funding||"auto",
    lookup:false});
  handleText=v.handles;
}
function configPayload(){return {...state,days:["all","custom"].includes(state.days)?null:Number(state.days),start:state.days==="custom"?state.start:"",end:state.days==="custom"?state.end:""}}
const sourceName={demo:"Free demo",testing:"Live testing",workspace:"Workspace credits",shared:"Shared trial credits"};
const usd=n=>new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",minimumFractionDigits:2,maximumFractionDigits:6}).format(n);
const row=(label,value)=>`<div class="metric-row"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`;
let latestQuote=null, quoteError="", quoteTimer, quoteVersion=0, pendingRun=null;
function requestConfig(){
  const payload=configPayload();
  return {...payload,handles:[...new Set([...state.handles,...split(handleText)])]};
}
function creditLabel(){
  if(state.mode==="demo")return "0 credits";
  if(!requestConfig().handles.length)return "0 estimated credits";
  if(!latestQuote)return quoteError?"Estimate unavailable":"Estimating credits…";
  return fmt(latestQuote.estimated_credits)+" estimated credits";
}
function drawSummary(){
  const payload=requestConfig(),n=payload.handles.length;
  const facts=row("Creators",String(n))+row("Maximum posts",fmt(n*payload.limit));
  const wallet=creditsRequired?"":row("Test balance","Unlimited credits");
  if(!n)return facts+wallet+row("Estimated cost",creditLabel());
  if(!latestQuote)return facts+wallet+`<p role="status" class="hint">${esc(quoteError||"Calculating estimate…")}</p>`;
  const q=latestQuote;
  return facts+wallet+row("Estimated cost",creditLabel())+
    (q.source==="demo"?row("Equivalent live estimate",fmt(q.live_credits)+" credits"):row("Estimated Apify usage",usd(q.estimate_micros/1e6)))+
    (q.available==null?"":row("Available",fmt(q.available)+" credits"))+
    (q.reason?`<p class="notice">${esc(q.reason)}</p>`:"");
}
function displayQuote(){
  const el=$("#estimate"),inline=$("#start-credit-estimate");
  if(el)el.innerHTML=drawSummary();
  if(inline)inline.textContent=creditLabel();
}
async function updateQuote(payload,version){
  try{
    if(!payload.handles.length)return;
    await ensureUser();
    const q=await api("credits/quote","POST",payload);
    if(version===quoteVersion)latestQuote=q;
  }catch(e){if(version===quoteVersion)quoteError=e.message}
}
function scheduleQuote(){
  const id=++quoteVersion,payload=requestConfig();
  clearTimeout(quoteTimer);latestQuote=null;quoteError="";displayQuote();
  if(payload.handles.length)quoteTimer=setTimeout(async()=>{await updateQuote(payload,id);if(id===quoteVersion)displayQuote()},180);
}
function listRuns(runs){return runs.length?runs.map(j=>`<div class="record"><div class="card-head"><strong>${esc(j.name)}</strong>${badge(j.status)}</div><p class="meta">${date(j.created)} · ${esc(j.config.mode)} · ${j.saved} saved</p>${button("Open run","open-run",j.id,"small")}</div>`).join(""):empty("No collections yet","A finished run appears here with its filters and measurements.")}
page("scraper",async()=>{
  if(state.platform==="Instagram")state.limit=Math.min(state.limit||10,12);
  const [access]=await Promise.all([S.user?api("credits"):null,updateLists()]);
  creditsRequired=access?.credits_required===true;
  clearTimeout(quoteTimer);latestQuote=null;quoteError="";await updateQuote(requestConfig(),++quoteVersion);return head("Content Scraper","Find reference posts across Instagram and TikTok.")+
  `<div class="columns"><div>${panel("New collection",configForm())}</div><div class="rail">${panel("Collection estimate",'<div id="estimate">'+drawSummary()+'</div>')}${panel("Recent runs",'<div id="recent-runs">'+listRuns(recent.slice(0,3))+'</div>')}</div></div><div id="research-results" class="section-gap">${current?resultPanel():""}</div>`});
document.addEventListener("input",e=>{if(e.target.closest("#scrape-form")){readConfig();scheduleQuote()}if(e.target.closest("#result-filters")){filters[e.target.name]=e.target.value;pageNo=0;drawCards()}if(e.target.id==="history-search"){historySearch=e.target.value;historyOffset=0;clearTimeout(searchTimer);searchTimer=setTimeout(()=>refreshHistory().catch(fault),180)}});
document.addEventListener("change",e=>{const f=e.target.closest("#scrape-form");if(f){readConfig();const n=e.target.name;if(n==="platform"){state.media=["All"];render()}if(n==="group"&&e.target.value){const g=groups.find(i=>i.id===e.target.value);if(g){addHandles(g.handles.join(","));refreshChips()}e.target.value=""}if(n==="days")$("#custom-range").hidden=state.days!=="custom";if(n==="mode")$("#live-options").hidden=state.mode!=="live"||!creditsRequired;scheduleQuote();if(e.target.dataset.media){let vals=$$("[data-media]:checked",f).map(c=>c.dataset.media);const m=e.target.dataset.media;if(e.target.checked&&m==="All")vals=["All"];else if(e.target.checked)vals=vals.filter(k=>k!=="All");state.media=vals.length?vals:["All"];$("#media-boxes").innerHTML=mediaBoxes()}}
  if(e.target.dataset.pick){if(e.target.checked)selected.add(e.target.dataset.pick);else selected.delete(e.target.dataset.pick);const n=$("#selected-count");if(n)n.textContent=selected.size}});
function refreshChips(){$("#handles-list").innerHTML=chips();scheduleQuote()}
on("add-handles",()=>{readConfig();addHandles(handleText);handleText="";$("#scrape-form").elements.handles.value="";refreshChips()});
on("remove-handle",id=>{state.handles=state.handles.filter(h=>h!==id);refreshChips()});
async function submitCollection(payload){
  await ensureUser();
  const signature=JSON.stringify(payload);
  if(!pendingRun||pendingRun.signature!==signature){
    const q=await api("credits/quote","POST",payload);
    if(!q.ready)throw Error(q.reason);
    if(payload.mode==="live"){
      const message=q.source==="testing"
        ? `Start this live scrape? Estimated cost: ${fmt(q.estimated_credits)} credits. Your test balance is unlimited.`
        : `Reserve up to ${q.max_credits} ${sourceName[q.source].toLowerCase()} (${usd(q.max_credits*.01)}) for this scrape? Unused credits return after settlement.`;
      if(!window.confirm(message))return;
    }
    const funding=payload.mode==="live"?q.source:payload.funding;
    pendingRun={signature,body:{...payload,funding,request_id:crypto.randomUUID(),max_credits:q.max_credits,price_version:q.version}};
  }
  let result;
  try{result=await api("jobs","POST",pendingRun.body)}
  catch(error){if(error.status>=400&&error.status<500)pendingRun=null;throw error}
  pendingRun=null;
  await openRun(result.id);notify("Collection queued.");
}
document.addEventListener("submit",async e=>{
  if(e.target.id!=="scrape-form")return;
  e.preventDefault();
  const b=e.target.querySelector('[type="submit"]');
  if(b.disabled)return;
  b.disabled=true;
  try{
    readConfig();addHandles(handleText);handleText="";e.target.elements.handles.value="";refreshChips();
    if(!state.handles.length)throw Error("Enter at least one creator username.");
    await submitCollection(requestConfig());
  }catch(err){fault(err)}finally{b.disabled=false}
});
on("sample-scrape",async()=>{
  readConfig();
  Object.assign(state,{mode:"demo",handles:["sample.creator"],limit:10,media:["All"],days:"30",start:"",end:"",lookup:false,funding:"auto",name:"Sample collection"});
  handleText="";
  await submitCollection(requestConfig());
});
function summaryNumbers(j){
  let billing="";
  if(j.credit_status==="free")billing=j.config.pricing?.source==="testing"?`${fmt(j.config.pricing.estimated_credits??j.config.pricing.live_credits)} estimated credits · unlimited test balance`:"0 credits charged";
  if(j.credit_status==="held")billing=`${j.credit_reserved} credits reserved`;
  if(j.credit_status==="review")billing=`${j.credit_reserved} credits held for cost verification · Run ${esc(j.id)}`;
  if(j.credit_status==="settled")billing=`${j.credit_charged} credits used · ${j.credit_reserved-j.credit_charged} released`;
  return `<p class="hint">${esc(j.config.platform)} · ${esc(j.config.mode)} · ${j.found} rows found · ${j.saved} posts saved · ${j.cost==null?"Apify cost pending or unavailable":"Apify cost "+usd(j.cost)}${billing?" · "+billing:""}</p>`;
}
async function openRun(id){
  clearTimeout(timer);current=await api("jobs/"+id);({posts:results,profiles:runProfiles}=await api("jobs/"+id+"/results"));selected.clear();pageNo=0;
  for(const k of Object.keys(filters))filters[k]=k==="sort"?"score":"";
  if(S.route!=="scraper")goto("scraper");else{await render();$("#research-results")?.scrollIntoView({block:"start"})}
  schedule(id);
}
function schedule(id){clearTimeout(timer);if(!current||!["Running","Queued"].includes(current.status))return;
  timer=setTimeout(async()=>{if(current?.id!==id||!S.user)return;try{current=await api("jobs/"+id);({posts:results,profiles:runProfiles}=await api("jobs/"+id+"/results"));
    if(S.route==="scraper"){
      if($("#research-results"))$("#research-results").innerHTML=resultPanel();
      recent=recent.map(run=>run.id===id?current:run);
      if($("#recent-runs"))$("#recent-runs").innerHTML=listRuns(recent.slice(0,3));
    }
    if(S.route==="history")await render();schedule(id)
  }catch(e){fault(e)}},1500)}
on("open-run",openRun);
on("cancel-run",id=>ask("Cancel this collection?",async()=>{await api("jobs/"+id+"/cancel","POST");notify("Cancellation requested.");schedule(id)}));
on("rerun",async id=>{const j=await api("jobs/"+id);const {pricing,...settings}=j.config;Object.assign(state,settings,{funding:["workspace","shared"].includes(settings.funding)?settings.funding:"auto",days:j.config.start?"custom":j.config.days==null?"all":String(j.config.days)});handleText="";current=null;goto("scraper");notify("Configuration loaded. Review and start the new collection.")});
on("delete-run",id=>ask("Delete this run and its stored observations?",async()=>{await api("jobs/"+id,"DELETE");if(current?.id===id)current=null;await render()}));
function historyRows(){const rows=recent.filter(j=>(j.name+" "+j.config.platform+" "+j.config.handles.join(" ")+" "+j.status+" "+j.config.mode).toLowerCase().includes(historySearch.toLowerCase()));return rows.length?rows.map(j=>`<article class="record"><div class="card-head"><h3>${esc(j.name)}</h3>${badge(j.status)}</div>${summaryNumbers(j)}<p class="hint">${date(j.created)} · @${j.config.handles.map(esc).join(", @")}</p><div class="actions">${button("View results","open-run",j.id)}${button("Reuse settings","rerun",j.id)}${["Running","Queued"].includes(j.status)?button("Cancel","cancel-run",j.id):button("Delete","delete-run",j.id,"quiet danger")}</div></article>`).join(""):empty("No matching runs","Start a collection from Content Scraper.")}
async function historyPage(){
  const search=historySearch,offset=historyOffset;
  const r=S.user?await api("jobs?limit=25&offset="+offset+"&q="+encodeURIComponent(search)):{jobs:[],next_offset:null};
  if(search!==historySearch||offset!==historyOffset)return;
  recent=r.jobs;historyNext=r.next_offset;
}
function paging(){return '<div class="actions section-gap">'+(historyOffset?button("Previous runs","history-prev"):"")+(historyNext!=null?button("Next runs","history-next"):"")+'</div>'}
async function refreshHistory(){await historyPage();const target=$("#history-list");if(S.route==="history"&&target)target.innerHTML=historyRows()+paging()}
on("history-prev",async()=>{historyOffset=Math.max(0,historyOffset-25);await refreshHistory()});
on("history-next",async()=>{if(historyNext!=null)historyOffset=historyNext;await refreshHistory()});
page("history",async()=>{await historyPage();return head("Scrape History","Reopen a collection or reuse its settings.")+panel("Collections",`<label class="field">Search runs<input id="history-search" value="${esc(historySearch)}" placeholder="Name, creator, source or status"></label><div id="history-list">${historyRows()}${paging()}</div>`)});
function groupDialog(g={}){dialog(g.id?"Edit creator group":"New creator group",`<form id="group-form" class="tools">${field("Group name","name",g.name||"","text",'required maxlength="80"')}${select("Platform","platform",PLATFORMS,g.platform||state.platform)}${area("Usernames","handles",(g.handles||[]).join("\n"))}${button("Save group","commit-group",g.id||"","primary")}</form>`)}
function competitorList(profiles){
  if(!profiles.length)return empty("No scraped competitors yet","Run a collection to add the returned account profiles.");
  return `<div class="post-grid">${profiles.map(p=>`<article class="profile-card"><div class="card-head"><h3>${p.mode==="live"?link(p.profile_url,"@"+p.handle):"@"+esc(p.handle)}</h3>${badge(p.platform)}${badge(p.mode==="demo"?"Demo":"Live")}</div>${p.full_name?`<p>${esc(p.full_name)}</p>`:""}${profileFacts(p)}<small class="muted">Last scraped ${date(p.updated)}</small></article>`).join("")}</div>`;
}
page("groups",async()=>{const [,directory]=await Promise.all([updateLists(),S.user?api("competitors"):{profiles:[]}]);return head("Creator Groups","Keep sets of usernames ready for your next collection.",button("New group","edit-group","","primary"))+
  panel("Scraped competitors",competitorList(directory.profiles)) + '<div class="section-gap"></div>'+panel("Saved groups",groups.length?groups.map(g=>`<article class="record"><div class="card-head"><h3>${esc(g.name)}</h3>${badge(g.platform)}</div><p class="hint">@${g.handles.map(esc).join(", @")}</p><div class="actions">${button("Use in scraper","use-group",g.id)}${button("Edit","edit-group",g.id)}${button("Delete","delete-group",g.id,"quiet danger")}</div></article>`).join(""):empty("No saved groups","Create a group or save the handles from a collection."))});
on("edit-group",id=>groupDialog(groups.find(g=>g.id===id)));
on("commit-group",async id=>{const f=$("#group-form");if(!f.reportValidity())return;await ensureUser();await api("groups"+(id?"/"+id:""),id?"PUT":"POST",form(f));await closeDialog();await render();notify("Creator group saved.")});
on("delete-group",id=>ask("Delete this group?",async()=>{await api("groups/"+id,"DELETE");await render()}));
on("save-current-group",()=>{readConfig();groupDialog({platform:state.platform,handles:[...new Set([...state.handles,...split(handleText)])]})});
on("use-group",id=>{const g=groups.find(x=>x.id===id);state.platform=g.platform;state.media=["All"];state.handles=[...g.handles];handleText="";goto("scraper")});
function filtered(){
  const rows=results.filter(p=>{const g=p.breakdown;return (!filters.q||(p.caption+" "+p.handle).toLowerCase().includes(filters.q.toLowerCase()))&&(!filters.platform||p.platform===filters.platform)&&(!filters.creator||p.handle===filters.creator)&&(!filters.media||p.media===filters.media)&&(!filters.method||g.method===filters.method)&&(!filters.group||g.comparison_group===filters.group)&&(!filters.min||g.score!=null&&g.score>=Number(filters.min))&&(!filters.max||g.score!=null&&g.score<=Number(filters.max))});
  const get=p=>({score:p.breakdown.score,views:p.breakdown.metrics.views,likes:p.breakdown.metrics.likes,rate:p.breakdown.engagement_rate,date:p.published})[filters.sort];
  return rows.sort((a,b)=>{if(filters.sort==="score"){if((a.breakdown.score==null)!==(b.breakdown.score==null))return a.breakdown.score==null?1:-1;const group=a.breakdown.comparison_group.localeCompare(b.breakdown.comparison_group);if(group)return group}return (get(b)??-1)-(get(a)??-1)});
}
function downloadLinks(p){
  return `<div class="actions media-actions">${Object.entries(p.downloads||{}).map(([k,url])=>`<a class="button small" download data-media-download href="${esc(url)}">Download ${esc(k)}</a>`).join("")}</div>`;
}
document.addEventListener("click",async e=>{
  const a=e.target.closest("[data-media-download]");if(!a)return;
  e.preventDefault();if(a.getAttribute("aria-busy")==="true")return;
  a.setAttribute("aria-busy","true");
  try{
    const res=await fetch(a.href,{credentials:"same-origin"});
    if(!res.ok){const err=await res.json();throw Error(err.error||"Download failed.")}
    const disposition=res.headers.get("Content-Disposition")||"";
    const blob=URL.createObjectURL(await res.blob()),save=document.createElement("a");
    save.download=disposition.match(/filename="([^"]+)"/)?.[1]||"post-media";save.href=blob;
    document.body.append(save);save.click();save.remove();setTimeout(()=>URL.revokeObjectURL(blob),30000);
  }catch(error){fault(error)}finally{a.removeAttribute("aria-busy")}
});
function postCards(){const all=filtered();const total=Math.max(1,Math.ceil(all.length/12));pageNo=Math.min(pageNo,total-1);
  const content=all.slice(pageNo*12,(pageNo+1)*12).map(p=>{const g=p.breakdown;return `<article class="panel"><div class="card-head"><label class="check"><input type="checkbox" data-pick="${p.id}" ${selected.has(p.id)?"checked":""}>@${esc(p.handle)}</label>${badge(p.media)}</div>
    <p class="meta">${esc(p.platform)} · ${date(p.published)}</p>${p.thumbnail?`<img class="post-image" src="${esc(p.thumbnail)}" loading="lazy" alt="Post thumbnail" referrerpolicy="no-referrer">`:""}
    <p class="clamp">${esc(p.caption)}</p>${p.audio?`<p class="audio-line">Audio · ${esc(p.audio)}</p>`:""}<div class="badges">${badge(g.score==null?"Unscored":fmt(g.score)+" / "+(g.score_max||100),true)}${badge(METHODS[g.method])}</div>
    <div class="post-stats">${scoreFields(g).filter(k=>!["age_hours","followers"].includes(k)).map(k=>`<div><span>${LABELS[k]}</span><strong>${g.metrics[k]==null?esc(g.states[k].replaceAll("_"," ")):fmt(g.metrics[k])}</strong></div>`).join("")}</div>
    ${downloadLinks(p)}
    <div class="actions">${button("Post details","post-detail",p.id,"small")}${p.mode==="live"?link(p.url):badge("Demo post")}</div><div class="section-gap">${button("Plan Content From This Post","plan-post",p.snapshot_id)}</div></article>`}).join("");
  return `<p class="hint">${all.length} matching posts · Page ${pageNo+1} of ${total}</p><div class="post-grid">${content||empty("No matching posts","Adjust your filters or review any run messages.")}</div><div class="actions section-gap">${pageNo?button("Previous page","prev-posts"):""}${pageNo+1<total?button("Next page","next-posts"):""}</div>`}
function drawCards(){const target=$("#result-cards");if(target)target.innerHTML=postCards()}
on("prev-posts",()=>{pageNo--;drawCards()});on("next-posts",()=>{pageNo++;drawCards()});
function resultPanel(){const j=current;const opts=vals=>[["","All"],...[...new Set(vals)].filter(Boolean).sort().map(x=>[x,x])];return panel(j.name,`<div class="badges">${badge(j.status,true)}${badge(j.config.mode==="demo"?"Demo fixtures":"Live Apify")}</div>${summaryNumbers(j)}${j.note?`<p class="notice">${esc(j.note)}</p>`:""}${["Queued","Running"].includes(j.status)?button("Cancel","cancel-run",j.id):""}
 <details><summary>Run configuration</summary><p>${j.config.handles.map(h=>"@"+esc(h)).join(", ")} · ${j.config.media.map(esc).join(", ")} · Limit ${j.config.limit} each · ${esc(j.config.start?j.config.start+" to "+j.config.end:j.config.days?j.config.days+" days":"Any date")}</p></details>
 ${runProfiles?.length?`<details class="run-profiles" open><summary>Creator profiles (${runProfiles.length})</summary>${runProfiles.map(p=>`<details><summary>@${esc(p.handle)} · ${fmt(p.followers)} followers</summary>${profileFacts(p)}</details>`).join("")}</details>`:""}
 <form id="result-filters" class="toolbar">${field("Search","q",filters.q)}${select("Platform","platform",[["","All"],...PLATFORMS],filters.platform)}${select("Creator","creator",opts(results.map(p=>p.handle)),filters.creator)}${select("Format","media",opts(results.map(p=>p.media)),filters.media)}
 ${select("Score family","method",[["","All"],...[...new Set(results.map(p=>p.breakdown.method))].map(k=>[k,METHODS[k]||k])],filters.method)}${select("Comparable inputs","group",opts(results.map(p=>p.breakdown.comparison_group)),filters.group)}
 ${field("Min score","min",filters.min,"number",'min="0" max="'+(j.config.platform==="Instagram"?10:100)+'"')}${field("Max score","max",filters.max,"number",'min="0" max="'+(j.config.platform==="Instagram"?10:100)+'"')}${select("Sort","sort",[["score","Score within group"],...(j.config.platform==="Instagram"?[]:[["views","Views"]]),["likes","Likes"],["rate","Engagement rate"],["date","Publication date"]],filters.sort)}</form>
 <div class="actions">${button("Select matching","select-posts")}${button("Clear selection","clear-posts")}${button("Export selected CSV","export-posts")}<small><span id="selected-count">${selected.size}</span> selected</small></div><div id="result-cards">${postCards()}</div>`)}
on("select-posts",()=>{for(const p of filtered())selected.add(p.id);$("#selected-count").textContent=selected.size;drawCards()});
on("clear-posts",()=>{selected.clear();$("#selected-count").textContent=0;drawCards()});
on("export-posts",()=>{const posts=results.filter(p=>selected.has(p.id));if(!posts.length)throw Error("Select one or more posts.");
  const fields=scoreFields(posts[0].breakdown);
  csvFile("launchpad-research.csv",[["platform","source","creator","published_utc","url","caption","score","method","formula","version","comparison_group",...fields,...fields.map(k=>k+"_availability")],...posts.map(p=>[p.platform,p.mode,p.handle,p.published?new Date(p.published*1000).toISOString():"",p.url,p.caption,p.breakdown.score,p.breakdown.method,p.breakdown.formula,p.breakdown.version,p.breakdown.comparison_group,...fields.map(k=>p.breakdown.metrics[k]),...fields.map(k=>p.breakdown.states[k])])])});
on("post-detail",async id=>{
  const p=results.find(x=>x.id===id);
  const baseline=await api("comparisons/"+p.snapshot_id);
  const comparison=baseline.percentile==null?"Need at least five earlier posts from this creator with the same format and scoring inputs. "+baseline.n+" qualified.":fmt(baseline.percentile)+" percentile among "+baseline.n+" comparable earlier posts.";
  dialog("@"+p.handle,`<p>${esc(p.caption)}</p><p class="meta">${date(p.published)} · ${esc(p.media)}</p>${p.audio?`<p>Audio · ${esc(p.audio)}</p>`:""}${downloadLinks(p)}${breakdown(p.breakdown)}
    <h3>Within-creator comparison</h3><p>${esc(comparison)}</p><p class="hint">Source: ${esc(p.provenance.actor)} · Observed ${date(p.observed)}</p>`)
});
on("plan-post",async id=>{const idea=await api("ideas/from-post","POST",{snapshot_id:id});S.cache.editIdea=idea.id;goto("organizer");notify("Reference draft created.")});
export function resetResearch(){clearTimeout(timer);clearTimeout(quoteTimer);quoteVersion++;latestQuote=null;pendingRun=null;current=null;results=[];runProfiles=[];recent=[];groups=[];selected.clear();state.handles=[];handleText=""}
