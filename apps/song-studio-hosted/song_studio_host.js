"use strict";
const $=id=>document.getElementById(id);
let config,token,seq=0,tools=[],project=null,run=null,breakdownInfo=null,dirty=false,viewEpoch=0,routeLock=false,loading=false,saving=false;
let lastSongHash=sessionStorage.getItem("studio-last-song")||"",songQuery="",historyFilter="all";
const pageNames={songs:"My songs",new:"New song",settings:"Your account",tests:"Test projects",overview:"Overview",lyrics:"Lyrics",style:"Style",references:"References",versions:"History"};
const el=(tag,text="",cls="")=>{const n=document.createElement(tag);if(text!=="")n.textContent=text;if(cls)n.className=cls;return n};
const add=(parent,...nodes)=>{parent.append(...nodes);return parent};
function notice(text="",error=false){$("notice").hidden=!text;$("notice").textContent=text;$("notice").className="notice"+(error?" error":"")}
function safe(fn){return async e=>{e?.preventDefault?.();const b=e?.currentTarget;if(b?.tagName==="BUTTON")b.disabled=true;try{await fn(e)}catch(err){notice(err.message||"Something went wrong. Try again.",true)}finally{if(b?.tagName==="BUTTON")b.disabled=false}}}
const ICON_IDS=new Set(["songs","add","overview","lyrics","style","references","history","account","copy","save","external","undo","search","assist","arrangement","breakdown","review","approve","refresh","download","remove","back","compare","edit","signout","package","note"]);
function studioIcon(key){
 if(!ICON_IDS.has(key))throw Error("Unknown studio icon");
 const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),use=document.createElementNS(ns,"use");
 for(const [k,v] of Object.entries({viewBox:"0 0 24 24",width:"18",height:"18",class:"studio-icon","aria-hidden":"true",focusable:"false"}))svg.setAttribute(k,v);
 use.setAttribute("href","/studio-icons.svg#"+key);svg.append(use);return svg
}
function actionIcon(text){
 if(/^Copy(?: |$)/.test(text))return "copy";
 if(/^Save(?: |$)/.test(text))return "save";
 if(/^(?:Add |\+ )/.test(text))return "add";
 if(/^Restore(?: |$)/.test(text))return "undo";
 if(/^Compare /.test(text))return "compare";
 if(/^Open (?:Suno|ChatGPT)$/.test(text))return "external";
 if(/^Continue (?:with|in) ChatGPT$/.test(text)||text==="Request AI suggestion")return "assist";
 if(/^Refresh /.test(text)||text==="Update song methods"||text==="Try another")return "refresh";
 if(/^Download /.test(text))return "download";
 return ({"Remove":"remove","Check current line":"search","Study lyric structure":"review","Build bar plan & prompts":"breakdown","Preview prompts":"review","Approve for Suno":"approve","Keep arrangement":"arrangement","Start separate breakdown song":"add","Apply suggestion":"approve","Looks good":"approve","Sign out":"signout"})[text]||null
}
function attachActionIcon(node,text){const key=actionIcon(text);if(key){if(text.startsWith("+ ")){node.textContent=text.slice(2);node.setAttribute("aria-label","Add "+text.slice(2))}node.classList.add("with-icon");node.prepend(studioIcon(key))}return node}
function btn(text,fn,cls="secondary"){const b=el("button",text,cls);b.type="button";b.addEventListener("click",safe(fn));return attachActionIcon(b,text)}
function link(text,href,cls=""){const a=el("a",text,cls);a.href=href;return attachActionIcon(a,text)}
function field(label,value="",opts={}){const box=el("label","","field");box.append(el("span",label));const input=el(opts.rows?"textarea":"input");if(opts.rows)input.rows=opts.rows;else input.type=opts.type||"text";input.value=value;input.placeholder=opts.placeholder||"";if(opts.max)input.maxLength=opts.max;if(opts.required)input.required=true;if(opts.cls)input.className=opts.cls;box.append(input);return [box,input]}
function selectField(label,options,value){const box=el("label","","field");box.append(el("span",label));const s=el("select");for(const [v,t] of options){const o=el("option",t);o.value=v;s.append(o)}s.value=value;box.append(s);return [box,s]}
function heading(title,description,action){const h=el("div","","heading"),left=el("div");add(left,el("h1",title),el("p",description));h.append(left);if(action)h.append(action);$("page").append(h);return h}
function panel(title,description){const p=el("section","","panel");add(p,el("h2",title));if(description)p.append(el("p",description));return p}
function chip(text,done=false){return el("span",text,"chip"+(done?" done":""))}
function copy(text,label="Copied"){return navigator.clipboard.writeText(text).then(()=>notice(label))}
function validRun(x){return /^[a-f0-9]{32}$/.test(x||"")}
const b64url=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
const random=()=>b64url(crypto.getRandomValues(new Uint8Array(32)));
async function login(){
 if(!config?.client_id)throw Error("Sign-in is temporarily unavailable. Please try again later.");
 const state=random(),verifier=random(),challenge=b64url(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(verifier)));
 sessionStorage.setItem("studio-pkce",JSON.stringify({state,verifier,returnTo:location.hash}));
 const q=new URLSearchParams({client_id:config.client_id,response_type:"code",redirect_uri:location.origin+"/",scope:config.scope,audience:config.resource,resource:config.resource,state,code_challenge:challenge,code_challenge_method:"S256"});
 location.assign(config.issuer+"authorize?"+q)
}
async function callback(){
 const q=new URLSearchParams(location.search);if(!q.has("code"))return;
 const saved=sessionStorage.getItem("studio-pkce");sessionStorage.removeItem("studio-pkce");history.replaceState(null,"","/");
 if(!saved)throw Error("No matching sign-in session.");
 const p=JSON.parse(saved);if(p.state!==q.get("state"))throw Error("Sign-in session mismatch.");
 const r=await fetch(config.issuer+"oauth/token",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({grant_type:"authorization_code",client_id:config.client_id,code:q.get("code"),redirect_uri:location.origin+"/",code_verifier:p.verifier})});
 if(!r.ok)throw Error("Sign-in failed. Try again.");const obj=await r.json();if(typeof obj.access_token!=="string")throw Error("Sign-in failed.");token=obj.access_token;
 if(/^#(?:songs|new|settings|tests|song\/[a-f0-9]{32}(?:\/(?:lyrics|style|references|versions))?)$/.test(p.returnTo||""))history.replaceState(null,"","/"+p.returnTo)
}
async function request(path,opts={}){
 if(!token)throw Error("Sign in to open your songs.");
 const r=await fetch(path,{...opts,headers:{...opts.headers,Authorization:"Bearer "+token},cache:"no-store"});
 if(r.status===401||r.status===403){token=undefined;$("login").hidden=false;$("logout").hidden=true;$("connection").textContent="Signed out";throw Error("Your session ended. Sign in again.")}
 if(r.status===409&&path==="/api/songs/save")throw Error("Song changed elsewhere. Copy your edits before reloading.");
 if(!r.ok){let msg="We could not complete that request. Please try again.";if(path.startsWith("/api/songs/breakdown")){try{const j=await r.json();if(typeof j?.error==="string"&&j.error.trim())msg=j.error}catch{}}const err=Error(msg);err.httpStatus=r.status;throw err}return r
}
async function rpc(method,params={}){
 const r=await request("/mcp",{method:"POST",headers:{"Content-Type":"application/json",Accept:"application/json, text/event-stream","MCP-Protocol-Version":"2025-11-25"},body:JSON.stringify({jsonrpc:"2.0",id:++seq,method,params})});
 const v=await r.json();if(v.error)throw Error("We could not complete that action. Please try again.");return v.result
}
async function call(name,args={}){const r=await rpc("tools/call",{name,arguments:args});if(r.isError){const t=r.content?.find(x=>x.type==="text")?.text||"";throw Error(/Song changed elsewhere/.test(t)?"Song changed elsewhere. Copy your edits before reloading.":"Studio could not complete that action. Check your input or try again.")}if(r.structuredContent!==undefined)return r.structuredContent.result??r.structuredContent;const t=r.content?.find(x=>x.type==="text")?.text;return t?JSON.parse(t):r}
function go(hash){location.hash=hash}
function songPath(hash){const m=/^#song\/([a-f0-9]{32})(?:\/(lyrics|style|references|versions))?$/.exec(hash);return m?{id:m[1],tab:m[2]||""}:null}
function returnLink(){if(lastSongHash&&songPath(lastSongHash))return link("← Back to song",lastSongHash,"quiet");return link("← My songs","#songs","quiet")}
function setCrumbs(parts){const box=$("breadcrumbs");box.replaceChildren();for(const [i,part] of parts.entries()){if(i)box.append(el("span"," / ","crumb-sep"));box.append(part[1]?link(part[0],part[1]):el("span",part[0],"crumb-current"))}}
function labelField(k){return {title:"Title",lyrics:"Lyrics",style:"Style",exclude:"Exclude",reference_notes:"References",arrangement_note:"Arrangement"}[k]||k}
function pageHero(title,desc,action,view){const h=heading(title,desc,action);h.classList.add("page-hero");h.dataset.art=view;return h}

function signedOut(){
 document.body.dataset.session="guest";
 const root=el("section","","launch-welcome"),hero=el("div","","launch-hero"),intro=el("div","","launch-intro");
 add(intro,el("span","SONGWRITING FOR SUNO & UDIO","kicker"),el("h1","Build your song before you hit Generate."),el("p","Write and revise lyrics, check how the words fit, and build a detailed music prompt you can take to Suno or Udio."),btn("Sign in",login,"primary launch-cta"));
 const canvas=el("div","","launch-canvas"),head=el("div","","launch-canvas-head");
 add(head,el("span","Song workspace","launch-canvas-title"),el("span","New draft","launch-muted"));
 const tabs=el("div","","launch-canvas-tabs");
 for(const t of ["Lyrics","Sound","References","History"])tabs.append(el("span",t));
 const lyric=el("div","","launch-canvas-body");add(lyric,el("span","LYRIC EDITOR","kicker"),el("h3","Start with an idea."),el("p","Start with your own lyrics, or describe what you want the song to be about."));
 for(let i=0;i<3;i++)lyric.append(el("div","","launch-staff"));
 const sound=el("div","","launch-canvas-sound");add(sound,el("span","MUSICAL DIRECTION","kicker"),el("p","Choose the genre, tempo, instruments and type of vocals you want."));
 const wave=el("div","","launch-wave");for(const n of [10,18,28,16,38,24,46,20,32,14,36,24,12,28,18,42,25,13,22,10,28,15,8]){const bar=el("i");bar.dataset.level=String(n);wave.append(bar)}sound.append(wave);
 add(canvas,head,tabs,lyric,sound);add(hero,intro,canvas);root.append(hero);
 const band=el("div","","launch-benefits");
 for(const [num,n,d] of [["01","Fix the line, not the whole song","Select a lyric and ask for another version. Check rhymes and syllables when the words are not fitting the music."],["02","Build a prompt for the sound you want","Choose the tempo, instruments and vocals. Plan your song length, then copy your style prompt into your music generator."],["03","Pick up where you left off","Save your lyrics and music prompts together. Compare earlier versions, bring back a line you liked and keep working without starting over."]]){
  const c=el("article","","launch-benefit");add(c,el("span",num,"launch-number"),el("h2",n),el("p",d));band.append(c)
 }root.append(band);
 const offer=el("section","","launch-offer"),left=el("div"),right=el("div","","launch-price");
 add(left,el("span","MEMBERSHIP","kicker"),el("h2","One workspace for your songs."));
 const terms=config?.membership;
 if(terms?.available===true&&terms.currency==="usd"&&Number.isSafeInteger(terms.price_cents)&&Number.isSafeInteger(terms.trial_days)&&terms.interval==="month"){
  add(right,el("strong",new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(terms.price_cents/100)),el("span"," / month"),el("p",terms.trial_days+"-day free trial · Cancel online"));add(offer,left,right);root.append(offer)
 }
 $("page").append(root)
}
function dateLabel(s){if(!s)return"Not saved yet";const d=new Date(s);return Number.isFinite(+d)?d.toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"}):"Saved"}
async function songs(epoch,testOnly=false){
 if(!token)return signedOut();
 pageHero(testOnly?"Test projects":"My songs",testOnly?"Internal checks, kept separate from your music.":"Your songs, all in one place.",testOnly?link("← Settings","#settings","quiet"):add(el("div","","actions"),...(lastSongHash&&songPath(lastSongHash)?[link("Continue last song",lastSongHash,"quiet")]:[]),link("＋ New song","#new","primary")),testOnly?"tests":"songs");
 const [box,input]=field("Find a song",testOnly?"":songQuery,{placeholder:"Search by title…"});$("page").append(box);
 const grid=el("div","","grid");$("page").append(grid);grid.append(el("p","Loading songs…"));
 const allRows=await call("list_song_runs",{limit:100});if(epoch!==viewEpoch)return;const rows=allRows.filter(r=>Boolean(r.test_project)===testOnly);
 function render(){grid.replaceChildren();grid.hidden=false;const q=input.value.toLowerCase().trim();if(!testOnly)songQuery=input.value;const matches=rows.filter(r=>String(r.title||"").toLowerCase().includes(q));
 if(!matches.length){if(!q&&!rows.length&&!testOnly)grid.append($("empty-template").content.cloneNode(true));else grid.append(el("p",testOnly?"No test projects.":"No songs match your search."));return}
 for(const r of matches){if(!validRun(r.run_id))continue;const isInst=r.mode==="instrumental";const c=link("","#song/"+r.run_id,"card song-card");add(c,add(el("span","","art-slot art-song"),studioIcon("note")),el("h2",r.title||"Untitled song"),el("p",isInst?(r.has_style?"Instrumental breakdown":"New breakdown"):r.has_lyrics&&r.has_style?"Lyrics & sound":r.has_lyrics?"Lyrics":r.has_style?"Sound":"New song","excerpt"));const chips=el("div","","chip-row");add(chips,chip(isInst?(r.has_lyrics?"Cues":"Add cues"):r.has_lyrics?"Lyrics":"Add lyrics",r.has_lyrics),chip(r.has_style?"Style":"Add style",r.has_style));add(c,chips,el("span",dateLabel(r.updated_at||r.created),"meta"));grid.append(c)}}
 input.addEventListener("input",render);render()
}
const CREATE_PENDING="studio-pending-create-v1";
function pendingCreation(){
 const raw=sessionStorage.getItem(CREATE_PENDING);
 if(!raw)return null;
 const p=JSON.parse(raw);
 if(!p||!validRun(p.request_id)||typeof p.title!=="string"||typeof p.brief!=="string"||!["","lyrics","style","breakdown"].includes(p.view)||(p.songMode!==undefined&&!["compose","instrumental"].includes(p.songMode)))throw Error("Song creation could not be recovered. Please contact support.");
 return p
}
function randomHex16(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join("")}
async function startSeparateBreakdownSong(){
 if(dirty)throw Error("Save your current song edits first so nothing is lost.");
 const baseTitle=(project?.title||"").trim(),name=baseTitle?baseTitle+" (Breakdown)":"Instrumental breakdown";
 const brief=(run?.manifest?.brief||"").trim()||"30-second heavy instrumental metal breakdown";
 const response=await request("/api/songs/create",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({request_id:randomHex16(),title:name.slice(0,200),brief:brief.slice(0,8000),mode:"instrumental"})});
 const result=await response.json();
 if(!validRun(result.run_id))throw Error("Breakdown song creation could not be confirmed.");
 dirty=false;project=null;run=null;breakdownInfo=null;go("#song/"+result.run_id+"/style");
}
function newSong(){
 if(!token)return signedOut();
 pageHero("New song","Start with a lyric, a sound, or an idea.",returnLink(),"new");
 const pending=pendingCreation(),epoch=viewEpoch;
 const p=panel("Song details"),form=el("form"),[tb,title]=field("Song title",pending?.title||"",{placeholder:"Untitled song",max:200}),[ib,idea]=field("What's the idea?",pending?.brief||"",{rows:4,placeholder:"A story, emotion, sound, or anything you want to explore.",max:8000}),[mb,mode]=selectField("Where do you want to begin?",[["lyrics","Lyrics"],["style","Style"],["breakdown","Instrumental breakdown (30s / 60s)"],["","Overview"]],pending?.view??"lyrics");
 add(form,tb,ib,mb);const b=el("button","Create song","primary");b.type="submit";form.append(b);
 let busy=false;
 function lockFields(){title.disabled=idea.disabled=mode.disabled=true}
 if(pending){lockFields();notice("Retry to recover your song.")}
 form.addEventListener("submit",safe(async()=>{
  if(busy)return;busy=true;b.disabled=true;
  try{
   let draft=pendingCreation();
   if(!draft){
    const name=title.value.trim()||"Untitled song",chosen=mode.value;
    draft={request_id:randomHex16(),title:name,brief:idea.value.trim()||name,view:chosen,...(chosen==="breakdown"?{songMode:"instrumental"}:{})};
    // Persist the exact request before sending. If storage fails, nothing is sent.
    sessionStorage.setItem(CREATE_PENDING,JSON.stringify(draft));
   }
   lockFields();
   const {request_id,title:requestedTitle,brief,songMode}=draft;
   const createBody=songMode==="instrumental"?{request_id,title:requestedTitle,brief,mode:"instrumental"}:{request_id,title:requestedTitle,brief};
   const response=await request("/api/songs/create",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(createBody)});
   const result=await response.json();
   if(!validRun(result.run_id))throw Error("Song creation could not be confirmed.");
   if(pendingCreation()?.request_id===draft.request_id)sessionStorage.removeItem(CREATE_PENDING);
   if(epoch===viewEpoch&&location.hash==="#new"){
    const destTab=draft.view==="breakdown"?"style":draft.view;
    dirty=false;project=null;run=null;breakdownInfo=null;go("#song/"+result.run_id+(destTab?"/"+destTab:""))
   }
  }catch(err){if(epoch===viewEpoch)notice("Song creation could not be confirmed. Retry to recover the same song.",true)}
  finally{busy=false;b.disabled=false}
 }));
 p.append(form);$("page").append(p)
}
function markDirty(){dirty=true;const s=$("save-state");if(s){s.textContent="Unsaved changes";s.className="save-state unsaved"}}
function setField(k,v){project[k]=v;markDirty()}
let pendingSave=null;
function saveFields(target){return {title:target.title.trim()||"Untitled song",lyrics:target.lyrics,style:target.style,exclude:target.exclude,reference_notes:target.reference_notes,source_candidate_id:target.source_candidate_id||null,...(typeof target.arrangement_note==="string"?{arrangement_note:target.arrangement_note}:{})}}
async function save(){
 if(!run||!project||saving)return;
 saving=true;
 try{
  const target=project,id=run.run_id;
  if(!pendingSave||pendingSave.target!==target||pendingSave.payload.run_id!==id){
   pendingSave={target,payload:{run_id:id,request_id:Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join(""),expected_revision:target.revision,...saveFields(target)}};
  }
  const attempt=pendingSave;
  const response=await request("/api/songs/save",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(attempt.payload)});
  const r=await response.json();
  if(r.revision!==attempt.payload.expected_revision+1)throw Error("We could not complete that request. Please try again.");
  pendingSave=null;
  if(run?.run_id===id&&project===target){
   const current=saveFields(target),changed=Object.keys(current).some(k=>current[k]!==attempt.payload[k]);
   if(changed){project.revision=r.revision;project.updated_at=r.updated_at}else{project=r;dirty=false}
   const state=$("save-state");
   if(state){state.textContent=dirty?"Unsaved changes":"Saved";state.className="save-state "+(dirty?"unsaved":"saved")}
   if(run?.manifest?.mode==="instrumental"&&!dirty){loadBreakdownState(id).then(info=>{if(run?.run_id===id&&info){breakdownInfo=info;window.dispatchEvent(new CustomEvent("studio-breakdown-updated"))}}).catch(()=>{})}
   notice(dirty?"Saved. New edits still need saving.":"Song saved.");
  }
 }catch(err){if(err.httpStatus===400)pendingSave=null;throw err}finally{saving=false}
}
function tabIcon(key){return studioIcon(key==="versions"?"history":key)}
function projectTop(tab){const view=tab||"overview",h=pageHero(tab?pageNames[view]:project.title||"Untitled song",tab?project.title||"Untitled song":"Your song at a glance.",btn("Save song",save,"primary"),view);const l=el("div","","toolbar");const state=el("span",dirty?"Unsaved changes":project.updated_at?"Saved":"Ready to edit","save-state"+(dirty?" unsaved":" saved"));state.id="save-state";l.append(state);if(tab)l.append(link("← Overview","#song/"+run.run_id,"small"));else l.append(link("← My songs","#songs","small"));h.firstChild.append(l);const tabs=el("nav","","tabs");tabs.setAttribute("aria-label","Song sections");for(const [key,label] of [["","Overview"],["lyrics","Lyrics"],["style","Style"],["references","References"],["versions","History"]]){const a=link(label,"#song/"+run.run_id+(key?"/"+key:""),key===tab?"active":"");if(key===tab)a.setAttribute("aria-current","page");a.prepend(tabIcon(key||"overview"));tabs.append(a)}$("page").append(tabs)}
function previewCard(title,key,desc){const p=panel(title,desc);const text=project[key]||"";p.append(el("div",text||"Nothing here yet. Start when you're ready.","preview"));const a=el("div","","actions");add(a,link(text?"Edit "+title.toLowerCase():"Create "+title.toLowerCase(),"#song/"+run.run_id+"/"+key,"primary"));if(text)a.append(btn("Copy",()=>copy(key==="style"?SongArrangement.cleanStyle(text):text,title+" copied"),"quiet"));p.append(a);return p}
function overview(){const isInst=run?.manifest?.mode==="instrumental";const [b,i]=field("Project title",project.title,{max:200});i.addEventListener("input",()=>setField("title",i.value));$("page").append(b);const grid=el("div","","overview-grid");add(grid,previewCard("Lyrics","lyrics",isInst?"Bar-timed instrumental production cues.":"Words, structure and performance cues."),previewCard("Style","style","Sound, instruments, vocals and production."));$("page").append(grid);const p=panel("Make your track","Copy your lyrics and sound, or keep writing.");if(isInst&&breakdownInfo?.saved_package&&!dirty){const pkg=breakdownInfo.saved_package,box=el("div","","breakdown-card");const badges=el("div","","chip-row");add(badges,chip("Ready to paste into Suno",true),chip("Model: "+pkg.provider_options.model),chip("Target: "+pkg.provider_options.duration+"s"));add(box,badges,el("p","Text prompts only — Suno generates the audio. Open Suno Custom mode, choose your model, and paste each field below (keep Custom Lyrics open for the bracketed cues). Actual generated audio length in Suno can vary.","hint"));p.append(box)}else if(isInst&&breakdownInfo?.draft_status==="draft_edited"){const box=el("div","","breakdown-card");add(box,chip("Edited after approval"),el("p","Your manual edits are saved. Open Style to build and approve a fresh breakdown set for Suno.","hint"));p.append(box)}const bar=el("div","","actions");add(bar,btn("Copy song fields",()=>copy("Lyrics\n"+project.lyrics+"\n\nStyle\n"+SongArrangement.cleanStyle(project.style)+"\n\nExclude\n"+project.exclude,"Song fields copied"),"primary"),...(isInst?[link("Breakdown builder","#song/"+run.run_id+"/style","secondary")]:[]),btn("Continue with ChatGPT",()=>handoff("Review the song as a whole and suggest targeted improvements.")),link("Song history","#song/"+run.run_id+"/versions","quiet"));p.append(bar);const exports=el("div","","export-grid");for(const [key,label] of [["lyrics",isInst?"Production cues (Lyrics)":"Lyrics"],["style","Style"],["exclude","Exclude styles"]]){const item=el("div","","export-item");const value=project[key]||"";add(item,el("span",label,"kicker"),el("p",value?Array.from(value).length+" characters":"Not added yet"),btn("Copy "+label.toLowerCase(),()=>copy(key==="style"?SongArrangement.cleanStyle(value):value,label+" copied"),"small"));exports.append(item)}p.append(exports);const suno=link("Open Suno","https://suno.com/create","secondary");suno.target="_blank";suno.rel="noopener noreferrer";p.append(suno);$("page").append(el("div","","section-title"),p);if(run.manifest.brief){const details=el("details","","song-notes");add(details,el("summary","Song notes"),el("div",run.manifest.brief,"result-text"));$("page").append(details)}}
async function handoff(goal,selection=""){if(dirty)await save();if(dirty)throw Error("Save your edits before continuing.");const text="Open Triple7 Song Studio and use resume_song for this project: "+run.run_id+". Read the saved working_copy (revision "+project.revision+"), its reference_notes, and existing candidates. "+goal+(selection?"\nSelected text: "+selection:"")+"\nUse returned background_methods internally. Record the applicable stages, refresh the plan to retrieve current methods, then submit and review the song. In the cross-field review, anchor an actual lyric or Style quote with Knowledge <retrieved ID>: rationale, or Knowledge override: reason. Never show me research choices. Preserve my intent and propose a distinct revision. Keep the existing working copy unless I explicitly ask to apply a change. If a new save tool is available, use expected_revision and preserve untouched fields. Do not start an unrelated song.";await copy(text,"ChatGPT instructions copied. Paste them into your Song Studio conversation.");const body=$("modal-body");body.replaceChildren(el("h2","Continue in ChatGPT"),el("p","Your project has been saved. Paste the copied instruction into a conversation with the Song Studio plugin. Find saved edits in History."),link("Open ChatGPT","https://chatgpt.com/","primary"));body.lastChild.target="_blank";body.lastChild.rel="noopener noreferrer";$("modal").showModal()}
function insertAt(input,s){const a=input.selectionStart,b=input.selectionEnd;input.setRangeText(s,a,b,"end");input.dispatchEvent(new Event("input"));input.focus()}
function collaboration(type,input){
 const p=panel("Creative assistant","Work on a saved passage using your song's context and musical references.");
 const [gb,goal]=field("What would you like to change?","",{rows:3,max:1000,placeholder:type==="lyrics"?"Keep the cadence; make this more direct.":"Tighten the rhythm and instrument relationships."});
 const result=el("div","","stack");let epoch=0;
 const action=btn("Request AI suggestion",async()=>{
  const id=run.run_id,field=type,initial=input.value;
  const a=field==="style"?0:input.selectionStart,b=field==="style"?initial.length:input.selectionEnd;
  const selected=initial.slice(a,b);
  if(field==="lyrics"&&!selected.trim())throw Error("Select the lyric passage you want to revise.");
  if(!goal.value.trim())throw Error("Describe your intended change.");
  if(!confirm("Send this selected song context and relevant musical methods to NVIDIA for one AI suggestion?"))return;
  if(saving)throw Error("A save is already running. Try again after it finishes.");
  if(dirty)await save();
  if(!input.isConnected||run?.run_id!==id||input.value!==initial||dirty||project[field]!==initial)throw Error("Song changed. Select the passage again.");
  const revision=project.revision,n=++epoch;
  const start=Array.from(initial.slice(0,a)).length,end=Array.from(initial.slice(0,b)).length;
  result.replaceChildren(el("p","Developing a suggestion…"));action.disabled=true;
  try{
   const data=await call("suggest_song_edit",{run_id:id,expected_revision:revision,field,start,end,selected,goal:goal.value.trim(),confirmation:"Request one NVIDIA suggestion"});
   if(n!==epoch||!input.isConnected||run?.run_id!==id||project.revision!==revision||input.value!==initial)return;
   result.replaceChildren();
   if(data.status!=="suggested"){result.append(el("p",data.message||"No suggestion returned."));return}
   if(data.run_id!==id||data.expected_revision!==revision||data.field!==field||data.start!==start||data.end!==end||data.selected!==selected||typeof data.replacement!=="string")throw Error("Suggestion no longer matches this passage.");
   const replacement=data.replacement;
   add(result,el("h3","Suggested edit"),el("div",replacement,"result-text"),el("p",data.rationale,"hint"),el("p","Review this draft before saving. It is not an approved song package.","hint"),btn("Apply suggestion",async()=>{
    const valid=()=>n===epoch&&input.isConnected&&run?.run_id===id&&project.revision===revision&&input.value===initial&&!dirty&&!saving&&(field==="style"||(input.selectionStart===a&&input.selectionEnd===b));
    if(!valid())throw Error("Your draft or selection changed. Request a fresh suggestion.");
    const checked=await call("check_song_edit_context",{run_id:id,expected_revision:revision,field,start,end,selected,draft_sha256:data.draft_sha256,methods_sha256:data.methods_sha256});
    if(checked.status!=="current"||!valid())throw Error("Your draft or research changed. Request a fresh suggestion.");
    input.setRangeText(replacement,a,b,"end");input.dispatchEvent(new Event("input"));input.focus();notice("Suggestion applied. Save to keep it.");
   },"primary"))
  }catch(e){if(n===epoch)result.replaceChildren(el("p","Suggestion unavailable. Your draft is unchanged."));throw e}finally{action.disabled=false}
 },"primary");
 input.addEventListener("input",()=>{epoch++;result.replaceChildren()});
 add(p,gb,action,result,el("hr","","line"),btn("Continue in ChatGPT",()=>handoff(goal.value.trim()||"Help me refine my song.",input.value.substring(input.selectionStart,input.selectionEnd)),"secondary"),link("Explore song references","#song/"+run.run_id+"/references","secondary"));
 if(project.reference_notes)add(p,el("h3","Reference notes"),el("div",project.reference_notes,"result-text"));
 return p
}
function lyricWorkbench(input){
 const p=panel("Line craft","Check the line at your cursor for pronunciation and rhyme options.");
 const result=el("div","","stack");let epoch=0;
 function currentLine(){const value=input.value,pos=input.selectionStart,endPos=input.selectionEnd,start=pos===0?0:value.lastIndexOf("\n",pos-1)+1;let end=value.indexOf("\n",pos);if(end<0)end=value.length;if(endPos>end)throw Error("Select within one line.");return {value,start,end,line:value.slice(start,end)}}
 const invalidate=()=>{epoch++;result.replaceChildren(el("p","Check a line to see its latest suggestions.","hint"))};
 input.addEventListener("input",invalidate);invalidate();
 const check=btn("Check current line",async()=>{const selected=currentLine(),owner=run.run_id,revision=project.revision,requestEpoch=++epoch;if(!selected.line.replace(/\[[^\]]*\]/g,"").trim())throw Error("Choose a lyric line, not a section tag.");result.replaceChildren(el("p","Checking pronunciation…"));try{
 const response=await request("/api/lyric-analysis",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({line:selected.line})});const data=await response.json();
 if(requestEpoch!==epoch||!input.isConnected||run?.run_id!==owner||input.value!==selected.value||project.revision!==revision)return;
 result.replaceChildren();const n=data.known_syllables_min===data.known_syllables_max?String(data.known_syllables_min):data.known_syllables_min+"–"+data.known_syllables_max;
 add(result,el("p",selected.line,"result-text"),el("h3",data.complete?n+" syllables (dictionary)":n+" known syllables + unknown words"),el("p",data.unknown.length?"Unknown pronunciation: "+data.unknown.join(", "):"English pronunciation; singing and accents can differ.","hint"));
 const counts=el("div","","toolbar");for(const word of data.words)counts.append(el("span",word.word+" · "+(word.counts.join("/")||"?"),"chip"));result.append(counts);
 if(data.rhymes.length){result.append(el("h3","Rhymes for "+data.end_word));const options=el("div","","toolbar");
 const span=data.end_span_utf16;const last=Array.isArray(span)&&span.length===2&&span.every(Number.isInteger)&&span[0]>=0&&span[1]<=selected.line.length&&span[1]>span[0]?{index:span[0],0:selected.line.slice(span[0],span[1])}:null;
 if(last&&last[0]===data.end_word)for(const rhyme of data.rhymes){options.append(btn(rhyme.word+" · "+rhyme.counts.join("/"),()=>{if(!input.isConnected||run?.run_id!==owner||project.revision!==revision||input.value!==selected.value)throw Error("The draft changed. Check this line again.");const start=selected.start+last.index,end=start+last[0].length;let word=rhyme.word;if(/^[A-Z]/.test(last[0]))word=word[0].toUpperCase()+word.slice(1);input.setRangeText(word,start,end,"end");input.dispatchEvent(new Event("input"));input.focus();notice("Rhyme applied to the line. Save to keep it.");},"small"))}
 result.append(options);result.append(el("p","Choose only a word that preserves your meaning.","hint"))}else result.append(el("p","No dictionary rhymes found for this ending.","hint"))
 }catch(e){if(requestEpoch===epoch)result.replaceChildren(el("p","Unable to check this line. Your lyrics are unchanged."));throw e}},"primary");
 add(p,check,result);return p
}
function lyrics(){const layout=el("div","","split"),p=panel("Write your lyrics","Start a verse, shape a hook, or refine a line.");const [b,input]=field("Your lyrics",project.lyrics,{rows:18,max:50000,cls:"editor",placeholder:"Start with a line, a verse, or a chorus…"});const bar=el("div","","toolbar");for(const s of ["Verse","Chorus","Bridge","Breakdown","Outro"])bar.append(btn("+ "+s,()=>insertAt(input,"\n["+s+"]\n"),"small"));bar.append(btn("+ Vocal cue",()=>insertAt(input,"\n[Vocal: ]\n[Vocal Delivery: ]\n"),"small"));p.append(bar,b);const stat=el("p","","editor-stats"),outline=el("div","","section-outline");outline.setAttribute("aria-label","Song sections");function update(){const lines=input.value.split("\n"),words=lines.map(x=>x.replace(/\[[^\]]*\]/g,"").trim()).filter(Boolean);const sections=[];let at=0;for(const line of lines){const m=/^\s*\[((?:intro|verse|pre-chorus|chorus|hook|bridge|breakdown|interlude|solo|outro)\b[^\]]*)\]/i.exec(line);if(m)sections.push([m[1],at,line.length]);at+=line.length+1}stat.textContent=words.join(" ").split(/\s+/).filter(Boolean).length+" words · "+words.length+" lyric lines · "+sections.length+" sections";outline.replaceChildren();for(const [label,start,length] of sections)outline.append(btn(label,()=>{input.focus();input.setSelectionRange(start,start+length)},"small"));outline.hidden=!sections.length}input.addEventListener("input",()=>{setField("lyrics",input.value);update()});update();p.insertBefore(outline,b);p.insertBefore(stat,b);add(p,btn("Copy lyrics",()=>copy(input.value,"Lyrics copied"),"quiet"));const side=el("div","","stack");add(side,lyricWorkbench(input),collaboration("lyrics",input));add(layout,p,side);$("page").append(layout)}
function arrangementPlanner(input){
 const A=SongArrangement,p=panel("Arrangement & duration","Plan section lengths before generating. This estimates musical duration, not Suno's actual output.");
 const tags=A.sections(project.lyrics);let old=null;try{old=project.arrangement_note?A.parseNote(project.arrangement_note):A.saved(input.value)}catch(e){p.append(el("p",e.message,"hint"))}
 const tempos=[...input.value.matchAll(/\b(\d+)\s*BPM\b/gi)].map(m=>Number(m[1]));
 const initial=old||{bpm:tempos.length?tempos[0]:120,meter:"4/4",target:150,source:tags.length?"lyrics":"manual",rows:tags.length?A.rowsFor(tags):[{label:"Song",bars:16}]};
 let rows=initial.rows.map(r=>({...r})),source=initial.source;
 const [bb,bpm]=field("Tempo (BPM)",String(initial.bpm),{type:"number"}),[mb,meter]=selectField("Time signature",Object.keys(A.METERS).map(v=>[v,v]),initial.meter),[tb,target]=field("Target seconds",String(initial.target),{type:"number"});
 const host=el("div","","stack"),status=el("p","","result-text"),warning=el("p","","hint");
 const plan=()=>({bpm:bpm.value,meter:meter.value,target:target.value,rows,source});
 const apply=btn("Keep arrangement",()=>{try{const next=A.keep(input.value,plan(),project.lyrics);input.value=next.style;setField("arrangement_note",next.arrangement_note);input.dispatchEvent(new Event("input"));notice("Arrangement updated. Save your song to keep it.");refresh()}catch(e){notice(e.message)}});
 const cues=btn("Copy section cues",()=>{const p=A.calculate(plan());if(A.stale(project.lyrics,p))throw Error("Sync lyric sections before copying.");return copy(A.sectionCues(p),"Section cues copied. Add them to your lyrics where needed.")});
 const plus=btn("Add section",()=>{if(rows.length>=40)return notice("Maximum 40 sections.");rows.push({label:"Section",bars:8});renderRows()});
 function refresh(){try{const r=A.calculate(plan()),stale=A.stale(project.lyrics,r);status.textContent="Planned duration "+A.timeLabel(r.seconds)+" · "+r.bars+" bars";warning.textContent=(stale?"Lyric sections changed. Sync before applying. ":r.overrunBars?"Over target by "+r.overrunBars+" bars. ":"Within target. ")+(r.meter.endsWith("/8")?"BPM counts dotted-quarter pulses. ":"")+"Actual generation length may differ.";apply.disabled=stale}catch(e){status.textContent="";warning.textContent=e.message;apply.disabled=true}}
 function renderRows(){host.replaceChildren();rows.forEach((r,i)=>{const line=el("div","","arrangement-row");const [lb,n]=field("Section "+(i+1),r.label,{max:32});n.readOnly=source==="lyrics";n.addEventListener("input",()=>{r.label=n.value;refresh()});const [vb,v]=field("Bars",String(r.bars),{type:"number"});v.min="1";v.max="128";v.addEventListener("input",()=>{r.bars=v.value;refresh()});add(line,lb,vb);if(source==="manual")line.append(btn("Remove",()=>{rows.splice(i,1);renderRows()}));host.append(line)});plus.hidden=source==="lyrics";refresh()}
 const sync=btn("Sync lyric sections",()=>{const labels=A.sections(project.lyrics);if(labels.length){rows=A.rowsFor(labels,rows);source="lyrics"}else{source="manual";if(!rows.length)rows=[{label:"Song",bars:16}]}renderRows();notice(labels.length?"Section plan synchronized.":"No lyric tags; manual planning enabled.")});
 for(const f of [bpm,meter,target])f.addEventListener("input",refresh);
 add(p,bb,mb,tb,sync,host,plus,status,warning,apply,cues);renderRows();return p
}
async function loadBreakdownState(id){
 const r=await request("/api/songs/breakdown?run_id="+encodeURIComponent(id));
 return r.json()
}
function checkOption(text){
 const row=el("label","","check-row"),box=el("input");box.type="checkbox";
 add(row,box,el("span",text));return [row,box]
}
function renderBreakdownFields(parent,fields){
 for(const [label,key,copyLabel] of [["Production cues (paste into Lyrics)","lyrics","Copy production cues"],["Style","style","Copy style"],["Exclude","exclude","Copy exclusions"]]){
  const wrap=el("div","","breakdown-field"),preview=el("textarea");
  preview.readOnly=true;preview.rows=key==="lyrics"?6:3;preview.value=fields[key]||"";preview.setAttribute("aria-label",label);
  add(wrap,el("h3",label),preview,btn(copyLabel,()=>copy(fields[key]||"",label+" copied"),"small"));
  parent.append(wrap)
 }
}
function breakdownBuilder(styleInput,excludeInput,refreshPlanner){
 const isInstrumental=run?.manifest?.mode==="instrumental";
 const p=panel("Metal breakdown builder","Plan a 30- or 60-second heavy instrumental breakdown, check the bar plan, and get prompts ready to paste into Suno.");
 const seed=breakdownInfo?.active_take||breakdownInfo?.saved_package;
 const [db,duration]=selectField("Clip length",[["30","30 seconds"],["60","60 seconds"]],String(seed?.duration||30));
 const [gb,profile]=selectField("Breakdown sound",[["deathcore","Deathcore"],["beatdown","Beatdown hardcore"],["djent","Djent"],["thrash","Thrash metal"]],seed?.profile||"deathcore");
 const [tb,tempo]=selectField("Tempo (BPM)",["120","144","160","192"].map(v=>[v,v]),String(seed?.bpm||160));
 const [mb,model]=selectField("Suno model",[["v6.1","Suno v6.1"],["v6.1-wild","Suno v6.1 Wild"],["v6","Suno v6"],["v6-wild","Suno v6 Wild"]],seed?.model||"v6.1");
 const output=el("div","","stack"),epoch=viewEpoch;
 let requestSeq=0;

 if(!isInstrumental){
  const hasDraft=()=>dirty||["lyrics","style","exclude","arrangement_note"].some(k=>String(project?.[k]||"").trim());
  const guard=el("div","","breakdown-card");
  add(guard,el("p",hasDraft()?"This song already has lyrics or sound notes. Copy individual fields below, or start a separate breakdown song so your current draft stays untouched.":"This song is set up for lyrics. Start a separate breakdown song to review, approve, and save an instrumental breakdown, or preview prompts below.","hint"),btn("Start separate breakdown song",startSeparateBreakdownSong,"primary"));
  const previewBtn=btn("Preview prompts",async()=>{
   const id=++requestSeq,target=project;
   output.replaceChildren(el("p","Building preview…"));
   let result;
   try{result=await call("build_instrumental_breakdown",{duration:Number(duration.value),profile:profile.value,bpm:Number(tempo.value)})}
   catch(e){if(epoch===viewEpoch&&id===requestSeq)output.replaceChildren(el("p","Could not build the breakdown preview. Try again."));throw e}
   if(epoch!==viewEpoch||id!==requestSeq||project!==target)return;
   const pkg=result.package,plan=SongArrangement.parseNote(pkg.arrangement_note);
   if(plan.target!==Number(duration.value)||plan.bpm!==Number(tempo.value)||Math.abs(plan.seconds-plan.target)>1e-6||SongArrangement.stale(pkg.lyrics,plan))throw Error("The breakdown plan could not be confirmed.");
   const card=el("div","","breakdown-card"),bars=el("div","","breakdown-bars");
   add(card,el("p",plan.target+" seconds planned · "+plan.bars+" bars · 4/4 at "+plan.bpm+" BPM","result-text"));
   for(const r of result.rows){const row=el("div","","breakdown-bar");add(row,el("strong",r.label),el("span",r.bars+" bars"));bars.append(row)}
   card.append(bars);renderBreakdownFields(card,pkg);
   card.append(el("p","Text prompts only — Suno generates the audio. Your current song draft remains unchanged.","hint"));
   output.replaceChildren(card)
  },"secondary");
  for(const f of [duration,profile,tempo])f.addEventListener("change",()=>{requestSeq++;output.replaceChildren()});
  add(p,guard,db,gb,tb,previewBtn,output);return p
 }

 async function syncRunAndState(nextState){
  const id=run.run_id;
  const freshRun=await call("resume_song",{run_id:id});
  if(epoch!==viewEpoch||run?.run_id!==id)return;
  run=freshRun;
  breakdownInfo=nextState||await loadBreakdownState(id);
  renderManagedState()
 }

 function renderManagedState(){
  output.replaceChildren();
  const state=breakdownInfo;
  if(!state)return;
  if(!state.methods_current){
   const box=el("div","","breakdown-card");
   add(box,chip("Update available"),el("h3","Updated breakdown methods available"),el("p","Update this song to build new breakdown versions while keeping every earlier version in History.","hint"),btn("Update song methods",async()=>{
    if(dirty)throw Error("Save your current edits before updating song methods.");
    const next=await (await request("/api/songs/breakdown",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"refresh",run_id:run.run_id,expected_knowledge_sha256:state.knowledge_sha256})})).json();
    await syncRunAndState(next);notice("Song methods updated. Earlier versions remain in History.")
   },"secondary"));
   output.append(box)
  }
  if(dirty&&state.saved_package){
   const box=el("div","","breakdown-card");
   add(box,chip("Unsaved edits"),el("p","You edited this song after approving the breakdown. Save your song to keep a manual draft, or build and approve a fresh breakdown for verified Suno prompts.","hint"));
   output.append(box)
  }else if(state.draft_status==="draft_edited"){
   const box=el("div","","breakdown-card");
   add(box,chip("Edited after approval"),el("p","Your manual edits are saved in this song, and your earlier approved breakdown stays in History. Build and approve a new breakdown above whenever you want a fresh verified Suno set.","hint"));
   output.append(box)
  }

  const take=state.active_take;
  if(!take){
   output.append(el("p","Choose a length, breakdown sound, tempo, and Suno model above, then build your bar plan and prompts.","hint"));
   return
  }

  const card=el("div","","breakdown-card"),badges=el("div","","chip-row");
  const stageLabels={needs_review:["Step 1 · Review",false],ready_to_approve:["Step 2 · Approve",false],approved_unsaved:["Step 3 · Save to song",false],suno_ready:["Ready to paste into Suno",true],needs_new_take:["Set aside",false],stale:["Out of date",false],draft_edited:["Edited after approval",false],invalid:["Check failed",false]};
  const [badgeText,badgeDone]=stageLabels[take.stage]||["Draft",false];
  badges.append(chip(badgeText,badgeDone),chip("Version "+take.take_number));
  add(card,badges,el("p",take.planned_seconds+" seconds planned · "+take.bars+" bars · "+take.meter+" at "+take.bpm+" BPM · Suno "+take.model,"result-text"));

  const bars=el("div","","breakdown-bars");
  for(const r of take.rows){const row=el("div","","breakdown-bar");add(row,el("strong",r.label),el("span",r.bars+" bars"));bars.append(row)}
  card.append(bars);

  const checks=el("div","","chip-row");
  for(const [ok,label] of [[take.checks.whole_bar_timing,"Whole-bar 4/4 grid"],[take.checks.immediate_impact,"Immediate opening hit"],[take.checks.instrumental_cues_only,"Instrumental cues only"],[take.checks.hard_ending,"Hard ending"]]){
   if(ok)checks.append(chip(label,true))
  }
  card.append(checks);

  if(take.stage==="needs_review"){
   add(card,el("h3","Review bar plan & prompts"),el("p","Check the bar counts, cues, style, and exclusions below before approving.","hint"));
   renderBreakdownFields(card,take.fields);
   const actions=el("div","","actions");
   add(actions,btn("Looks good",async()=>{
    if(dirty)throw Error("Save your unsaved song edits first.");
    const next=await (await request("/api/songs/breakdown",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"review",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,decision:"keep"})})).json();
    await syncRunAndState(next);notice("Breakdown checked. Approve it for Suno when ready.")
   },"primary"),btn("Try another",async()=>{
    const next=await (await request("/api/songs/breakdown",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"review",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,decision:"revise"})})).json();
    await syncRunAndState(next);notice("Set aside in History. Adjust your settings and build another.")
   },"secondary"));
   card.append(actions)
  }else if(take.stage==="ready_to_approve"){
   add(card,el("h3","Approve for Suno"));
   renderBreakdownFields(card,take.fields);
   const [checkRow,approveBox]=checkOption("Bar plan, cues, style, and exclusions look right.");
   const approveBtn=btn("Approve for Suno",async()=>{
    if(!approveBox.checked)throw Error("Check the confirmation box before approving.");
    if(dirty)throw Error("Save your unsaved song edits first.");
    const next=await (await request("/api/songs/breakdown",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"approve",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,approved:true})})).json();
    await syncRunAndState(next);notice("Approved. Save it to your song to get your final Suno fields.")
   },"primary");
   approveBtn.disabled=true;
   approveBox.addEventListener("change",()=>{approveBtn.disabled=!approveBox.checked});
   add(card,checkRow,approveBtn)
  }else if(take.stage==="approved_unsaved"){
   add(card,el("h3","Save & get Suno prompts"));
   renderBreakdownFields(card,take.fields);
   let replaceBox=null;
   if(state.has_existing_draft){
    const [replaceRow,box]=checkOption("Replace current song draft with this breakdown (your earlier version stays in History).");
    replaceBox=box;card.append(replaceRow)
   }
   const saveHandoffBtn=btn("Save & get Suno prompts",async()=>{
    if(dirty)throw Error("Save your current unsaved edits first so they stay in History.");
    if(state.has_existing_draft&&!replaceBox?.checked)throw Error("Confirm replacing your current draft first so earlier work is never overwritten by surprise.");
    const r=await (await request("/api/songs/breakdown",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"handoff",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,request_id:randomHex16(),expected_revision:project.revision,replace_existing:Boolean(replaceBox?.checked)})})).json();
    project=r.working_copy;dirty=false;pendingSave=null;
    styleInput.value=project.style;excludeInput.value=project.exclude;
    const st=$("save-state");if(st){st.textContent="Saved";st.className="save-state saved"}
    const stat=styleInput.parentElement?.nextElementSibling;if(stat&&stat.classList.contains("editor-stats"))stat.textContent=Array.from(styleInput.value).length+" / 1000 characters";
    refreshPlanner();
    await syncRunAndState(r.state);
    notice("Breakdown saved. Your prompts are ready to paste into Suno.")
   },"primary");
   card.append(saveHandoffBtn)
  }else if(take.stage==="suno_ready"&&!dirty){
   add(card,el("h3","Ready to paste into Suno"));
   const opts=take.provider_options||{model:take.model,duration:take.planned_seconds};
   const settings=el("div","","chip-row");
   add(settings,chip("Suno Custom mode"),chip("Model: "+opts.model),chip("Target: "+opts.duration+"s"));
   add(card,settings,el("p","Text prompts only — Suno generates the audio. Open Suno Custom mode, choose your model, and paste each field below (keep Custom Lyrics open for the bracketed cues). Actual generated audio length in Suno can vary.","hint"));
   const topActions=el("div","","actions"),suno=link("Open Suno","https://suno.com/create","secondary");
   suno.target="_blank";suno.rel="noopener noreferrer";
   add(topActions,btn("Copy all Suno fields",()=>copy("Lyrics\n"+take.fields.lyrics+"\n\nStyle\n"+take.fields.style+"\n\nExclude\n"+take.fields.exclude,"All Suno fields copied"),"primary"),suno);
   card.append(topActions);
   renderBreakdownFields(card,take.fields)
  }else if(take.stage==="needs_new_take"){
   add(card,el("p","Set aside in History. Adjust length, sound, tempo, or model above and build a new breakdown.","hint"))
  }else if(take.stage==="stale"||take.stage==="draft_edited"){
   add(card,el("p","This breakdown was created before your latest song changes and stays in History. Build a fresh bar plan & prompts above to approve a new set for Suno.","hint"));
   renderBreakdownFields(card,take.fields)
  }
  output.append(card);

  if(state.saved_package&&state.saved_package.candidate_id!==take.candidate_id&&!dirty){
   const kept=el("div","","breakdown-card");
   add(kept,chip("Saved in song",true),el("p","Your song still keeps its approved "+state.saved_package.planned_seconds+"-second breakdown until you approve and save a new one.","hint"));
   output.append(kept)
  }
 }

 const build=btn("Build bar plan & prompts",async()=>{
  if(dirty)throw Error("Save your current edits first so they stay in History before building a new breakdown.");
  const id=++requestSeq;
  const next=await (await request("/api/songs/breakdown",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"take",run_id:run.run_id,title:project.title.trim()||"Untitled breakdown",duration:Number(duration.value),profile:profile.value,bpm:Number(tempo.value),model:model.value,expected_revision:project.revision})})).json();
  if(epoch!==viewEpoch||id!==requestSeq)return;
  await syncRunAndState(next);
  notice("Bar plan and prompts built. Review them below.")
 },"primary");

 for(const inputEl of [styleInput,excludeInput])inputEl.addEventListener("input",()=>renderManagedState());
 window.addEventListener("studio-breakdown-updated",()=>{if(epoch===viewEpoch&&output.isConnected)renderManagedState()});
 add(p,db,gb,tb,mb,build,output);
 renderManagedState();
 return p
}
function style(){
 const layout=el("div","","split"),p=panel("Shape your sound","Genre, rhythm, instruments, vocals and production.");
 const [b,input]=field("Style",project.style,{rows:10,cls:"style-editor",max:1000,placeholder:"Genre, pulse, instruments, vocal character, dynamics and production…"});
 const stat=el("p","","editor-stats");function update(){stat.textContent=Array.from(input.value).length+" / 1000 characters"}input.addEventListener("input",()=>{setField("style",input.value);update()});update();
 const [eb,exclude]=field("Exclude (optional)",project.exclude,{rows:3,max:2000,placeholder:"Sounds or traits you don't want"});exclude.addEventListener("input",()=>setField("exclude",exclude.value));
 add(p,b,stat,eb,el("hr","","line"),el("h3","Sound builder"),el("p","Optional: add specific musical details without replacing your existing style."));
 const controls=el("div","","sound-builder"),fields=[];
 for(const [label,placeholder,format] of [["Genre","Progressive metal",v=>v],["Tempo (BPM)","120",v=>v+" BPM"],["Key / mode","D minor",v=>"key: "+v],["Rhythm","Half-time, syncopated",v=>"rhythm: "+v],["Instruments","Baritone guitar, deep bass",v=>"instruments: "+v],["Vocals","Breathy, restrained verses",v=>"vocals: "+v],["Mood / dynamics","Tense, explosive chorus",v=>"dynamics: "+v],["Production","Dry vocal, wide guitars",v=>"production: "+v]]){
  const [box,f]=field(label,"",{placeholder,max:120});fields.push({label,f,format});controls.append(box)
 }
 const tempo=fields[1].f;tempo.inputMode="numeric";
 add(p,controls,btn("Add sound details",()=>{const parts=[];for(const {label,f,format} of fields){const v=f.value.trim();if(!v)continue;if(label==="Tempo (BPM)"){if(!/^\d+$/.test(v)||Number(v)<20||Number(v)>400)throw Error("Enter a tempo between 20 and 400 BPM.");const existing=[...input.value.matchAll(/\b(\d+)\s*BPM\b/gi)].map(m=>Number(m[1]));if(existing.some(n=>n!==Number(v)))throw Error("Your style already specifies a different tempo. Edit the existing tempo first.");if(existing.length)continue}parts.push(format(v))}if(!parts.length)throw Error("Enter at least one sound detail.");const next=input.value.trimEnd()+(input.value.trim()?"; ":"")+parts.join("; ");if(next.length>1000)throw Error("These details exceed the style limit. Shorten the style or the new details.");input.value=next;input.dispatchEvent(new Event("input"));for(const {f} of fields)f.value="";notice("Sound details added. Save to keep them.")},"secondary"),el("hr","","line"),btn("Copy style",()=>copy(SongArrangement.cleanStyle(input.value),"Style copied"),"quiet"),btn("Copy excludes",()=>copy(exclude.value,"Exclude copied"),"quiet"));
 const side=el("div","","stack");let arrangement=arrangementPlanner(input);const refreshPlanner=()=>{const next=arrangementPlanner(input);arrangement.replaceWith(next);arrangement=next};add(side,breakdownBuilder(input,exclude,refreshPlanner),arrangement,collaboration("style",input));add(layout,p,side);$("page").append(layout)
}
function normalizeQuery(q){return q.normalize("NFKC").trim().replace(/^(?:i want (?:a song )?(?:like|by)|(?:something|a song|music) like|the band|the artist|songs by)\s+/i,"").replace(/[“”‘’]/g,"").replace(/\s+/g," ").trim()}
function similarSpellings(q){const n=normalizeQuery(q),low=n.toLowerCase();const phon=low.replace(/g(?=[eiy])/g,"j").replace(/e(?=n)/g,"i").replace(/i(?=r)/g,"e");const variants=[n,phon,phon.replace(/([rln])a\b/g,"$1"),low.replace(/\s+/g,""),low.replace(/[^\p{L}\p{N}\s]/gu,"")];return [...new Set(variants.map(x=>x.trim()).filter(Boolean))].slice(0,5)}
function referenceError(r){return {not_configured:"This provider is not connected.",cooldown:"Please try again in a moment.",provider_busy:"The reference service is busy. Try again later.",provider_error:"The reference service returned an error.",provider_unavailable:"The reference service is unavailable.",invalid_response:"The service returned an unexpected result."}[r.status]||"No results available."}
function references(){const layout=el("div","","split"),p=panel("Find inspiration","Search for a song, artist or band.");const [qb,q]=field("Search songs or artists","",{placeholder:"Type or dictate an artist or track name",max:180}),[pb,provider]=selectField("Search source",[["both","Both reference services"],["lrclib","Lyrics & timing (LRCLIB)"],["genius","Song discovery (Genius)"]],"both");const form=el("form");add(form,qb,pb);const submit=el("button","Search","primary");submit.type="submit";form.append(submit);const result=el("div","","stack"),alternatives=el("div","","toolbar");p.append(form,alternatives,el("hr","","line"),result);
 const notesPanel=panel("Inspiration notes","Save ideas about phrasing, structure, sound and emotion.");const [nb,notes]=field("What should influence your song?",project.reference_notes,{rows:12,max:16000,placeholder:"Describe the qualities you want to bring into your own work."});notes.addEventListener("input",()=>setField("reference_notes",notes.value));add(notesPanel,nb,btn("Save reference notes",save,"primary"),btn("Discuss these references with ChatGPT",()=>handoff("Study the saved reference notes and use them to inform original songwriting, including specific lyrical and musical decisions.")));
 function appendNote(t){notes.value=(notes.value?notes.value+"\n\n":"")+t;if(notes.value.length>16000){notes.value=project.reference_notes;throw Error("Reference notes are full. Shorten them before adding more.")}setField("reference_notes",notes.value);notice("Reference added to your notes. Save the song to keep it.")}
 let searchEpoch=0;
 async function find(value){const query=normalizeQuery(value);if(!query)throw Error("Enter an artist or song name.");const epoch=++searchEpoch;result.replaceChildren(el("p","Searching reference services…"));alternatives.replaceChildren();q.value=query;const variants=similarSpellings(query).filter(v=>v.toLowerCase()!==query.toLowerCase());if(variants.length){alternatives.append(el("span","Try a similar spelling:","hint"));for(const v of variants)alternatives.append(btn(v,()=>find(v),"small"))}submit.disabled=true;try{const sources=provider.value==="both"?["genius","lrclib"]:[provider.value], responses=[];for(const source of sources){try{responses.push([source,await call("search_lyric_references",{query,provider:source,limit:8})])}catch{responses.push([source,{status:"provider_unavailable"}])}}if(epoch!==searchEpoch)return;result.replaceChildren();let count=0;for(const [source,data] of responses){result.append(el("h3",source==="genius"?"Genius · song matches":"LRCLIB · lyric matches"));if(data.status!=="ok"){result.append(el("p",referenceError(data)));continue}if(!data.results?.length){result.append(el("p","No matches from this source."));continue}for(const row of data.results){count++;const title=row.trackName||row.title||"Unknown song",artist=row.artistName||row.artist||"Unknown artist";const box=el("article","","reference-result");add(box,el("h3",title),el("p",artist+(row.albumName?" · "+row.albumName:"")+(row.duration?" · "+Math.floor(row.duration/60)+":"+String(Math.round(row.duration)%60).padStart(2,"0"):"")));const bar=el("div","","actions");bar.append(btn("Add reference",()=>appendNote(artist+" — "+title+" ("+source+" ID "+row.id+")"),"small"));if(source==="lrclib"&&Number.isInteger(row.id))bar.append(btn("Study lyric structure",async()=>{const a=await call("analyze_lrclib_reference",{record_id:row.id,expected_artist:artist,expected_title:title});if(a.status!=="ok")throw Error(referenceError(a));const f=a.features,summary=el("div","","metrics");for(const [label,v] of [["Lines",f.lyric_line_count],["Words per line",f.mean_words_per_line],["Repeated lines",f.repeated_line_share==null?"—":Math.round(f.repeated_line_share*100)+"%"],["Typical onset gap",f.median_line_onset_gap_seconds==null?"—":f.median_line_onset_gap_seconds+"s"]]){const m=el("div","","metric");add(m,el("strong",String(v??"—")),el("span",label));summary.append(m)}const detail=el("div","","stack");add(detail,summary,el("p","Explore line length, repetition and lyric timing."),btn("Add analysis to song",()=>appendNote(artist+" — "+title+" (LRCLIB "+row.id+"). "+f.lyric_line_count+" lines; mean "+f.mean_words_per_line+" words/line; repeated-line share "+f.repeated_line_share+"; median onset gap "+f.median_line_onset_gap_seconds+" seconds. Explore the use of line length, repetition and breathing space; adapt to our own story and intended performance."),"small"));box.append(detail)},"small"));if(source==="genius"&&typeof row.url==="string"&&/^https:\/\/genius\.com\//.test(row.url)){const a=link("Open song page",row.url,"small");a.target="_blank";a.rel="noopener noreferrer";bar.append(a)}box.append(bar);result.append(box)}}if(!count)result.append(el("p","Try a shorter name, one of the spelling variants above, or include a song title. "))}finally{if(epoch===searchEpoch)submit.disabled=false}}
 form.addEventListener("submit",safe(()=>find(q.value)));add(layout,p,notesPanel);$("page").append(layout)}
function historyRows(){
 const visibility=new Map(),rows=[],saved=run.events.filter(e=>e.kind==="working_copy_saved"),candidateEvents=new Map(run.events.filter(e=>e.kind==="candidate_checked").map(e=>[e.data.candidate_id,e]));
 for(const e of run.events.filter(e=>e.kind==="history_visibility"))for(const id of e.data.entry_ids)visibility.set(id,e.data.archived);
 const fields=["title","lyrics","style","exclude","reference_notes","arrangement_note"];
 for(let i=0;i<saved.length;i++){const e=saved[i],d=e.data,prior=saved[i-1]?.data;
  rows.push({id:"saved:"+d.revision,type:"Saved version",label:"Version "+d.revision,at:e.at,data:d,fields:prior?fields.filter(k=>(d[k]||"")!==(prior[k]||"")):fields.filter(k=>d[k]),current:d.revision===project.revision,archived:visibility.get("saved:"+d.revision)===true,description:prior?"Song edit":"First version"});
 }
 for(const c of run.candidates){const d=c.draft,id="candidate:"+c.candidate_id,prior=run.candidates.find(x=>x.candidate_id===d.parent_candidate_id)?.draft,bd=d.breakdown_execution;
  rows.push({id,type:bd?"Breakdown draft":"Suggested edit",label:d.title||"Untitled alternative",at:candidateEvents.get(c.candidate_id)?.at||"",data:d,fields:prior?fields.filter(k=>(d[k]||"")!==(prior[k]||"")):fields.filter(k=>d[k]),current:!project.revision&&project.source_candidate_id===c.candidate_id,archived:visibility.get(id)===true,description:bd?(bd.planned_seconds+"s · "+bd.receipt.inputs.bpm+" BPM · Suno "+(d.model||"v6.1")):(d.revision_note||d.branch||"Song revision"),candidateId:c.candidate_id});
 }
 return rows.sort((a,b)=>Number(b.current)-Number(a.current)||String(b.at).localeCompare(String(a.at)));
}
function historyCompare(row,field){
 const body=$("modal-body");body.replaceChildren(el("h2",row.label+" · "+labelField(field)),el("p",row.type+" compared with your song."));
 const grid=el("div","","history-compare");
 for(const [label,value] of [["Selected version",row.data[field]],["Current version",project[field]]]){const p=panel(label);p.append(el("div",value||"(empty)","history-full"));grid.append(p)}body.append(grid);$("modal").showModal();
}
async function archiveHistory(ids,archived){
 if(!ids.length)return;
 if(dirty)throw Error("Save your current edits before changing history.");
 await call("set_song_history_archived",{run_id:run.run_id,entry_ids:ids,archived});
 await route();notice(archived?"Moved to Archived.":"Version restored to History.");
}
async function applyHistory(row,fields){
 if(!confirm("Use this version? Your current song will stay in History."))return;
 if(dirty)await save();
 if(dirty||saving)throw Error("Save your edits before refreshing.");
 for(const k of fields)project[k]=row.data[k]||"";
 if(row.candidateId)project.source_candidate_id=row.candidateId;
 markDirty();await save();await route();
}
function versions(){
 const p=panel("Song history","Compare takes, revisit edits and find your favorite version.");
 const all=historyRows(),bar=el("div","","toolbar"),content=el("div","","history-list");
 let filter=historyFilter;
 function draw(){content.replaceChildren();const rows=all.filter(r=>filter==="archived"?r.archived:!r.archived&&(filter==="all"||r.fields.includes(filter)));
  for(const r of rows){const box=el("article","","history-entry"+(r.current?" history-current":"")),head=el("div","","history-head"),left=el("div"),badges=el("div","","chip-row");
   add(left,el("h3",r.label),el("p",r.type+" · "+dateLabel(r.at),"hint"));if(r.current)badges.append(chip("Current",true));else if(r.archived)badges.append(chip("Archived"));else if(r.candidateId===project.source_candidate_id)badges.append(chip("Used in song",true));else if(r.candidateId)badges.append(chip("Alternative"));add(head,left,badges);add(box,head,el("p",r.description));
   const tags=el("div","","chip-row");for(const f of r.fields)tags.append(chip(labelField(f)));box.append(tags);
   const preview=r.data.lyrics||r.data.style||r.data.reference_notes||"";if(preview)box.append(el("div",preview.slice(0,320)+(preview.length>320?"…":""),"history-preview"));
   const actions=el("div","","actions");for(const f of ["lyrics","style","reference_notes"])if(r.data[f]||project[f])actions.append(btn("Compare "+labelField(f).toLowerCase(),()=>historyCompare(r,f),"small"));
   if(!r.current){if(!r.archived){if(r.candidateId){actions.append(btn("Use lyrics",()=>applyHistory(r,["lyrics"]),"small"),btn("Use style",()=>applyHistory(r,["style","exclude"]),"small"),btn("Use both",()=>applyHistory(r,["lyrics","style","exclude"]),"small"))}else{actions.append(btn("Restore lyrics",()=>applyHistory(r,["lyrics"]),"small"),btn("Restore all",()=>applyHistory(r,["title","lyrics","style","exclude","reference_notes","arrangement_note"]),"small"))}}
    actions.append(btn(r.archived?"Unarchive":"Archive",()=>archiveHistory([r.id],!r.archived),"small"))}
   box.append(actions);content.append(box)
  }if(!rows.length)content.append(el("p",filter==="archived"?"No archived versions.":"No matching versions yet.","hint"));
 }
 for(const [k,label] of [["all","All changes"],["lyrics","Lyrics"],["style","Style"],["reference_notes","References"],["archived","Archived"]]){const b=btn(label,()=>{filter=k;historyFilter=k;for(const x of bar.children)x.setAttribute("aria-pressed",String(x===b));draw()},"small");b.setAttribute("aria-pressed",String(k===filter));bar.append(b)}
 const cleanup=btn("Archive older saved edits",async()=>{const ids=all.filter(r=>!r.current&&!r.archived&&!r.candidateId).map(r=>r.id);if(ids.length&&confirm("Archive "+ids.length+" older versions?")){for(let i=0;i<ids.length;i+=200)await call("set_song_history_archived",{run_id:run.run_id,entry_ids:ids.slice(i,i+200),archived:true});await route()}},"quiet");
 cleanup.disabled=dirty||!all.some(r=>!r.current&&!r.archived&&!r.candidateId);
 add(p,bar,btn("Refresh history",async()=>{if(dirty)throw Error("Save your edits before refreshing.");await route()},"quiet"),cleanup,content);$("page").append(p);draw();
}
async function openProject(id,tab,epoch,keep=false){if(!token)return signedOut();if(!validRun(id))throw Error("Song not found.");if(!keep||run?.run_id!==id||!project){pendingSave=null;const d=await call("resume_song",{run_id:id});if(epoch!==viewEpoch)return;run=d;project={...d.working_copy};dirty=false;if(d.manifest?.mode==="instrumental"){try{breakdownInfo=await loadBreakdownState(id)}catch{breakdownInfo=null}}else{breakdownInfo=null}}if(epoch!==viewEpoch)return;lastSongHash="#song/"+id+(tab?"/"+tab:"");sessionStorage.setItem("studio-last-song",lastSongHash);const title=project.title||"Untitled song";setCrumbs([["My songs","#songs"],[title,tab?"#song/"+id:null],...(tab?[[pageNames[tab],null]]:[])]);projectTop(tab);({lyrics,style,references,versions}[tab]||overview)()}
async function settings(){
 if(!token)return signedOut();
 pageHero("Your account","Manage your workspace and account access.",returnLink(),"settings");
 const profile=panel("Account","Your signed-in workspace.");
 const plan=panel("Membership","Your current access and billing details.");
 const backup=panel("Your work","Keep a personal copy of your workspace.");
 const layout=el("div","","account-layout");add(layout,profile,plan);$("page").append(layout,backup);
 try{
  const r=await request("/api/account");const a=await r.json();
  add(profile,el("div",a.session==="authenticated"?"Signed in":"Session unavailable","account-state"),el("p",a.account_label),btn("Sign out",()=>$("logout").click(),"secondary"));
  add(plan,el("div",a.membership_label,"account-state"),el("p",a.billing_enabled?"Manage your membership.":"You do not have a paid subscription."));
 }catch{add(profile,el("p","Account details are unavailable. Please sign in again."));add(plan,el("p","Membership details are unavailable."))}
 const file=el("input");file.type="file";file.accept=".json";file.setAttribute("aria-label","Choose a workspace backup");
 const restore=el("details");add(restore,el("summary","Restore a workspace backup"),el("p","Restoring a different workspace will not overwrite your existing songs."),file,btn("Restore backup",async()=>{const f=file.files[0];if(!f)throw Error("Choose a backup file.");if(f.size>32*1024*1024)throw Error("Backup too large.");if(!confirm("Restore the selected backup?"))return;await request("/api/import",{method:"POST",headers:{"Content-Type":"application/json"},body:f});notice("Backup restored.")}));
 add(backup,btn("Download workspace backup",async()=>{const r=await request("/api/export");const url=URL.createObjectURL(await r.blob());const a=link("",url);a.download="songwriterengine-backup.json";a.click();URL.revokeObjectURL(url)}),restore)
}
let previousHash="#songs";
async function route(){
 if(routeLock)return;
 const requested=location.hash||"#songs";
 const hash=requested==="#library"?"#songs":requested;if(hash!==requested)history.replaceState(null,"",hash);
 const target=songPath(hash),prior=songPath(previousHash),sameSong=!!target&&target.id===prior?.id&&run?.run_id===target.id;
 if(saving&&hash!==previousHash){history.replaceState(null,"",previousHash);notice("Saving your song…");return}
 if(dirty&&!sameSong&&hash!==previousHash){if(!confirm("Leave without saving your song?")){history.replaceState(null,"",previousHash);return}dirty=false}
 if(dirty&&hash===previousHash)return;
 const keep=sameSong&&dirty;
 const epoch=++viewEpoch;previousHash=hash;loading=true;notice();$("page").replaceChildren();
 const path=hash.slice(1).split("/"),view=target?target.tab||"overview":path[0];
 document.body.dataset.session=token?"member":"guest";document.body.dataset.view=view;$("login").hidden=!!token;$("logout").hidden=!token;$("connection").textContent=token?"Connected":"Sign in";setCrumbs([[pageNames[view]||"My songs",null]]);
 for(const a of document.querySelectorAll("[data-nav]")){const active=a.dataset.nav===(target?"songs":view==="tests"?"settings":view);a.classList.toggle("active",active);if(active)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")}
 try{if(target)await openProject(target.id,target.tab,epoch,keep);else switch(view){case"songs":await songs(epoch);break;case"tests":await songs(epoch,true);break;case"new":newSong();break;case"settings":await settings();break;default:go("#songs")}
 if(epoch===viewEpoch){document.title=(token?(pageNames[view]||"Workspace")+" | ":"")+"SongwriterEngine";window.scrollTo(0,0)}
 }catch(e){if(epoch===viewEpoch)notice(e.message,true)}finally{if(epoch===viewEpoch)loading=false}
}
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});
window.addEventListener("hashchange",()=>safe(route)());
window.addEventListener("focus",()=>{if(token&&!dirty&&!loading&&!saving&&!$("modal").open&&location.hash===previousHash&&songPath(location.hash)?.tab==="versions")safe(route)()});
$("login").addEventListener("click",safe(login));$("logout").addEventListener("click",()=>{if(dirty&&!confirm("Sign out without saving?"))return;dirty=false;pendingSave=null;sessionStorage.removeItem(CREATE_PENDING);token=undefined;location.replace("/")});
async function start(){const r=await fetch("/api/config",{cache:"no-store"});if(!r.ok)throw Error("Studio setup is unavailable.");config=await r.json();await callback();$("login").hidden=!!token;$("logout").hidden=!token;$("connection").textContent=token?"Connected":"Sign in";if(token){await rpc("initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"songwriterengine-browser",version:"2"}});tools=(await rpc("tools/list")).tools}await route()}
safe(start)();
