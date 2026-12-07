import {$,S,PLATFORMS,FORMATS,METHODS,esc,fmt,date,localDate,unix,api,ensureUser,on,page,render,head,panel,empty,badge,field,select,button,form,val,dialog,closeDialog,notify,ask,link,breakdown,metricsForm,readMetrics,profileFacts,fault} from "./ui.js";
let profileTimer;
let data={accounts:[],posts:[]},focusIdea=null,activePost=null,detailPage=0;
const filters={account:"",from:"",to:"",metric:"followers",group:"",format:"",period:"day"};
const palette=["#b64461","#5278ad","#488565","#b57a19","#8f65a6","#348896"];
function followerHistory(a){const hasReal=a.history.some(o=>o.source!=="demo");return hasReal?a.history.filter(o=>o.source!=="demo"):a.history}
const accountBy=id=>data.accounts.find(x=>x.id===id);
function shown(time){return (!filters.from||time>=unix(filters.from+"T00:00"))&&(!filters.to||time<unix(filters.to+"T23:59:59")+1)}
function summaryDelta(obs,cutoff){const last=obs.at(-1);if(!last)return null;const base=obs.filter(r=>r.observed<=last.observed-cutoff).at(-1);return base?last.follower_count-base.follower_count:null}
function seriesChart(series,label){
  const kept=series.filter(s=>s.points.length);if(!kept.length)return empty("No measurements in this range","Add an observation or change the date filter.");
  const all=kept.flatMap(s=>s.points);const tmin=Math.min(...all.map(x=>x[0])),tmax=Math.max(...all.map(x=>x[0]));
  const max=Math.max(1,...all.map(x=>x[1])),w=660,h=210;
  const x=t=>50+(tmax===tmin?.5:(t-tmin)/(tmax-tmin))*590,y=n=>169-n/max*135;
  const chart=kept.map((s,index)=>{const c=palette[index%palette.length];const points=s.points.map(([t,v])=>x(t)+","+y(v)).join(" ");
    return `<polyline points="${points}" fill="none" stroke="${c}" stroke-width="2"/>`+
      s.points.map(([t,v])=>`<circle cx="${x(t)}" cy="${y(v)}" r="4.5" fill="${c}" tabindex="0"><title>${esc(s.name)} · ${date(t)} · ${fmt(v)}</title></circle>`).join("")}).join("");
  return `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)} over time">
    <line x1="50" y1="34" x2="640" y2="34" stroke="var(--line)"/><line x1="50" y1="169" x2="640" y2="169" stroke="var(--line)"/>
    <text x="2" y="38">${fmt(max)}</text><text x="16" y="172">0</text>${chart}<text x="50" y="195">${new Date(tmin*1000).toLocaleDateString()}</text>
    <text x="640" y="195" text-anchor="end">${new Date(tmax*1000).toLocaleDateString()}</text></svg>
    <div class="badges">${kept.map((s,i)=>`<span class="badge" style="border-left:4px solid ${palette[i%palette.length]}">${esc(s.name)}</span>`).join("")}</div>
    <details><summary>Chart data</summary><div class="scroll"><table><thead><tr><th>Series</th><th>Time</th><th>Value</th></tr></thead><tbody>${kept.map(s=>s.points.map(([t,v])=>`<tr><td>${esc(s.name)}</td><td>${date(t)}</td><td>${fmt(v)}</td></tr>`).join("")).join("")}</tbody></table></div></details>`;
}
function content(){
  const accounts=data.accounts.filter(a=>!filters.account||a.id===filters.account);
  const posts=data.posts.filter(p=>accounts.some(a=>a.id===p.account_id)&&(!filters.format||filters.format===p.media));
  const observations=p=>p.history.filter(m=>shown(m.observed)&&(!filters.group||m.breakdown.comparison_group===filters.group));
  let chart;
  if(filters.metric==="followers")chart=accounts.map(a=>({name:a.platform+" @"+a.handle,points:followerHistory(a).filter(o=>shown(o.observed)).map(o=>[o.observed,o.follower_count])}));
  else chart=posts.map(p=>({name:(accountBy(p.account_id)?.handle||"")+" · "+p.media+" · "+new Date(p.published*1000).toLocaleDateString(),points:observations(p).map(m=>{
    const g=m.breakdown;return [m.observed,filters.metric==="score"?g.score:filters.metric==="engagement"?g.weighted_engagement:filters.metric==="profile_visits"?m.profile_visits:g.metrics.views]}).filter(([,v])=>v!=null)}));
  const accountCards=accounts.map(a=>{const hist=followerHistory(a).filter(m=>shown(m.observed));const first=hist[0],last=hist.at(-1);
    const growth=hist.length>=2?last.follower_count-first.follower_count:null;
    return `<article class="record"><div class="card-head"><h3>${esc(a.label||"@"+a.handle)}</h3>${badge(a.platform)}</div>${link(a.profile_url,"@"+a.handle)}
     <div class="metric-row"><span>Current in range</span><strong>${fmt(last?.follower_count)}</strong></div>
     <p class="hint">Change ${fmt(growth)} · ${first?.follower_count&&growth!=null?fmt(growth/first.follower_count*100)+"%":"Percent unavailable"} · Following ${fmt(last?.following_count)}</p>
     <p class="hint">24-hour change ${fmt(summaryDelta(hist,86400))} · 7-day change ${fmt(summaryDelta(hist,7*86400))}</p>
     ${a.profile?.mode?`<details><summary>Account details · ${esc(a.profile.mode)}</summary>${a.profile.full_name?`<p>${esc(a.profile.full_name)}</p>`:""}${profileFacts(a.profile)}</details>`:""}
     ${a.profile_status?`<p class="hint">Profile lookup: ${esc(a.profile_status)} ${esc(a.profile_note||"")}</p>`:""}
     <div class="actions">${button("Refresh profile","refresh-account",a.id,"small")}${button("Add follower count","add-followers",a.id,"small")}${button("Delete account","remove-account",a.id,"quiet small")}</div></article>`
  }).join("");
  const ranked=posts.map(p=>[p,observations(p).at(-1)?.breakdown]).filter(([,g])=>g).sort(([,a],[,b])=>{
    if((a.score==null)!==(b.score==null))return a.score==null?1:-1;return a.comparison_group.localeCompare(b.comparison_group)||(b.score??-1)-(a.score??-1)});
  const rows=ranked.slice(detailPage*25,detailPage*25+25).map(([p,g])=>`<tr><td>${esc(accountBy(p.account_id).handle)}<br>${link(p.url,p.media)}</td><td>${date(p.published)}</td><td>${fmt(g.metrics.views)}</td><td>${fmt(g.score)}<br><small>${esc(METHODS[g.method])} · ${g.observed}/9</small></td><td>${button("Details","post-history",p.id,"small")}</td></tr>`).join("");
  const periods=new Map();
  for(const [p,g] of ranked){const iso=new Date(p.published*1000).toISOString();const bucket=filters.period==="month"?iso.slice(0,7):iso.slice(0,10);const k=p.media+" · "+bucket;const a=periods.get(k)||[];if(g.metrics.views!=null)a.push(g.metrics.views);periods.set(k,a)}
  return `<div class="columns"><div class="stack">${panel("Performance over time",seriesChart(chart,filters.metric))}${panel("Published posts",rows?`<div class="scroll"><table><thead><tr><th>Account / format</th><th>Published</th><th>Views</th><th>Score</th><th>History</th></tr></thead><tbody>${rows}</tbody></table></div><p class="hint">Ranked within matching score families and observed inputs.</p><div class="actions">${detailPage?button("Previous","prev-analytics"):""}${ranked.length>(detailPage+1)*25?button("Next","next-analytics"):""}</div>`:empty("No logged posts","Log a published post from here or your content plan."))}
    ${panel("Format and publishing period",periods.size?[...periods].map(([k,v])=>`<div class="metric-row"><span>${esc(k)}</span><strong>${v.length?fmt(v.reduce((a,b)=>a+b,0)/v.length):"Unavailable"} mean views</strong></div>`).join(""):empty("No publishing history"))}</div><div class="rail">${panel("Tracked accounts",accountCards||empty("No accounts yet","Add an Instagram or TikTok account to log measurements."))}</div></div>`;
}
page("analytics",async()=>{data=S.user?await api("analytics"):{accounts:[],posts:[]};
  clearTimeout(profileTimer);
  if(data.accounts.some(a=>["Queued","Running"].includes(a.profile_status))){
    profileTimer=setTimeout(async function poll(){
      if(S.route!=="analytics")return;
      try{
        data=await api("analytics");
        if(S.route!=="analytics")return;
        $("#analytics-content").innerHTML=content();
        if(data.accounts.some(a=>["Queued","Running"].includes(a.profile_status)))profileTimer=setTimeout(poll,1400);
      }catch(e){fault(e)}
    },1000);
  }
  if(S.cache.publishIdea){focusIdea=S.cache.publishIdea;delete S.cache.publishIdea;queueMicrotask(()=>openPublish())}
  const groups=[...new Set(data.posts.flatMap(p=>p.history.map(m=>m.breakdown.comparison_group)))];
  return head("Account Analytics","Track follower growth and compare published posts.",button("Forecast lab","open-lab")+button("Add account","add-account")+button("Log published post","new-published","","primary"))+
    `<div class="toolbar" id="analytics-filters">${select("Account","account",[["","All accounts"],...data.accounts.map(a=>[a.id,a.platform+" @"+a.handle])],filters.account)}
    ${field("From","from",filters.from,"date")}${field("Through","to",filters.to,"date")}
    ${select("Chart metric","metric",[["followers","Followers"],["views","Views"],["profile_visits","Profile visits"],["engagement","Weighted engagement"],["score","Virality score"]],filters.metric)}
    ${select("Score comparison group","group",[["","All groups"],...groups],filters.group)}${select("Format","format",[["","All formats"],...new Set(Object.values(FORMATS).flat())],filters.format)}
    ${select("Publishing period","period",[["day","Day"],["month","Month"]],filters.period)}</div><div id="analytics-content">${content()}</div>`});
document.addEventListener("input",e=>{if(e.target.closest("#analytics-filters")){filters[e.target.name]=e.target.value;detailPage=0;$("#analytics-content").innerHTML=content()}});
on("next-analytics",()=>{detailPage++;$("#analytics-content").innerHTML=content()});on("prev-analytics",()=>{detailPage--;$("#analytics-content").innerHTML=content()});
const lookupSources=[["manual","Enter manually"],["live","Scrape live profile"],["demo","Try a demo profile"]];
on("add-account",async()=>{
  await ensureUser();
  dialog("Track an account",`<form id="account-form" class="tools">${select("Platform","platform",PLATFORMS,focusIdea?.platform)}${field("Creator handle","handle","","text","required")}${field("Account label (optional)","label")}${select("Account data","profile_mode",lookupSources,"manual")}${button("Save account","save-account","","primary")}</form>`);
});
async function lookupTerms(path,settings){
  const q=await api(path,"POST",settings);
  if(!q.ready)throw Error(q.reason);
  if(settings.mode==="live"&&!window.confirm(`Fetch this profile for an estimated ${fmt(q.estimated_credits)} credits? ${q.unlimited?"Your test balance is unlimited.":"Maximum reservation: "+q.max_credits+" credits."}`))return null;
  return {funding:q.source,price_version:q.version,max_credits:q.max_credits,request_id:crypto.randomUUID()};
}
on("save-account",async()=>{
  const f=$("#account-form");if(!f.reportValidity())return;
  const b=form(f);
  if(b.profile_mode&&b.profile_mode!=="manual"){
    const terms=await lookupTerms("accounts/profile-quote",{platform:b.platform,handle:b.handle,mode:b.profile_mode});
    if(!terms)return;
    Object.assign(b,terms);
  }
  const result=await api("accounts","POST",b);await closeDialog();await render();
  if(focusIdea)openPublish();else notify(result.profile_job?"Account added. Profile lookup queued.":"Account added.");
});
on("refresh-account",id=>dialog("Refresh account profile",`<form id="refresh-profile" class="tools">${select("Data source","mode",lookupSources.slice(1),accountBy(id)?.profile?.mode||"live")}${button("Fetch profile","fetch-profile",id,"primary")}</form>`));
on("fetch-profile",async id=>{
  const b=form($("#refresh-profile")),path="accounts/"+id+"/profile";
  const terms=await lookupTerms(path+"-quote",b);if(!terms)return;
  await api(path,"POST",{...b,...terms});await closeDialog();await render();notify("Profile lookup queued.");
});
on("remove-account",id=>ask("Delete this account, its follower history and all its published post measurements?",async()=>{await api("accounts/"+id,"DELETE");filters.account="";await render()}));
on("add-followers",id=>dialog("Follower observation",`<form id="followers-form" class="tools">${field("Observation time","observed",localDate(),"datetime-local","required")}${field("Followers","followers","","number",'required min="0" step="1"')}${field("Following (optional)","following","","number",'min="0" step="1"')}${button("Save observation","save-followers",id,"primary")}</form>`));
on("save-followers",async id=>{const f=$("#followers-form");if(!f.reportValidity())return;const b=form(f);await api("accounts/"+id+"/observations","POST",{...b,observed:unix(b.observed)});await closeDialog();await render()});
function openPublish(post=null){
  activePost=post;const accounts=data.accounts.filter(a=>!focusIdea?.platform||a.platform===focusIdea.platform);
  if(!accounts.length){dialog("Log published post",empty("Add a tracked account first",focusIdea?"Your content idea stays linked while you add the account.":"Choose an Instagram or TikTok account for this post.")+button("Add account","add-account","","primary"));return}
  const account=post?accountBy(post.account_id):accounts[0];const info=post?"":`<div class="grid2">${select("Account","account_id",accounts.map(a=>[a.id,a.platform+" @"+a.handle]),account.id)}<div id="format-choice">${select("Post format","media",FORMATS[account.platform])}</div></div>
    ${field("Published URL","url",focusIdea?.url||"","url","required")}${field("Published at","published",localDate(),"datetime-local","required")}`;
  dialog(post?"New post measurement":"Log published post",`<form id="published-form" class="tools">${focusIdea?'<p class="notice">Linked idea: '+esc(focusIdea.title||"Untitled idea")+'</p>':""}${info}
    ${field("Measured at","observed",localDate(),"datetime-local","required")}<p class="hint">Enter the follower count at posting or measurement. Blank metrics remain unknown.</p>${field("Profile visits","profile_visits","","number",'min="0" step="1" placeholder="Unknown"')}${metricsForm({},false)}${button("Save measurement","save-published","","primary")}</form>`)
}
document.addEventListener("change",e=>{if(e.target.closest("#published-form")&&e.target.name==="account_id")$("#format-choice").innerHTML=select("Post format","media",FORMATS[accountBy(e.target.value).platform])});
on("new-published",async()=>{await ensureUser();focusIdea=null;openPublish()});
on("save-published",async()=>{const f=$("#published-form");if(!f.reportValidity())return;const v=form(f);const payload={profile_visits:v.profile_visits===""?null:v.profile_visits,account_id:v.account_id,url:v.url,media:v.media,published:unix(v.published),observed:unix(v.observed),idea_id:focusIdea?.id||null,...readMetrics(f)};
  await api("published"+(activePost?"/"+activePost.id+"/observations":""),"POST",payload);focusIdea=null;activePost=null;await closeDialog();await render();notify("Measurement saved.")});
on("post-history",id=>{const p=data.posts.find(x=>x.id===id);dialog("Post performance",`<p>${link(p.url,"Open published post")} · ${p.media} · ${date(p.published)}</p>
   <p class="hint">${p.idea_id?"Linked to content plan":"Manually logged"}${p.source_id?" and source reference":""}</p><div class="actions">${button("Add measurement","new-measurement",id)}${button("Delete post","delete-published",id,"quiet danger")}</div>
   ${seriesChart([{name:"Views",points:p.history.filter(m=>m.breakdown.metrics.views!=null).map(m=>[m.observed,m.breakdown.metrics.views])}],"Views")}
   ${p.history.slice().reverse().map(m=>`<details><summary>${date(m.observed)} · ${fmt(m.breakdown.score)}</summary><p>Profile visits · ${fmt(m.profile_visits)}</p>${breakdown(m.breakdown)}</details>`).join("")}`)});
on("new-measurement",id=>{focusIdea=null;openPublish(data.posts.find(i=>i.id===id))});
on("delete-published",id=>ask("Delete this post and its measurements?",async()=>{await api("published/"+id,"DELETE");await closeDialog();await render()}));

let labPlatform="Instagram";
async function showLab(){
  await ensureUser();
  const r=await api("learning","POST",{action:"status",platform:labPlatform});
  const active=r.versions.find(v=>v.active);
  const options=r.forecastable.map(id=>{const p=data.posts.find(x=>x.id===id);return [id,p?p.url:id]});
  dialog("24-hour view forecast",`<div class="tools"><div class="actions">${PLATFORMS.map(p=>button(p,"lab-platform",p,p===labPlatform?"primary":"")).join("")}</div>
    <p><strong>${r.eligible} of ${r.required} eligible ${esc(labPlatform)} posts</strong></p>
    <p class="hint">Qualifying posts need a view measurement at 1 to 6 hours and another at 23 to 25 hours. Only your manually logged, published posts enter training.</p>
    ${r.eligible>=r.required?button("Evaluate models","train-model","","primary"):""}
    ${active?`<div class="notice"><strong>Active model: ${esc(active.report.selected)}</strong><p>Held-out mean error: ${fmt(active.report.test_mae)} views. Recent mean error: ${fmt(r.recent_mae)} across ${r.recent_outcomes} settled predictions.</p></div>`:""}
    ${active&&options.length?select("Post to forecast","forecast-post",options)+button("Estimate 24-hour views","predict-post"):""}<div id="forecast-value" role="status"></div>
    ${r.versions.map(v=>`<details><summary>${date(v.created)} · ${esc(v.report.selected)}${v.active?" (active)":""}</summary>
      <p>Train, validation, test: ${v.report.split_sizes.map(fmt).join(", ")}. Test MAE: ${fmt(v.report.test_mae)} views.</p>
      ${Object.entries(v.report.validation_mae).map(([k,n])=>`<div class="metric-row"><span>${esc(k)}</span><strong>${fmt(n)} MAE</strong></div>`).join("")}
      ${v.active?"":button("Activate version","activate-model",v.id)}</details>`).join("")}</div>`)
}
on("open-lab",showLab);
on("lab-platform",async p=>{labPlatform=p;await showLab()});
on("train-model",async()=>{await api("learning","POST",{action:"train",platform:labPlatform});await showLab();notify("Evaluation saved.")});
on("activate-model",async id=>{await api("learning","POST",{action:"activate",platform:labPlatform,id});await showLab()});
on("predict-post",async()=>{const r=await api("learning","POST",{action:"predict",platform:labPlatform,post_id:val("forecast-post",$("#dialog-content"))});
  $("#forecast-value").textContent=`Estimated 24-hour views: ${fmt(r.expected_views)}. Historical mean absolute error: ${fmt(r.historical_test_mae)} views.`});
