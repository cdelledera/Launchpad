export const $=(s,root=document)=>root.querySelector(s);
export const $$=(s,root=document)=>Array.from(root.querySelectorAll(s));
export const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
export const S={user:null,route:"scraper",actions:new Map(),pages:new Map(),cache:{},beforeClose:null,renderId:0};
export const PLATFORMS=["Instagram","TikTok"];
export const FORMATS={Instagram:["Reel","Image","Carousel","Video"],TikTok:["Video","Slideshow"]};
export const FIELDS=["views","followers","age_hours","plays","likes","comments","saves","shares","reposts"];
export const LABELS={views:"Views",followers:"Followers",age_hours:"Post age (hours)",plays:"Independent plays",likes:"Likes",comments:"Comments",saves:"Saves",shares:"Shares",reposts:"Reposts"};
export const METHODS={mini_engagement:"Instagram engagement",view_reach:"View reach",play_reach:"Play reach",interaction_per_follower:"Interactions / follower",interaction_per_exposure:"Interactions / exposure",profile_signals:"Views and interactions per follower",profile_interactions:"Profile interactions per follower",profile_engagement_rate:"Profile interactions per view",insufficient:"Insufficient evidence",conflicting_zero:"Conflicting measurements",
  creator_reach_engagement:"Creator reach and engagement",creator_reach:"Creator reach",creator_interactions:"Creator interactions",tiktok_engagement_only:"Engagement only",zero_views:"Zero views"};
export const fmt=n=>n==null?"Unavailable":new Intl.NumberFormat(undefined,{maximumFractionDigits:2}).format(n);
export const date=n=>n==null?"Unknown":new Date(n*1000).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"});
export const localDate=(seconds=Date.now()/1000)=>{const d=new Date(seconds*1000);return new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,16)};
export const unix=s=>s?new Date(s).getTime()/1000:null;
export function link(url,label="Open post",protocols=["https:"]){
  try{if(!protocols.includes(new URL(url).protocol))return "";return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`}catch{return ""}
}
export function button(label,act,id="",cls=""){return `<button type="button" class="${esc(cls)}" data-act="${esc(act)}" data-id="${esc(id)}">${esc(label)}</button>`}
export function field(label,name,value="",type="text",attrs=""){return `<label class="field">${esc(label)}<input name="${esc(name)}" type="${type}" value="${esc(value)}" ${attrs}></label>`}
export function area(label,name,value="",rows=3){return `<label class="field">${esc(label)}<textarea name="${esc(name)}" rows="${rows}">${esc(value)}</textarea></label>`}
export function select(label,name,choices,value=""){
  const opts=choices.map(c=>{const [key,text]=Array.isArray(c)?c:[c,c];return `<option value="${esc(key)}" ${String(key)===String(value)?"selected":""}>${esc(text)}</option>`}).join("");
  return `<label class="field">${esc(label)}<select name="${esc(name)}">${opts}</select></label>`
}
export function checked(label,name,value=false){return `<label class="check"><input type="checkbox" name="${esc(name)}" ${value?"checked":""}>${esc(label)}</label>`}
export function head(title,description,action=""){return `<div class="page-head"><div><h1>${esc(title)}</h1><p>${esc(description)}</p></div><div class="actions">${action}</div></div>`}
export function panel(title,body){return `<div class="panel"><h2>${esc(title)}</h2>${body}</div>`}
export function empty(title,desc=""){return `<div class="empty"><strong>${esc(title)}</strong><p>${esc(desc)}</p></div>`}
export function badge(label,accent=false){return `<span class="badge ${accent?"accent":""}">${esc(label)}</span>`}
export function val(name,root=document){return root.querySelector('[name="'+name+'"]')?.value??""}
export function form(root){return Object.fromEntries(new FormData(root))}
let toastTimer;
export function notify(message){const t=$("#toast");t.textContent=message;clearTimeout(toastTimer);toastTimer=setTimeout(()=>{t.textContent=""},5500)}
export function fault(e){const m=e.message||"Request failed.";notify(m);const a=$("#dialog-content .form-error");if(a)a.textContent=m}
export async function api(path,method="GET",data){
  const opts={method,credentials:"same-origin",headers:{}};
  if(method!=="GET"){Object.assign(opts.headers,{"Content-Type":"application/json","X-Launchpad":"1","X-CSRF-Token":S.user?.csrf||""});opts.body=JSON.stringify(data||{})}
  const res=await fetch("/api/"+path,opts);let parsed;
  try{parsed=await res.json()}catch{throw Error("Start Launchpad with python3 run.py, then open the address in the terminal.")}
  if(!res.ok){const error=Error(parsed.error||"Request failed.");error.status=res.status;throw error}
  return parsed;
}
let openingWorkspace;
export async function ensureUser(){
  if(S.user)return S.user;
  if(!openingWorkspace)openingWorkspace=api("auth/guest","POST").then(r=>{setUser(r.user);return r.user}).finally(()=>{openingWorkspace=null});
  return openingWorkspace;
}
export function setUser(user){
  if(S.user&&S.user.csrf!==user?.csrf){
    for(const id of S.pages.keys())$("#"+id)?.replaceChildren();
    $("#dialog-content")?.replaceChildren();
  }
  S.user=user;S.cache={};$("#account-pill").textContent=user&&!user.guest?user.email:"My workspace"
}
export function on(action,callback){S.actions.set(action,callback)}
export function page(id,draw){S.pages.set(id,draw)}
export function goto(id){if(location.hash==="#"+id)void render();else location.hash=id}
export async function render(){
  let id=location.hash.slice(1)||"scraper";
  if(!S.pages.has(id)&&!["dashboard","analyzer"].includes(id))id="scraper";
  S.route=id;const token=++S.renderId;window.showPage(id);
  const nav=$("nav a[href='#"+id+"']");$("#crumb").textContent=nav?.textContent||"Workspace";
  for(const a of $$("nav a")){if(a===nav)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")}
  document.body.classList.remove("menu-open");$("#menu").setAttribute("aria-expanded","false");
  const draw=S.pages.get(id);
  if(draw){const target=$("#"+id);target.setAttribute("aria-busy","true");
    try{const result=await draw();if(S.renderId===token&&typeof result==="string")target.innerHTML=result}
    catch(e){if(S.renderId===token)target.innerHTML=empty("Unable to load this view",e.message)}
    finally{target.removeAttribute("aria-busy")}}
}
export function dialog(title,content,beforeClose=null){
  $("#dialog-title").textContent=title;$("#dialog-content").innerHTML=content+'<p class="error form-error" role="alert"></p>';
  S.beforeClose=beforeClose;if(!$("#modal").open)$("#modal").showModal();
}
export async function closeDialog(){if(S.beforeClose)await S.beforeClose();S.beforeClose=null;$("#modal").close();$("#dialog-content").replaceChildren()}
export function ask(text,accept){if(window.confirm(text))return accept()}
export function initHandlers(){
  document.addEventListener("click",async event=>{
    const go=event.target.closest("[data-go]");if(go){goto(go.dataset.go);return}
    const btn=event.target.closest("[data-act]");if(!btn)return;
    const cb=S.actions.get(btn.dataset.act);if(!cb)return;
    event.preventDefault();btn.disabled=true;try{await cb(btn.dataset.id,btn)}catch(e){fault(e)}finally{btn.disabled=false}
  });
  $("#menu").onclick=()=>{const open=document.body.classList.toggle("menu-open");$("#menu").setAttribute("aria-expanded",String(open))};
  $("#dialog-close").onclick=()=>closeDialog().catch(fault);
  $("#modal").addEventListener("cancel",e=>{e.preventDefault();closeDialog().catch(fault)});
  window.addEventListener("hashchange",()=>{render();window.scrollTo(0,0)});
}
export function metricsForm(grade={},includeAge=true){
  const states=grade.states||{},values=grade.metrics||{};
  return `<div class="metrics-form">${FIELDS.filter(k=>includeAge||k!=="age_hours").map(k=>{
    const state=states[k]||"not_reported";
    return `<div>${field(LABELS[k],"m_"+k,values[k]??"","number",'min="0" step="'+(k==="age_hours"?"any":"1")+'" placeholder="Unknown"')}
      ${select(LABELS[k]+" availability","s_"+k,[["auto","Use entered value"],["hidden","Hidden"],["disabled","Disabled"],["not_reported","Not reported"],["not_applicable","Not applicable"],["invalid","Invalid source"]],["observed","not_reported","missing"].includes(state)?"auto":state)}</div>`
  }).join("")}</div>`
}
export function readMetrics(root){
  const metrics={},reasons={};for(const k of FIELDS){const el=root.querySelector('[name="m_'+k+'"]');if(!el)continue;
    metrics[k]=el.value===""?null:Number(el.value);const status=val("s_"+k,root);if(status!=="auto")reasons[k]=status
  }return {metrics,reasons}
}
export function profileFacts(p){
  const counts=[["Followers","followers"],["Following","following"],["Posts","posts"],["Total likes","total_likes"],["Friends","friends"],["Liked posts","liked_posts"],["Highlights","highlights"],["IGTV videos","igtv"]];
  const text=[["Account created",p.joined||"Not reported"],["Country",p.country],["Category",p.category],["Account ID",p.account_id],
    ["Verified",p.verified==null?null:p.verified?"Yes":"No"],["Private",p.private==null?null:p.private?"Yes":"No"],["Business",p.business==null?null:p.business?"Yes":"No"]];
  return `<dl class="profile-facts">${[...counts.filter(([,k],i)=>i<2||p[k]!=null).map(([label,k])=>[label,p[k]==null?"Not reported":fmt(p[k])]),...text.filter(([,v])=>v!=null)].map(([label,v])=>`<div><dt>${esc(label)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>${p.biography?`<p>${esc(p.biography)}</p>`:""}${p.website?link(p.website,"Website"):""}`;
}
export function scoreFields(g){
  if(g.model==="instagram-profile")return ["likes","comments","followers"];
  if(g.model==="tiktok-post")return ["views","likes","comments","saves","shares","followers","age_hours"];
  return FIELDS;
}
export function breakdown(g){
  if(!g)return "";const rows=g.baseline?[
    ["Comparable posts",fmt(g.baseline.posts)],["Age at measurement",esc(g.baseline.age_band)],
    [g.baseline.metric==="views"?"Usual views (median)":"Usual weighted interactions (median)",fmt(g.baseline.median)],
    ["Multiple of usual performance",g.baseline_lift==null?"Unavailable":fmt(g.baseline_lift)+"×"],
    ["Weighted interactions",fmt(g.weighted_engagement)],["Weighted interactions per 100 views",g.engagement_rate==null?"Unavailable":fmt(100*g.engagement_rate)]
  ]:g.model==="instagram-profile"?[["Engagement per follower",g.engagement_rate==null?"Unavailable":fmt(100*g.engagement_rate)+"%"],["Comments per like",g.comment_rate==null?"Unavailable":fmt(100*g.comment_rate)+"%"]]:[["Weighted engagement",fmt(g.weighted_engagement)],["Exposure / follower",fmt(g.exposure_per_follower)],
    ["Observed engagement rate",g.engagement_rate==null?"Unavailable":fmt(100*g.engagement_rate)+"%"],["Age multiplier",g.age_adjustment==null?"Omitted":fmt(g.age_adjustment)],
    ...(!g.model?[["Replay bonus",g.play_adjustment==null?"Omitted":fmt(100*g.play_adjustment)+"%"]]:[])];
  return `<div class="badges">${badge(METHODS[g.method],true)} ${badge(g.observed+" of "+(g.applicable??g.total)+" applicable inputs observed")} ${badge(g.version)}</div>
    <strong class="hero-stat">${g.score==null?"N/A":fmt(g.score)+" / "+(g.score_max||100)}</strong><div class="formula">${esc(g.formula)}</div>
    ${rows.map(([k,v])=>`<div class="metric-row"><span>${k}</span><strong>${v}</strong></div>`).join("")}
    <p class="hint">${g.explanation.map(esc).join(" ")}</p><details><summary>Inputs and availability</summary><table><thead><tr><th>Metric</th><th>Count</th><th>Availability</th></tr></thead><tbody>${scoreFields(g).map(k=>`<tr><td>${k==="plays"&&g.model?"Plays":LABELS[k]}</td><td>${g.metrics[k]??"n/a"}</td><td>${esc(g.states[k].replaceAll("_"," "))}</td></tr>`).join("")}</tbody></table>
    <p class="hint">Comparison group: ${esc(g.comparison_group)}. Compare scores within this group.</p></details>`
}
export function csvFile(name,records){
  const cell=v=>{let s=v==null?"":String(v);if(/^[\s]*[=+@\-\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};
  const blob=new Blob(["\uFEFF"+records.map(row=>row.map(cell).join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"});
  const href=URL.createObjectURL(blob);const a=document.createElement("a");a.href=href;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(href),2000);
}
