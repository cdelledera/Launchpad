import {$,$$,S,PLATFORMS,esc,date,fmt,api,ensureUser,setUser,on,page,render,goto,head,panel,empty,badge,field,select,button,form,val,dialog,closeDialog,notify,ask,fault,breakdown,metricsForm,readMetrics,initHandlers} from "./ui.js";
import {resetResearch} from "./research.js";
import "./planner.js";
import "./analytics.js";
import "./editor.js";

const icons={home:"M3 10l9-7 9 7v10H3z M9 20v-6h6v6",search:"M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",clock:"M12 6v6l4 2 M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",group:"M3 19v-2a4 4 0 0 1 4-4h2a4 4 0 0 1 4 4v2 M11 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0 M16 5a3 3 0 0 1 0 6 M16 14a4 4 0 0 1 5 4v1",board:"M3 4h18v16H3z M9 4v16 M15 4v16",chart:"M3 4v16h18 M6 15l5-5 4 2 5-7",film:"M3 4h18v16H3z M7 4v16 M17 4v16 M3 9h4 M3 15h4 M17 9h4 M17 15h4",play:"M3 6h18v12H3z M10 9l5 3-5 3z",script:"M5 3h10l4 4v14H5z M14 3v5h5 M8 12h8 M8 16h6",settings:"M3 7h8 M15 7h6 M3 17h3 M10 17h11 M15 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M10 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0"};
for(const a of $$("nav [data-icon]"))a.insertAdjacentHTML("afterbegin",`<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[a.dataset.icon]}"/></svg>`);
on("calculator",()=>dialog("Virality score calculator",`<form id="score-form" class="tools">${select("Platform","platform",PLATFORMS)}<p class="hint">Use observed zeros. Leave missing counts empty or select their availability.</p>${metricsForm()}${button("Calculate score","calculate","","primary")}</form><div class="section-gap" id="score-out"></div>`));
on("calculate",async()=>{const f=$("#score-form");if(!f.reportValidity())return;const g=await api("score","POST",{platform:val("platform",f),...readMetrics(f)});$("#score-out").innerHTML=breakdown(g)});
page("home",async()=>{const [runs,ideas,analytics]=S.user?await Promise.all([api("jobs"),api("ideas"),api("analytics")]):[{jobs:[]},{ideas:[]},{accounts:[],posts:[]}];
  return head("Workspace dashboard","Your collections, content plans and published posts.",button("Score calculator","calculator"))+
    `<div class="grid4">${[["Collections",runs.jobs.length,"history"],["Content ideas",ideas.ideas.length,"organizer"],["Tracked accounts",analytics.accounts.length,"analytics"],["Published posts",analytics.posts.length,"analytics"]].map(([n,v,p])=>`<a class="panel" href="#${p}" style="text-decoration:none"><span class="muted">${n}</span><strong class="hero-stat">${v}</strong></a>`).join("")}</div>
    <div class="columns section-gap">${panel("Recent collections",runs.jobs.slice(0,5).map(j=>`<div class="record card-head"><div><strong>${esc(j.name)}</strong><p class="hint">${date(j.created)} · ${j.saved} saved · ${esc(j.config.mode)}</p></div>${button("Open run","open-run",j.id,"small")}</div>`).join("")||empty("No collections yet","Choose a platform and creator handles to start.")+'<a class="button primary" href="#scraper">Open Content Scraper</a>')}
    ${panel("Upcoming content",ideas.ideas.filter(i=>i.status!=="Complete").slice(0,5).map(i=>`<div class="record"><strong>${esc(i.title||i.overall||"Untitled idea")}</strong><p class="hint">${i.platform} · ${i.status}</p></div>`).join("")||empty("No upcoming ideas","Save an original plan or use a reference from a scrape."))}</div>`});
const authForm=()=>`<details><summary>Sign in to an existing account</summary><form id="auth-form" class="tools">
  ${field("Email","email","","email",'required autocomplete="username" maxlength="254"')}
  ${field("Password","password","","password",'required autocomplete="current-password" maxlength="256"')}
  ${button("Sign in","authenticate","login","primary")}</form></details>`;
page("settings",async()=>{
  await ensureUser();
  const wallet=await api("credits");
  const appearance=panel("Appearance",`<div class="actions">${["light","dark"].map(t=>`<button data-act="theme" data-id="${t}" aria-pressed="${document.documentElement.dataset.theme===t}">${t==="light"?"Light mode":"Dark mode"}</button>`).join("")}</div>`);
  const pricingPanel=panel("Scrape credits",wallet.credits_required?`<div class="metric-row"><span>Your workspace</span><strong>${fmt(wallet.workspace_balance)} credits</strong></div>
    <div class="metric-row"><span>Shared trial pool</span><strong>${wallet.host_key?fmt(wallet.shared_balance)+" credits":"Unavailable"}</strong></div>
    <p class="hint">One hosted credit has a face value of $0.01. Each live quote shows the maximum reservation. Unused credits return after the provider confirms the cost.</p>
    <p class="hint">Workspace ID for credit grants</p><code class="workspace-id">${esc(wallet.workspace_id)}</code>`:
    '<div class="metric-row"><span>Live testing</span><strong>0 credits per scrape</strong></div><p class="hint">Credit billing is paused. Live scrapes use the host’s Apify account. Sample scrapes run locally.</p>');
  const catalogs=[["Instagram profiles","Instagram","instagram-profile"],["TikTok posts","TikTok","tiktok-post"],["Instagram references","Instagram","instagram-reference"],["Manual Instagram","Instagram",""],["Manual TikTok","TikTok",""]];
  const rules=panel("Scoring rules",`<p class="hint">Download the equations for every missing, zero and positive combination each source supports.</p>
    <div class="actions">${catalogs.map(([label,platform,model])=>'<a class="button" href="/api/formulas.csv?platform='+platform+(model?'&amp;model='+model:'')+'" download>'+label+' CSV</a>').join("")}${button("Try calculator","calculator")}</div>`);
  const accountPanel=panel("Your workspace",S.user.guest?
    '<p class="hint">This browser cookie opens your workspace for 180 days. Clearing the cookie removes your access.</p>'+authForm():
    `<strong>${esc(S.user.email)}</strong><p class="hint">Private creator workspace</p>${button("Sign out","logout")}`);
  return head("Settings","Manage your workspace, appearance and scrape credits.")+
    `<div class="columns"><div class="stack">${appearance}${rules}</div><div class="rail">${pricingPanel}${accountPanel}${panel("Workspace data",button("Delete workspace","erase-workspace","","danger"))}</div></div>`;
});
on("theme",id=>{if(!["light","dark"].includes(id))return;document.documentElement.dataset.theme=id;try{localStorage.setItem("launchpad-theme",id)}catch{}for(const b of $$('[data-act="theme"]'))b.setAttribute("aria-pressed",String(b.dataset.id===id))});
on("authenticate",async mode=>{const f=$("#auth-form");if(!f.reportValidity())return;const b=form(f);f.elements.password.value="";const result=await api("auth/"+mode,"POST",b);resetResearch();setUser(result.user);await render();notify(mode==="signup"?"Account created.":"Signed in.")});
on("logout",async()=>{const result=await api("auth/logout","POST");resetResearch();setUser(result.user||null);await ensureUser();await render()});
on("erase-workspace",()=>dialog("Delete workspace",field("Type DELETE to permanently delete this workspace","confirm")+button("Delete permanently","erase-confirm","","danger")));
on("erase-confirm",async()=>{await api("workspace","DELETE",{confirm:val("confirm",$("#dialog-content"))});resetResearch();setUser(null);await closeDialog();await render()});
document.addEventListener("submit",e=>{if(e.target.id==="scrape-form")return;e.preventDefault();const button=e.target.querySelector("[data-act]");if(button&&["auth-form","account-form","group-form"].includes(e.target.id))button.click()});
initHandlers();
try{const res=await api("session");setUser(res.user);await ensureUser()}catch(e){notify(e.message)}
await render();
