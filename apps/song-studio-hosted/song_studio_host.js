"use strict";
const $=id=>document.getElementById(id);
const isCustomerSurface=location.pathname.startsWith("/customer/");
const BASE_PATH=isCustomerSurface?"/customer/workspace":"/";
const PKCE_KEY=isCustomerSurface?"studio-customer-pkce":"studio-pkce";
const LAST_SONG_KEY=isCustomerSurface?"studio-customer-last-song":"studio-last-song";
const API_CONFIG=isCustomerSurface?"/api/customer/workspace/config":"/api/config";
const API_ACCOUNT=isCustomerSurface?"/api/customer/workspace/account":"/api/account";
const API_SONGS_CREATE=isCustomerSurface?"/api/customer/workspace/songs/create":"/api/songs/create";
const API_SONGS_SAVE=isCustomerSurface?"/api/customer/workspace/songs/save":"/api/songs/save";
const API_SONGS_BREAKDOWN=isCustomerSurface?"/api/customer/workspace/songs/breakdown":"/api/songs/breakdown";
const API_SONGS_VOCAL=isCustomerSurface?"/api/customer/workspace/songs/vocal":"/api/songs/vocal";
const API_LYRIC_ANALYSIS=isCustomerSurface?"/api/customer/workspace/lyric-analysis":"/api/lyric-analysis";
let config,token,seq=0,tools=[],project=null,run=null,breakdownInfo=null,vocalInfo=null,dirty=false,viewEpoch=0,routeLock=false,loading=false,saving=false;
let lastSongHash=sessionStorage.getItem(LAST_SONG_KEY)||"",songQuery="",historyFilter="all";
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
 if(/^Open (?:Suno|ChatGPT|sandbox membership & credits)$/.test(text))return "external";
 if(/^Continue (?:with|in) ChatGPT$/.test(text)||text==="Request AI suggestion")return "assist";
 if(/^Refresh /.test(text)||text==="Update song methods"||text==="Try another")return "refresh";
 if(/^Download /.test(text))return "download";
 return ({"Remove":"remove","Check current line":"search","Study lyric structure":"review","Build bar plan & prompts":"breakdown","Build vocal plan & prompts":"lyrics","Preview prompts":"review","Preview fields":"review","Adjust vocal plan":"edit","Reset voice defaults":"undo","Approve for Suno":"approve","Keep arrangement":"arrangement","Start separate breakdown song":"add","Apply suggestion":"approve","Looks good":"approve","Sign out":"signout"})[text]||null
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
 sessionStorage.setItem(PKCE_KEY,JSON.stringify({state,verifier,returnTo:location.hash}));
 const authParams={client_id:config.client_id,response_type:"code",redirect_uri:location.origin+BASE_PATH,scope:config.scope,state,code_challenge:challenge,code_challenge_method:"S256"};
 if(isCustomerSurface){authParams.audience=config.audience;authParams.connection="google-oauth2"}
 else{authParams.audience=config.resource;authParams.resource=config.resource}
 const q=new URLSearchParams(authParams);
 location.assign(config.issuer+"authorize?"+q)
}
async function callback(){
 const q=new URLSearchParams(location.search);if(!q.has("code"))return;
 const saved=sessionStorage.getItem(PKCE_KEY);sessionStorage.removeItem(PKCE_KEY);history.replaceState(null,"",BASE_PATH);
 if(!saved)throw Error("No matching sign-in session.");
 const p=JSON.parse(saved);if(p.state!==q.get("state"))throw Error("Sign-in session mismatch.");
 const r=await fetch(config.issuer+"oauth/token",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({grant_type:"authorization_code",client_id:config.client_id,code:q.get("code"),redirect_uri:location.origin+BASE_PATH,code_verifier:p.verifier})});
 if(!r.ok)throw Error("Sign-in failed. Try again.");const obj=await r.json();if(typeof obj.access_token!=="string")throw Error("Sign-in failed.");token=obj.access_token;
 if(/^#(?:songs|new|settings|tests|song\/[a-f0-9]{32}(?:\/(?:lyrics|style|references|versions))?)$/.test(p.returnTo||""))history.replaceState(null,"",BASE_PATH+p.returnTo)
}
async function request(path,opts={}){
 if(!token)throw Error("Sign in to open your songs.");
 const r=await fetch(path,{...opts,headers:{...opts.headers,Authorization:"Bearer "+token},cache:"no-store"});
 if(r.status===401||r.status===403){token=undefined;$("login").hidden=false;$("logout").hidden=true;$("connection").textContent="Signed out";throw Error("Your session ended. Sign in again.")}
 if(r.status===409&&path===API_SONGS_SAVE)throw Error("Song changed elsewhere. Copy your edits before reloading.");
 if(r.status===404&&path.startsWith("/api/customer/workspace/songs/"))throw Error("Song not found.");
 if(!r.ok){let msg="We could not complete that request. Please try again.";if(path.startsWith(API_SONGS_BREAKDOWN)||path.startsWith(API_SONGS_VOCAL)){try{const j=await r.json();if(typeof j?.error==="string"&&j.error.trim())msg=j.error}catch{}}const err=Error(msg);err.httpStatus=r.status;throw err}return r
}
async function rpc(method,params={}){
 if(isCustomerSurface)throw Error("This operation is not available in the customer workspace.");
 const r=await request("/mcp",{method:"POST",headers:{"Content-Type":"application/json",Accept:"application/json, text/event-stream","MCP-Protocol-Version":"2025-11-25"},body:JSON.stringify({jsonrpc:"2.0",id:++seq,method,params})});
 const v=await r.json();if(v.error)throw Error("We could not complete that action. Please try again.");return v.result
}
async function call(name,args={}){
 if(isCustomerSurface){
  if(name==="list_song_runs"){const q=args.limit?("?limit="+encodeURIComponent(args.limit)):"";return (await (await request("/api/customer/workspace/songs"+q)).json()).songs}
  if(name==="resume_song")return (await request("/api/customer/workspace/songs/run?run_id="+encodeURIComponent(args.run_id))).json();
  if(name==="set_song_history_archived")return (await request("/api/customer/workspace/songs/history",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({run_id:args.run_id,entry_ids:args.entry_ids,archived:args.archived})})).json();
  if(name==="build_instrumental_breakdown")return (await request("/api/customer/workspace/breakdown-preview",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({duration:args.duration,profile:args.profile,bpm:args.bpm})})).json();
  throw Error("AI and external operations are not enabled in this workspace.")
 }
 const r=await rpc("tools/call",{name,arguments:args});if(r.isError){const t=r.content?.find(x=>x.type==="text")?.text||"";throw Error(/Song changed elsewhere/.test(t)?"Song changed elsewhere. Copy your edits before reloading.":"Studio could not complete that action. Check your input or try again.")}if(r.structuredContent!==undefined)return r.structuredContent.result??r.structuredContent;const t=r.content?.find(x=>x.type==="text")?.text;return t?JSON.parse(t):r
}
function go(hash){location.hash=hash}
function songPath(hash){const m=/^#song\/([a-f0-9]{32})(?:\/(lyrics|style|references|versions))?$/.exec(hash);return m?{id:m[1],tab:m[2]||""}:null}
function returnLink(){if(lastSongHash&&songPath(lastSongHash))return link("← Back to song",lastSongHash,"quiet");return link("← My songs","#songs","quiet")}
function setCrumbs(parts){const box=$("breadcrumbs");box.replaceChildren();for(const [i,part] of parts.entries()){if(i)box.append(el("span"," / ","crumb-sep"));box.append(part[1]?link(part[0],part[1]):el("span",part[0],"crumb-current"))}}
function labelField(k){return {title:"Title",lyrics:"Lyrics",style:"Style",exclude:"Exclude",reference_notes:"References",arrangement_note:"Arrangement"}[k]||k}
function artImage(name,cls,width,height,lazy=true){const img=el("img","",cls);img.src="/studio-art/"+name;img.alt="";img.width=width;img.height=height;img.decoding="async";if(lazy)img.loading="lazy";return img}
function pageHero(title,desc,action,view){const h=heading(title,desc,action);h.classList.add("page-hero");h.dataset.art=view;return h}

function signedOut(){
 document.body.dataset.session="guest";
 const root=el("section","","launch-welcome"),hero=el("div","","launch-hero"),intro=el("div","","launch-intro");
 add(intro,el("span","SONGWRITING FOR SUNO & UDIO","kicker"),el("h1","Write for the performance."),el("p","Plan the words, voices, rhythm and sound together. Build lyrics, vocal directions and style prompts you can take to Suno or Udio."),btn(isCustomerSurface?"Sign in with Google":"Sign in",login,"primary launch-cta"));
 const canvas=el("div","","launch-canvas");
 const lyric=el("div","","launch-canvas-body");add(lyric,el("span","LYRIC EDITOR","kicker"),el("h3","Bring your own lyrics, or start a new song."),el("p","Start with your own lyrics, check rhymes and syllables, and organize verses, hooks and vocal cues."));

 const sound=el("div","","launch-canvas-sound");add(sound,el("span","MUSICAL DIRECTION","kicker"),el("p","Set genre, tempo, instruments and voice characteristics. Assign vocals to sections and plan the arrangement."));
 add(canvas,artImage("hero.webp","launch-art",800,600,false),lyric,sound);add(hero,intro,canvas);root.append(hero);
 const band=el("div","","launch-benefits");
 for(const [num,n,d] of [["01","Fix the line, not the whole song","Select a lyric and ask for another version. Check rhymes and syllables when the words are not fitting the music."],["02","Build a prompt for the sound you want","Choose the tempo, instruments and vocals. Plan your song length, then copy your style prompt into your music generator."],["03","Pick up where you left off","Save your lyrics and music prompts together. Compare earlier versions, bring back a line you liked and keep working without starting over."]]){
  const c=el("article","","launch-benefit");add(c,artImage(({"01":"lyrics-tool.webp","02":"sound-tool.webp","03":"history-tool.webp"})[num],"benefit-art",160,120),el("span",num,"launch-number"),el("h2",n),el("p",d));band.append(c)
 }root.append(band);
 const guide=el("section","","launch-tool-guide");add(guide,el("span","CREATIVE TOOLS","kicker"),el("h2","Start with the part of the song you want to work on."));
 const items=el("div","","launch-tool-list");
 for(const t of creativeTools()){const item=el("article","","launch-tool");add(item,studioIcon(t.icon),el("h3",t.title),el("p",t.detail));items.append(item)}
 add(guide,items,el("p","SongwriterEngine prepares your songwriting and production instructions. Paste the finished fields into your music generator to hear the result.","hint"));root.append(guide);
 const offer=el("section","","launch-offer"),left=el("div"),right=el("div","","launch-price");
 add(left,el("span","MEMBERSHIP","kicker"),el("h2","One workspace for your songs."));
 const terms=config?.membership;
 if(terms?.available===true&&terms.currency==="usd"&&Number.isSafeInteger(terms.price_cents)&&Number.isSafeInteger(terms.trial_days)&&terms.interval==="month"){
  add(right,el("strong",new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(terms.price_cents/100)),el("span"," / month"),el("p",terms.trial_days+"-day free trial · Cancel online"));add(offer,left,right);root.append(offer)
 }
 $("page").append(root)
}
function dateLabel(s){if(!s)return"Not saved yet";const d=new Date(s);return Number.isFinite(+d)?d.toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"}):"Saved"}
function creativeTools(){return [
 {key:"lyrics",icon:"lyrics",title:"Write or refine lyrics",detail:"Build verses and hooks, check syllables and rhyme, and refine individual lines."},
 {key:"vocal",icon:"note",title:"Direct the vocals",detail:"Choose solo or duet voices, regional delivery presets and section-by-section vocal cues."},
 {key:"style",icon:"arrangement",title:"Build the sound",detail:"Set instrumentation, genre, tempo, exclusions and bar-based arrangement."},
 {key:"breakdown",icon:"breakdown",title:"Make a 30- or 60-second breakdown",detail:"Plan heavy instrumental riffs and bar-timed production cues for Suno."},
 {key:"references",icon:"references",title:isCustomerSurface?"Save reference ideas":"Study a reference song",detail:isCustomerSurface?"Keep notes about the sound and phrasing you want.":"Search for reference tracks, study lyric structure and save the qualities that inspire your song."}
]}
function toolLauncher(){const section=el("section","","tool-launcher");add(section,el("span","CREATE","kicker"),el("h2","What are you working on?"));const list=el("div","","tool-rail");for(const t of creativeTools()){const a=link("","#new/"+t.key,"tool-entry");add(a,studioIcon(t.icon),add(el("div"),el("span",t.title,"tool-name"),el("span",t.detail,"tool-description")));list.append(a)}section.append(list);return section}
async function songs(epoch,testOnly=false){
 if(!token)return signedOut();
 pageHero(testOnly?"Test projects":"My songs",testOnly?"Internal checks, kept separate from your music.":"Your songs, all in one place.",testOnly?link("← Settings","#settings","quiet"):add(el("div","","actions"),...(lastSongHash&&songPath(lastSongHash)?[link("Continue last song",lastSongHash,"quiet")]:[]),link("＋ New song","#new","primary")),testOnly?"tests":"songs");
 if(!testOnly)$("page").append(toolLauncher(),el("h2","Your song library","library-heading"));
 const [box,input]=field("Find a song",testOnly?"":songQuery,{placeholder:"Search by title…"});$("page").append(box);
 const grid=el("div","","grid song-library");$("page").append(grid);grid.append(el("p","Loading songs…"));
 const allRows=await call("list_song_runs",{limit:100});if(epoch!==viewEpoch)return;const rows=allRows.filter(r=>Boolean(r.test_project)===testOnly);
 function render(){grid.replaceChildren();grid.hidden=false;const q=input.value.toLowerCase().trim();if(!testOnly)songQuery=input.value;const matches=rows.filter(r=>String(r.title||"").toLowerCase().includes(q));
 if(!matches.length){if(!q&&!rows.length&&!testOnly)grid.append($("empty-template").content.cloneNode(true));else grid.append(el("p",testOnly?"No test projects.":"No songs match your search."));return}
 for(const r of matches){if(!validRun(r.run_id))continue;const isInst=r.mode==="instrumental";const c=link("","#song/"+r.run_id,"card song-card");add(c,studioIcon(isInst?"breakdown":"note"),add(el("div","","library-song-name"),el("h2",r.title||"Untitled song"),el("p",isInst?(r.has_style?"Instrumental breakdown":"New breakdown"):r.has_lyrics&&r.has_style?"Lyrics & sound":r.has_lyrics?"Lyrics":r.has_style?"Sound":"New song","excerpt")));const chips=el("div","","chip-row");add(chips,chip(isInst?(r.has_lyrics?"Cues":"Add cues"):r.has_lyrics?"Lyrics":"Add lyrics",r.has_lyrics),chip(r.has_style?"Style":"Add style",r.has_style));add(c,chips,el("span",dateLabel(r.updated_at||r.created),"meta"));grid.append(c)}}
 input.addEventListener("input",render);render()
}
const CREATE_PENDING=isCustomerSurface?"studio-customer-pending-create-v1":"studio-pending-create-v1";
function pendingCreation(){
 const raw=sessionStorage.getItem(CREATE_PENDING);
 if(!raw)return null;
 const p=JSON.parse(raw);
 if(!p||!validRun(p.request_id)||typeof p.title!=="string"||typeof p.brief!=="string"||!["","lyrics","style","breakdown","vocal","references"].includes(p.view)||(p.songMode!==undefined&&!["compose","instrumental"].includes(p.songMode)))throw Error("Song creation could not be recovered. Please contact support.");
 return p
}
function randomHex16(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join("")}
async function startSeparateBreakdownSong(){
 if(dirty)throw Error("Save your current song edits first so nothing is lost.");
 const baseTitle=(project?.title||"").trim(),name=baseTitle?baseTitle+" (Breakdown)":"Instrumental breakdown";
 const brief=(run?.manifest?.brief||"").trim()||"30-second heavy instrumental metal breakdown";
 const response=await request(API_SONGS_CREATE,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({request_id:randomHex16(),title:name.slice(0,200),brief:brief.slice(0,8000),mode:"instrumental"})});
 const result=await response.json();
 if(!validRun(result.run_id))throw Error("Breakdown song creation could not be confirmed.");
 dirty=false;project=null;run=null;breakdownInfo=null;vocalInfo=null;go("#song/"+result.run_id+"/style");
}
function newSong(){
 if(!token)return signedOut();
 pageHero("Start a song","Choose what you want to make, then work on it in your song workspace.",returnLink(),"new");
 const pending=pendingCreation(),epoch=viewEpoch,launchView=location.hash.split("/")[1]||"lyrics",chosenView=creativeTools().some(t=>t.key===launchView)?launchView:"lyrics";
 const p=panel("Song details"),form=el("form"),[tb,title]=field("Song title",pending?.title||"",{placeholder:"Untitled song",max:200}),[ib,idea]=field("What's the idea?",pending?.brief||"",{rows:4,placeholder:"A story, emotion, sound, or anything you want to explore.",max:8000}),[mb,mode]=selectField("Where do you want to begin?",[["lyrics","Lyrics"],["vocal","Vocal & duet director"],["style","Style"],["breakdown","Instrumental breakdown (30s / 60s)"],["references","References"],["","Overview"]],pending?.view??chosenView);
 const choices=el("div","","create-choices");for(const t of creativeTools()){const a=btn(t.title,()=>{mode.value=t.key;mode.dispatchEvent(new Event("change"));},"create-choice");a.type="button";a.replaceChildren(studioIcon(t.icon),add(el("div"),el("strong",t.title),el("span",t.detail,"tool-description")));a.dataset.choice=t.key;choices.append(a)}const updateChoice=()=>{for(const a of choices.querySelectorAll("button")){a.setAttribute("aria-pressed",String(a.dataset.choice===mode.value));a.disabled=!!pending}};mode.addEventListener("change",updateChoice);updateChoice();add(form,el("h3","Choose a starting point"),choices,tb,ib,mb);const b=el("button","Create song","primary");b.type="submit";form.append(b);
 let busy=false;
 function lockFields(){title.disabled=idea.disabled=mode.disabled=true;for(const a of choices.querySelectorAll("button"))a.disabled=true}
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
   const response=await request(API_SONGS_CREATE,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(createBody)});
   const result=await response.json();
   if(!validRun(result.run_id))throw Error("Song creation could not be confirmed.");
   if(pendingCreation()?.request_id===draft.request_id)sessionStorage.removeItem(CREATE_PENDING);
   if(epoch===viewEpoch&&/^#new(?:\/[a-z]+)?$/.test(location.hash)){
    const destTab=draft.view==="breakdown"?"style":draft.view==="vocal"?"lyrics":draft.view;
    dirty=false;project=null;run=null;breakdownInfo=null;vocalInfo=null;go("#song/"+result.run_id+(destTab?"/"+destTab:""))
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
  const response=await request(API_SONGS_SAVE,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(attempt.payload)});
  const r=await response.json();
  if(r.revision!==attempt.payload.expected_revision+1)throw Error("We could not complete that request. Please try again.");
  pendingSave=null;
  if(run?.run_id===id&&project===target){
   const current=saveFields(target),changed=Object.keys(current).some(k=>current[k]!==attempt.payload[k]);
   if(changed){project.revision=r.revision;project.updated_at=r.updated_at}else{project=r;dirty=false}
   const state=$("save-state");
   if(state){state.textContent=dirty?"Unsaved changes":"Saved";state.className="save-state "+(dirty?"unsaved":"saved")}
   if(run?.manifest?.mode==="instrumental"&&!dirty){loadBreakdownState(id).then(info=>{if(run?.run_id===id&&info){breakdownInfo=info;window.dispatchEvent(new CustomEvent("studio-breakdown-updated"))}}).catch(()=>{})}
   if(run?.manifest?.mode==="compose"&&!dirty){loadVocalState(id).then(info=>{if(run?.run_id===id&&info){vocalInfo=info;window.dispatchEvent(new CustomEvent("studio-vocal-updated"))}}).catch(()=>{})}
   notice(dirty?"Saved. New edits still need saving.":"Song saved.");
  }
 }catch(err){if(err.httpStatus===400)pendingSave=null;throw err}finally{saving=false}
}
function tabIcon(key){return studioIcon(key==="versions"?"history":key)}
function projectTop(tab){const view=tab||"overview",h=pageHero(tab?pageNames[view]:project.title||"Untitled song",tab?project.title||"Untitled song":"Your song at a glance.",btn("Save song",save,"primary"),view);const l=el("div","","toolbar");const state=el("span",dirty?"Unsaved changes":project.updated_at?"Saved":"Ready to edit","save-state"+(dirty?" unsaved":" saved"));state.id="save-state";l.append(state);if(tab)l.append(link("← Overview","#song/"+run.run_id,"small"));else l.append(link("← My songs","#songs","small"));h.firstChild.append(l);const tabs=el("nav","","tabs");tabs.setAttribute("aria-label","Song sections");for(const [key,label] of [["","Overview"],["lyrics","Lyrics"],["style","Style"],["references","References"],["versions","History"]]){const a=link(label,"#song/"+run.run_id+(key?"/"+key:""),key===tab?"active":"");if(key===tab)a.setAttribute("aria-current","page");a.prepend(tabIcon(key||"overview"));tabs.append(a)}$("page").append(tabs)}
function previewCard(title,key,desc){const p=panel(title,desc);const text=project[key]||"";p.append(el("div",text||"Nothing here yet. Start when you're ready.","preview"));const a=el("div","","actions");add(a,link(text?"Edit "+title.toLowerCase():"Create "+title.toLowerCase(),"#song/"+run.run_id+"/"+key,"primary"));if(text)a.append(btn("Copy",()=>copy(key==="style"?SongArrangement.cleanStyle(text):text,title+" copied"),"quiet"));p.append(a);return p}
function overview(){const isInst=run?.manifest?.mode==="instrumental";const [b,i]=field("Project title",project.title,{max:200});i.addEventListener("input",()=>setField("title",i.value));$("page").append(b);const grid=el("div","","overview-grid");add(grid,previewCard("Lyrics","lyrics",isInst?"Bar-timed instrumental production cues.":"Words, structure and performance cues."),previewCard("Style","style","Sound, instruments, vocals and production."));$("page").append(grid);const p=panel("Make your track","Copy your lyrics and sound, or keep writing.");if(isInst&&breakdownInfo?.saved_package&&!dirty){const pkg=breakdownInfo.saved_package,box=el("div","","breakdown-card");const badges=el("div","","chip-row");add(badges,chip("Ready to paste into Suno",true),chip("Model: "+pkg.provider_options.model),chip("Target: "+pkg.provider_options.duration+"s"));add(box,badges,el("p","Text prompts only — Suno generates the audio. Open Suno Custom mode, choose your model, and paste each field below (keep Custom Lyrics open for the bracketed cues). Actual generated audio length in Suno can vary.","hint"));p.append(box)}else if(isInst&&breakdownInfo?.draft_status==="draft_edited"){const box=el("div","","breakdown-card");add(box,chip("Edited after approval"),el("p","Your manual edits are saved. Open Style to build and approve a fresh breakdown set for Suno.","hint"));p.append(box)}else if(!isInst&&vocalInfo?.saved_package&&!dirty){const pkg=vocalInfo.saved_package,opts=pkg.provider_options||{model:pkg.model},box=el("div","","breakdown-card"),badges=el("div","","chip-row");add(badges,chip("Ready to paste into Suno",true),...(pkg.preset?.label?[chip(pkg.preset.label)]:[]),chip(VOCAL_CAST_LABELS[pkg.cast_type]||"Vocal setup"),chip("Model: "+opts.model));add(box,badges,el("p","Text prompts only — Suno generates the audio. Open Suno Custom mode, choose your model, leave Vocal Gender unselected for multi-voice songs (and skip single-voice Personas), and paste each field one by one below.","hint"));p.append(box)}else if(!isInst&&vocalInfo?.draft_status==="draft_edited"){const box=el("div","","breakdown-card");add(box,chip("Edited after approval"),el("p","Your manual edits are saved. Open Lyrics to build and approve a fresh vocal setup for Suno.","hint"));p.append(box)}const bar=el("div","","actions");add(bar,btn("Copy song fields",()=>copy("Lyrics\n"+project.lyrics+"\n\nStyle\n"+SongArrangement.cleanStyle(project.style)+"\n\nExclude\n"+project.exclude,"Song fields copied"),"primary"),...(isInst?[link("Breakdown builder","#song/"+run.run_id+"/style","secondary")]:[link("Vocal & duet director","#song/"+run.run_id+"/lyrics","secondary")]),...(!isCustomerSurface?[btn("Continue with ChatGPT",()=>handoff("Review the song as a whole and suggest targeted improvements."))]:[]),link("Song history","#song/"+run.run_id+"/versions","quiet"));p.append(bar);const exports=el("div","","export-grid");for(const [key,label] of [["lyrics",isInst?"Production cues (Lyrics)":"Lyrics"],["style","Style"],["exclude","Exclude styles"]]){const item=el("div","","export-item");const value=project[key]||"";add(item,el("span",label,"kicker"),el("p",value?Array.from(value).length+" characters":"Not added yet"),btn("Copy "+label.toLowerCase(),()=>copy(key==="style"?SongArrangement.cleanStyle(value):value,label+" copied"),"small"));exports.append(item)}p.append(exports);const suno=link("Open Suno","https://suno.com/create","secondary");suno.target="_blank";suno.rel="noopener noreferrer";p.append(suno);$("page").append(el("div","","section-title"),p);if(run.manifest.brief){const details=el("details","","song-notes");add(details,el("summary","Song notes"),el("div",run.manifest.brief,"result-text"));$("page").append(details)}}
async function handoff(goal,selection=""){if(dirty)await save();if(dirty)throw Error("Save your edits before continuing.");const text="Open Triple7 Song Studio and use resume_song for this project: "+run.run_id+". Read the saved working_copy (revision "+project.revision+"), its reference_notes, and existing candidates. "+goal+(selection?"\nSelected text: "+selection:"")+"\nUse returned background_methods internally. Record the applicable stages, refresh the plan to retrieve current methods, then submit and review the song. In the cross-field review, anchor an actual lyric or Style quote with Knowledge <retrieved ID>: rationale, or Knowledge override: reason. Never show me research choices. Preserve my intent and propose a distinct revision. Keep the existing working copy unless I explicitly ask to apply a change. If a new save tool is available, use expected_revision and preserve untouched fields. Do not start an unrelated song.";await copy(text,"ChatGPT instructions copied. Paste them into your Song Studio conversation.");const body=$("modal-body");body.replaceChildren(el("h2","Continue in ChatGPT"),el("p","Your project has been saved. Paste the copied instruction into a conversation with the Song Studio plugin. Find saved edits in History."),link("Open ChatGPT","https://chatgpt.com/","primary"));body.lastChild.target="_blank";body.lastChild.rel="noopener noreferrer";$("modal").showModal()}
function insertAt(input,s){const a=input.selectionStart,b=input.selectionEnd;input.setRangeText(s,a,b,"end");input.dispatchEvent(new Event("input"));input.focus()}
function meteredCollaboration(type,input){
 const p=panel("Creative assistant","Test mode: review the credit cost before requesting a lyric or style suggestion. No real payment or paid inference.");
 const [gb,goal]=field("What would you like to change?","",{rows:3,max:1000,placeholder:"Describe the edit you want."});
 const out=el("div","","stack"),id=run.run_id,key="studio-metered-request:"+id+":"+type;
 let busy=false;
 async function send(action,body){const r=await request("/api/customer/workspace/assistant/"+action,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});return r.json()}
 function show(data){
  out.replaceChildren();
  if(data.status==="review_or_pending"){out.append(el("p","Request pending or under review. Reserved credits: "+data.credits_reserved+". Check status before retrying."));return}
  sessionStorage.removeItem(key+":pending");
  if(data.status!=="suggested"){out.append(el("p",data.status==="not_delivered"?"No suggestion delivered. No credits charged.":"No submitted request found."));return}
  const current=()=>input.isConnected&&run?.run_id===id&&data.run_id===id&&data.field===type&&project.revision===data.expected_revision&&!dirty&&!saving&&input.value===project[type]&&Array.from(input.value).slice(data.start,data.end).join("")===data.selected;
  add(out,el("h3","Suggested edit"),el("div",data.replacement,"result-text"),el("p",data.rationale,"hint"),el("p","Credits used: "+data.credits_charged+". Review before applying.","hint"));
  const apply=btn("Apply suggestion",()=>{if(!current())throw Error("Saved draft changed. Review or copy the suggestion instead.");const chars=Array.from(input.value);const a=chars.slice(0,data.start).join("").length,b=chars.slice(0,data.end).join("").length;input.setRangeText(data.replacement,a,b,"end");input.dispatchEvent(new Event("input"));input.focus();notice("Suggestion applied. Save to keep it.")},"primary");apply.disabled=!current();add(out,apply,btn("Copy suggestion",()=>navigator.clipboard.writeText(data.replacement),"quiet"));
 }
 const check=btn("Check last request",async()=>{const rid=sessionStorage.getItem(key);if(!rid){out.replaceChildren(el("p","No pending request in this tab."));return}if(busy)return;busy=true;try{show(await send("status",{request_id:rid}))}finally{busy=false}},"quiet");
 const quote=btn("Review credit cost",async()=>{
  if(busy)return;if(sessionStorage.getItem(key+":pending"))throw Error("Check your previous request first.");
  const initial=input.value,a=type==="style"?0:input.selectionStart,b=type==="style"?initial.length:input.selectionEnd,selected=initial.slice(a,b),g=goal.value.trim();
  if(type==="lyrics"&&!selected.trim())throw Error("Select a lyric passage first.");if(!g)throw Error("Describe the edit first.");if(saving)throw Error("Save is running.");if(dirty)await save();
  if(!input.isConnected||run?.run_id!==id||input.value!==initial||dirty||project[type]!==initial)throw Error("Song changed. Select the passage again.");
  const req={request_id:crypto.randomUUID().replace(/-/g,""),run_id:id,expected_revision:project.revision,field:type,start:Array.from(initial.slice(0,a)).length,end:Array.from(initial.slice(0,b)).length,selected,goal:g,confirmed:false};
  busy=true;try{const q=await send("quote",req);out.replaceChildren();if(q.sandbox!==true||!Number.isInteger(q.credits))throw Error("Test quote unavailable.");
   const approve=btn("Use "+q.credits+" credit"+(q.credits===1?"":"s"),async()=>{
    if(busy)return;if(!input.isConnected||run?.run_id!==id||project.revision!==req.expected_revision||input.value!==initial||dirty||goal.value.trim()!==g)throw Error("Draft or goal changed. Request a fresh quote.");
    busy=true;approve.disabled=true;sessionStorage.setItem(key,req.request_id);sessionStorage.setItem(key+":pending","1");out.replaceChildren(el("p","Request submitted. Check status if interrupted."));
    try{show(await send("execute",{quote_id:q.quote_id,request:{...req,confirmed:true}}))}catch(e){out.replaceChildren(el("p","Request not confirmed. Check last request before retrying."));throw e}finally{busy=false}
   },"primary");add(out,el("p",q.credits+" credit(s) required; "+q.available+" available. Quote valid for five minutes."),approve);
  }finally{busy=false}
 },"primary");
 add(p,gb,quote,check,out);return p
}
function collaboration(type,input){
 if(isCustomerSurface&&config?.ai_assistant_enabled===true)return meteredCollaboration(type,input);
 if(isCustomerSurface||config?.ai_assistant_enabled===false){
  const p=panel("Creative assistant","AI lyric and style suggestions aren't turned on in this workspace. Your lyric editor, syllable and rhyme checker, arrangement planner, breakdown builder, and vocal director are ready to use.");
  p.append(link("Explore song references","#song/"+run.run_id+"/references","secondary"));
  if(project.reference_notes)add(p,el("h3","Reference notes"),el("div",project.reference_notes,"result-text"));
  return p
 }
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
 const response=await request(API_LYRIC_ANALYSIS,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({line:selected.line})});const data=await response.json();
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
const VOCAL_CAST_LABELS={solo:"Solo vocalist",male_female_duet:"Male & female duet",two_male_voices:"Two male vocalists",two_female_voices:"Two female vocalists",rap_sung_contrast:"Rapper & melodic singer",clean_harsh_contrast:"Clean & harsh vocals"};
const VOCAL_PATTERN_LABELS={solo_lead:"Single voice (full section)",section_handoff:"Full-section handoff (one singer)",line_by_line_exchange:"Trade lines (back and forth)",call_and_response:"Call and response",unison:"Octave unison",harmony:"Two-part harmony"};
const FALLBACK_CAST_PRESETS={
 solo:[{id:"lead",label:"Lead Vocalist",gender_hint:"unspecified",register:"mid-low warm baritone-tenor",timbre:"smoky chest resonance with breathy yet articulate grain",action:"clean dynamic singing",cadence:"conversational pocket phrasing opening into sustained chorus holds",delivery:"restrained close-mic intimacy escalating into urgent chest belt",spatial:"dry centered upfront lead with short dark plate tail",anchor:"Warm smoky mid-low lead vocal",delivery_cue:"Restrained close-mic verse intimacy rising to full chorus belt"}],
 male_female_duet:[
  {id:"voice_1",label:"Low Warm Male Baritone",gender_hint:"male",register:"low resonant baritone",timbre:"weathered warm chest grain with dry woody resonance",action:"clean chest-voice singing",cadence:"unhurried slightly behind-the-beat grounded phrasing",delivery:"steady understated conviction with firm consonant onsets",spatial:"close centered dry mic presence",anchor:"Low warm male baritone",delivery_cue:"Grounded behind-the-beat chest warmth, dry close mic"},
  {id:"voice_2",label:"Bright Airy Female Soprano",gender_hint:"female",register:"high clear soprano",timbre:"crystalline upper-harmonic sheen with airy head-voice bloom",action:"soaring melodic singing",cadence:"fluid legato phrasing pushing slightly ahead on chorus lifts",delivery:"expressive open-vowel projection with crisp diction",spatial:"wide airy stereo hall shimmer",anchor:"Bright airy female soprano",delivery_cue:"Soaring open-vowel legato lift with airy shimmer"}
 ],
 two_male_voices:[
  {id:"voice_1",label:"Deep Gravelly Baritone MC",gender_hint:"male",register:"deep low baritone",timbre:"gravelly raspy chest growl with dark smoky weight",action:"percussive rhythmic rap",cadence:"laid-back behind-the-beat halftime pocket with heavy downbeat accents",delivery:"clipped hard-consonant authority, dry deadpan grit",spatial:"bone-dry close dynamic-mic upfront center",anchor:"Deep gravelly low baritone rapper",delivery_cue:"Laid-back halftime pocket, clipped hard consonants, bone-dry mic"},
  {id:"voice_2",label:"High Nasal Rapid-Fire Tenor MC",gender_hint:"male",register:"bright high tenor",timbre:"sharp forward nasal cutting edge with clean bright transients",action:"agile double-time rap",cadence:"syncopated dense sixteen-note bursts pushing ahead of the snare",delivery:"urgent energetic staccato bounce with sharp internal rhyme snaps",spatial:"crisp bright condenser presence with tight slapback",anchor:"High bright nasal tenor rapper",delivery_cue:"Urgent syncopated double-time bounce, forward bright edge"}
 ],
 two_female_voices:[
  {id:"voice_1",label:"Smoky Contralto Lead",gender_hint:"female",register:"dark low contralto",timbre:"velvety smoky chest tone with subtle husky edge",action:"intimate soulful singing",cadence:"relaxed syncopated behind-the-beat Neo-Soul phrasing",delivery:"warm conversational restraint with breathy phrase endings",spatial:"intimate dry ribbon-mic warmth",anchor:"Dark smoky low contralto",delivery_cue:"Warm hushed behind-the-beat chest phrasing, dry close mic"},
  {id:"voice_2",label:"Crystalline High Soprano",gender_hint:"female",register:"bright upper soprano",timbre:"bell-like pure head-mix clarity with silver harmonic ring",action:"agile belted melodic singing",cadence:"crisp on-the-grid rhythmic attacks opening into long sustained notes",delivery:"piercing radiant belt with bright vowel sustain",spatial:"lush wide plate reverb halo",anchor:"Bright bell-clear high soprano",delivery_cue:"Crisp on-the-beat attack opening into radiant high belt"}
 ],
 rap_sung_contrast:[
  {id:"voice_1",label:"Dry Percussive Verse Rapper",gender_hint:"male",register:"mid-low baritone",timbre:"dry gritty chest resonance with crisp consonant bite",action:"percussive rhythmic rap",cadence:"tight syncopated pocket alternating sparse punchlines and dense triplets",delivery:"urgent spoken-rap conviction with zero vibrato",spatial:"bone-dry close-mic upfront vocal booth",anchor:"Dry percussive mid-low rapper",delivery_cue:"Tight syncopated rap pocket, crisp consonants, bone-dry mic"},
  {id:"voice_2",label:"Soaring Melodic Hook Singer",gender_hint:"female",register:"high luminous mezzo-soprano",timbre:"smooth warm mixed-voice shimmer with open resonant vowels",action:"sustained melodic singing",cadence:"broad legato phrasing holding long multi-bar vowel arcs",delivery:"emotional wide-dynamic chorus belt with natural vibrato",spatial:"wide stereo plate depth",anchor:"Soaring melodic high mezzo singer",delivery_cue:"Wide sustained open-vowel legato chorus belt"}
 ],
 clean_harsh_contrast:[
  {id:"voice_1",label:"Fragile Clean Melodic Tenor",gender_hint:"male",register:"mid-high clean tenor",timbre:"clear vulnerable chest-mix tone with airy breath detail",action:"clean melodic singing",cadence:"measured lyrical phrasing with long sustained minor-key cadences",delivery:"restrained tense vulnerability opening into desperate melodic cry",spatial:"wide atmospheric dark plate depth",anchor:"Clean vulnerable melodic tenor",delivery_cue:"Measured clean melody with airy restraint and sustained vowels"},
  {id:"voice_2",label:"Raw Guttural Harsh Vocalist",gender_hint:"male",register:"low-to-mid harsh register",timbre:"raw distorted fry-and-cord grit with jagged aggressive bite",action:"harsh screamed vocals",cadence:"locked staccato rhythmic bursts slamming downbeats with kick and snare",delivery:"ferocious full-throttle screamed attack with razor-sharp diction",spatial:"dry slammed forward in-your-face mix",anchor:"Raw harsh guttural screamer",delivery_cue:"Ferocious dry staccato screamed attack locked to kick"}
 ]
};
const FALLBACK_CREATIVE_PRESETS=[
 {id:"atlanta-pocket-trap",version:1,category:"regional_accent",label:"Atlanta Deep Southern Pocket",description:"Low, unhurried Southern rap delivery with a laid-back groove and crisp end-of-line emphasis.",cast_type:"solo",single_singer_multi_mode:false,voices:[{id:"lead",label:"Deep Southern rapper",gender_hint:"male",register:"low male baritone",timbre:"warm chest resonance, slight grain",action:"single lead rap, natural thick Georgia Southern English drawl",cadence:"behind-beat drawl alternating with rolling triplets and clipped punchlines",delivery:"dry conversational emphasis, stretched endings, sparse same-voice ad-libs",spatial:"close dry lead, selective pitch correction, short ad-lib delay",anchor:"Deep Georgia drawl male rap",delivery_cue:"Drawled pocket, rolling triplets, clipped punchlines"}],music:{genre:"Dark Atlanta Southern trap, minor-key nocturnal mood",pulse:"140 BPM, 4/4, relaxed 70 BPM half-time pocket",players:"Detuned bells, muted piano, shadowy pad, sliding saturated 808s, short kicks, dry snare, sharp claps, skipping hats",performance:"Leave rhythmic space for the lead",arc:"Immediate entry, compact verses, memorable hook, clean hard ending",mix:"Centered deep sub, crisp drums, wide sparse atmosphere"},writing:["Anchor punchlines in a specific real-life detail with an unexpected double meaning.","Conversational phrasing, internal rhymes, and natural pauses let the groove breathe — standard spelling usually pronounces more cleanly in Suno than phonetic dialect spelling.","Keep the slang, perspective, and tone true to your own voice and story."],exclude:"duet, guest rapper, high tenor, falsetto, vocal chops, stutter effects, long outro, UK drill cadence, bright pop chorus, washed-out lead",suggested_controls:{style_influence:0.85,weirdness:0.4,variety:0},recommended_model:"v6.1",evidence_tier:"creator_preference",evidence:"creator-reported preference; not a controlled accent test",audio_proven:false},
 {id:"atlanta-melodic-trap",version:1,category:"regional_accent",label:"Atlanta Melodic Flow",description:"Warm, low rap verses with relaxed Southern drawl cues that open into a smooth, sung hook.",cast_type:"solo",single_singer_multi_mode:false,voices:[{id:"lead",label:"Deep Southern rapper",gender_hint:"male",register:"low male baritone",timbre:"warm chest resonance, slight grain",action:"single male melodic rap with natural thick Georgia drawl",cadence:"steady rolling pocket, continuous vowel transitions, long breath groups",delivery:"fluid conversational verses, sustained hook melody, same-voice ad-libs",spatial:"close dry lead, selective pitch correction, short ad-lib delay",anchor:"Deep Georgia drawl male rap",delivery_cue:"Connected melodic rap, steady rolling pocket, same voice"}],music:{genre:"Dark melodic Atlanta trap with minor-key alternative R&B undertones",pulse:"144 BPM, 4/4, 72 BPM half-time feel",players:"Deep pitched 808 slides, detuned bell motif, low pad, sparse syncopated kick, dry snare, restrained triplet hats",performance:"Keep vocal phrases flowing continuously over the beat",arc:"Brief intro, immediate hook, compact verses, short final hook, resolved ending",mix:"Huge centered sub, crisp transients, wide dark ambience"},writing:["Open, singable vowels and natural word stresses give melodic lines room to breathe.","Flowing phrases carry a sung hook more smoothly than rapid, choppy syllable repeats, especially when one voice leads both verse and chorus.","Pair specific story details and internal rhymes with an unexpected turn on the last line."],exclude:"duet, guest rapper, high tenor, falsetto, vocal chops, stutter effects, long outro, choppy stop-start delivery, bright pop, EDM drops",suggested_controls:{style_influence:0.8,variety:0},recommended_model:"v6.1",evidence_tier:"creator_preference",evidence:"creator-reported preference; not a controlled accent test",audio_proven:false}
];
function mergeClientExclusions(...lists){
 const out=[],seen=new Set();
 for(const raw of lists){
  if(typeof raw!=="string")continue;
  for(const part of raw.split(",")){const clean=part.trim();if(clean&&!seen.has(clean)){seen.add(clean);out.push(clean)}}
 }
 return out.join(", ")
}
function hasNonVocalStyleClauses(styleText){
 if(typeof styleText!=="string"||!styleText.trim())return false;
 const cleaned=styleText.replace(/(?:^|;)\s*Arrangement plan:[^;]*/gi,"");
 for(const raw of cleaned.split(";")){
  const part=raw.trim();if(!part)continue;
  const low=part.toLowerCase();
  if(low.startsWith("contrasting dual-vocal arrangement pairing ")||low==="clear speaker separation"||low==="distinct dual-vocal contrast"||(low.includes(" lead vocal with ")&&low.split(",").length>=4)||["distinct section-by-section vocal handoffs","back-and-forth vocal exchanges","interlocking call-and-response answers","octave-locked unison hooks","two-part harmony choruses"].some(px=>low.startsWith(px)))continue;
  return true
 }
 return false
}
function presetOptionLabel(p){
 if(p.id==="atlanta-pocket-trap")return p.label+" (rap)";
 if(p.id==="atlanta-melodic-trap")return p.label+" (melodic rap)";
 return p.label
}
function formatSuggestedSliders(controls){
 if(!controls||typeof controls!=="object")return "";
 const bits=[];
 if(typeof controls.style_influence==="number")bits.push("Style Influence ~"+Math.round(controls.style_influence*100)+"%");
 if(typeof controls.weirdness==="number")bits.push("Weirdness ~"+Math.round(controls.weirdness*100)+"%");
 return bits.length?"Optional sliders in Suno Custom mode: try "+bits.join(" · "):""
}
async function loadVocalState(id){
 const r=await request(API_SONGS_VOCAL+"?run_id="+encodeURIComponent(id));
 return r.json()
}
function parseClientLyricSections(text){
 if(typeof text!=="string"||!text.trim())return [];
 const secRe=/^\s*\[((?:intro|verse|pre[- ]?chorus|chorus|hook|post[- ]?chorus|bridge|build[- ]?up|build|pre[- ]?drop|drop|breakdown|strip[- ]?back|interlude|instrumental(?:\s+break)?|guitar\s+solo|solo|final\s+chorus|final\s+assault|outro)\b[^\]]*)\]\s*$/i;
 const brRe=/^\s*\[[^\[\]\r\n]+\]\s*$/;
 const lines=text.split(/\r?\n/);
 if(!lines.some(l=>secRe.test(l))){
  const stanzas=[];let cur=[];
  for(const raw of lines){const s=raw.trim();if(!s){if(cur.length){stanzas.push(cur);cur=[]}continue}if(!brRe.test(s))cur.push(s)}
  if(cur.length)stanzas.push(cur);
  return stanzas.map((ls,i)=>({index:i,label:"Verse "+(i+1),lineCount:ls.length}))
 }
 const out=[];let cur=null,pre=0;
 for(const raw of lines){
  const s=raw.trim();if(!s)continue;
  const m=secRe.exec(s);
  if(m){
   if(pre>0){out.push({index:out.length,label:"Intro",lineCount:pre});pre=0}
   const clean=m[1].split(":",1)[0].trim();
   cur={index:out.length,label:clean,lineCount:0};out.push(cur);continue
  }
  if(brRe.test(s))continue;
  if(!cur)pre++;else cur.lineCount++
 }
 if(pre>0)out.push({index:out.length,label:"Verse 1",lineCount:pre});
 return out.some(x=>x.lineCount>0)?out:[]
}
function defaultVocalSectionPlan(secIdx,verseOrd,label,castType,voices){
 if(voices.length===1)return {pattern:"solo_lead",primary_voice:voices[0].id,turn_lines:2};
 const v1=voices[0].id,v2=voices[1].id,low=label.toLowerCase();
 const isChorus=/chorus|hook|refrain/.test(low),isBridge=/bridge|breakdown|drop|outro|final/.test(low);
 if(castType==="rap_sung_contrast"){
  if(isChorus)return {pattern:"solo_lead",primary_voice:v2,turn_lines:2};
  if(isBridge)return {pattern:"call_and_response",primary_voice:v1,secondary_voice:v2,turn_lines:2};
  return {pattern:"solo_lead",primary_voice:v1,turn_lines:2}
 }
 if(castType==="clean_harsh_contrast"){
  if(/breakdown|drop/.test(low))return {pattern:"solo_lead",primary_voice:v2,turn_lines:2};
  if(isChorus)return {pattern:"call_and_response",primary_voice:v1,secondary_voice:v2,turn_lines:2};
  return {pattern:"section_handoff",primary_voice:verseOrd%2===0?v1:v2,turn_lines:2}
 }
 if(isChorus)return {pattern:"harmony",primary_voice:v1,secondary_voice:v2,turn_lines:2};
 if(isBridge)return {pattern:"line_by_line_exchange",primary_voice:v1,secondary_voice:v2,turn_lines:2};
 return {pattern:"section_handoff",primary_voice:verseOrd%2===0?v1:v2,turn_lines:2}
}
function renderVocalFields(parent,fields){
 for(const [label,key,copyLabel] of [["Lyrics (with vocal cues)","lyrics","Copy lyrics"],["Style","style","Copy style"],["Exclude","exclude","Copy exclude"]]){
  const wrap=el("div","","breakdown-field"),preview=el("textarea");
  preview.readOnly=true;preview.rows=key==="lyrics"?7:3;preview.value=fields[key]||"";preview.setAttribute("aria-label",label);
  add(wrap,el("h3",label),preview,btn(copyLabel,()=>copy(fields[key]||"",label+" copied"),"small"));
  parent.append(wrap)
 }
}
function renderVocalChecks(parent,checks,isMulti){
 const row=el("div","","chip-row");
 for(const [ok,label] of [
  [checks?.lyrics_preserved,"Every lyric word preserved"],
  [checks?.production_cues_preserved,"Production cues in place"],
  [checks?.separate_line_cues,"Vocal cues bracketed on own lines"],
  [checks?.no_sung_stage_directions,"No unbracketed stage notes"],
  [isMulti?checks?.voice_contrast_ready:checks?.within_suno_limits,isMulti?"Distinct voice descriptions":"Within Suno limits"]
 ]){if(ok)row.append(chip(label,true))}
 parent.append(row)
}
function vocalDirector(lyricsInput,refreshLyricsStats){
 const isInstrumental=run?.manifest?.mode==="instrumental";
 const p=panel("Vocal & duet director","Assign solo or duet voices to each lyric section, keep every word and production cue in place, and get prompts ready to paste into Suno.");
 p.classList.add("vocal-tool");
 const seed=vocalInfo?.active_take||vocalInfo?.saved_package;
 const artImg=artImage(seed&&seed.cast_type!=="solo"&&!seed.single_singer_multi_mode?"duet-tool.webp":"vocal-tool.webp","vocal-tool-art",132,99,false);
 p.prepend(artImg);
 if(isInstrumental){
  const guard=el("div","","breakdown-card");
  add(guard,el("p","This song is an instrumental breakdown project where vocals stay excluded. Use the Breakdown builder on Style, or create a new lyric song to arrange vocals.","hint"),link("Breakdown builder","#song/"+run.run_id+"/style","secondary"));
  p.append(guard);return p
 }
 const presets=()=>vocalInfo?.cast_presets||FALLBACK_CAST_PRESETS;
 const catalogPresets=()=>Array.isArray(vocalInfo?.creative_presets)&&vocalInfo.creative_presets.length?vocalInfo.creative_presets:FALLBACK_CREATIVE_PRESETS;
 const findCatalogPreset=id=>catalogPresets().find(x=>x.id===id)||null;
 const clonePresets=key=>(presets()[key]||FALLBACK_CAST_PRESETS[key]||FALLBACK_CAST_PRESETS.solo).map(v=>({...v}));
 const voiceDrafts={};
 if(seed?.cast_type&&Array.isArray(seed.voices)&&seed.voices.length){
  voiceDrafts[seed.cast_type]=seed.voices.map(v=>({...v}))
 }

 let activePresetMeta=seed?.preset?{...seed.preset,suggested_controls:{...(seed.preset.suggested_controls||{})}}:null;
 let activePresetCastType=activePresetMeta?(seed?.cast_type||findCatalogPreset(activePresetMeta.id)?.cast_type||"solo"):null;
 const presetOptions=[["","None — custom vocal setup"],...catalogPresets().map(cp=>[cp.id,presetOptionLabel(cp)])];
 if(activePresetMeta&&!presetOptions.some(([v])=>v===activePresetMeta.id)){
  presetOptions.push([activePresetMeta.id,activePresetMeta.label])
 }
 const [prb,presetSel]=selectField("Voice & sound preset (optional)",presetOptions,activePresetMeta?.id||"");

 const initialCatPreset=activePresetMeta?findCatalogPreset(activePresetMeta.id):null;
 let musicDraft=seed?.musical_style?{...seed.musical_style}:initialCatPreset?{...initialCatPreset.music}:null;
 let presetExcludeDraft=activePresetMeta?(seed?.fields?.exclude||mergeClientExclusions(project.exclude||"",initialCatPreset?.exclude||"")):"";
 const styleFromSavedPreset=Boolean(seed?.musical_style&&typeof seed?.fields?.style==="string"&&(project.style||"")===seed.fields.style);
 let keepExistingStyle=hasNonVocalStyleClauses(project.style||"")&&!styleFromSavedPreset;
 let userPickedModel=Boolean(seed?.model);

 const [cb,cast]=selectField("Vocal setup",Object.entries(VOCAL_CAST_LABELS),seed?.cast_type||"solo");
 const [singleRow,singleBox]=checkOption("One singer performs both clean and harsh parts");
 singleBox.checked=Boolean(seed?.single_singer_multi_mode);
 singleRow.hidden=cast.value!=="clean_harsh_contrast";
 const [mb,model]=selectField("Suno model",[["v6.1","Suno v6.1"],["v6.1-wild","Suno v6.1 Wild"],["v6","Suno v6"],["v6-wild","Suno v6 Wild"]],seed?.model||"v6.1");

 let sectionPlans=new Map();
 if(seed?.sections){
  for(const s of seed.sections){
   sectionPlans.set(s.section_index+":"+s.section_label.toLowerCase(),{pattern:s.pattern,primary_voice:s.primary_voice,secondary_voice:s.secondary_voice||null,turn_lines:s.turn_lines||2})
  }
 }
 let previewData=null,requestSeq=0;
 const epoch=viewEpoch,presetInfoHost=el("div","","stack"),voicesHost=el("div","","stack"),presetMusicHost=el("div","","stack"),writingTipsHost=el("div","","stack"),sectionsHost=el("div","","vocal-sections"),previewHost=el("div","","stack"),output=el("div","","stack");

 function currentVoices(){
  if(!voiceDrafts[cast.value])voiceDrafts[cast.value]=clonePresets(cast.value);
  return voiceDrafts[cast.value]
 }
 function applyCatalogPresetToDraft(cp){
  activePresetMeta={id:cp.id,version:cp.version,category:cp.category,label:cp.label,suggested_controls:{...(cp.suggested_controls||{})}};
  activePresetCastType=cp.cast_type;
  cast.value=cp.cast_type;
  singleBox.checked=Boolean(cp.single_singer_multi_mode);
  voiceDrafts[cp.cast_type]=(cp.voices||[cp.voice]).map(v=>({...v}));
  musicDraft={...cp.music};
  presetExcludeDraft=mergeClientExclusions(project.exclude||"",cp.exclude||"");
  keepExistingStyle=hasNonVocalStyleClauses(project.style||"");
  if(!userPickedModel&&cp.recommended_model)model.value=cp.recommended_model;
  sectionPlans=new Map()
 }
 function updateArt(){
  const single=cast.value==="solo"||(cast.value==="clean_harsh_contrast"&&singleBox.checked);
  const target="/studio-art/"+(single?"vocal-tool.webp":"duet-tool.webp");
  if(!artImg.src.endsWith(target))artImg.src=target;
  singleRow.hidden=cast.value!=="clean_harsh_contrast";
  if(cast.value!=="clean_harsh_contrast")singleBox.checked=false
 }
 function clearPreview(){previewData=null;previewHost.replaceChildren()}

 function renderPresetDetails(){
  presetInfoHost.replaceChildren();
  presetMusicHost.replaceChildren();
  writingTipsHost.replaceChildren();
  if(!activePresetMeta)return;
  const catMatch=findCatalogPreset(activePresetMeta.id);
  const desc=catMatch?.description||"Editable voice and backing prompt settings.";
  const controls=activePresetMeta.suggested_controls||catMatch?.suggested_controls||{};
  const info=el("div","","vocal-preset-note");
  add(info,el("p",desc,"result-text"),el("p","Editable text prompts only — presets guide vocal style, not an exact accent or voice. Delivery varies in Suno, so compare both clips Suno generates.","hint"));
  const sliderHint=formatSuggestedSliders(controls);
  if(sliderHint)info.append(el("p",sliderHint,"hint"));
  if(catMatch&&typeof activePresetMeta.version==="number"&&catMatch.version>activePresetMeta.version){
   add(info,el("p","Using the preset settings saved with this song. Refreshing updates the preset's voice and sound fields here without changing your lyrics.","hint"),btn("Refresh preset settings",()=>{
    applyCatalogPresetToDraft(catMatch);
    updateArt();clearPreview();renderPresetDetails();renderVoices();renderSections();
    notice("Preset voice and sound settings refreshed. Your lyrics are unchanged.")
   },"small"))
  }
  presetInfoHost.append(info);

  if(musicDraft){
   const hasSongStyle=hasNonVocalStyleClauses(project.style||"");
   const mCard=el("details","","vocal-voice-card"),mSum=el("summary"),mLeft=el("span","Backing sound & exclusions"),mRight=el("span",(hasSongStyle&&keepExistingStyle?"Keeping song style · Edit":"Using preset sound · Edit"));
   add(mSum,mLeft,mRight);
   const mBody=el("div","","vocal-voice-body");
   const musicInputs=[];
   if(hasSongStyle){
    const [keepRow,keepBox]=checkOption("Keep my song's current Style text (add voice cues and exclusions only — uncheck to use preset backing sound below)");
    keepBox.checked=keepExistingStyle;
    keepBox.addEventListener("change",()=>{
     keepExistingStyle=keepBox.checked;
     mRight.textContent=keepExistingStyle?"Keeping song style · Edit":"Using preset sound · Edit";
     for(const inp of musicInputs)inp.disabled=keepExistingStyle;
     clearPreview()
    });
    mBody.append(keepRow)
   }
   const musicFields=[
    ["Genre & mood","genre",220],
    ["Tempo & groove","pulse",180],
    ["Instruments","players",260],
    ["Voice & music interaction","performance",160],
    ["Section build & dynamics","arc",220],
    ["Mix & space","mix",220]
   ];
   for(const [lbl,key,max] of musicFields){
    const [fb,inp]=field(lbl,musicDraft[key]||"",{max});
    inp.disabled=hasSongStyle&&keepExistingStyle;
    inp.addEventListener("input",()=>{musicDraft[key]=inp.value;clearPreview()});
    musicInputs.push(inp);
    mBody.append(fb)
   }
   const [exb,exInp]=field("Sounds to exclude (added to Exclude)",presetExcludeDraft,{rows:2,max:600});
   exInp.addEventListener("input",()=>{presetExcludeDraft=exInp.value;clearPreview()});
   mBody.append(exb);
   mCard.append(mSum,mBody);
   presetMusicHost.append(mCard)
  }

  const tips=catMatch?.writing||[];
  if(tips.length){
   const wCard=el("details","","vocal-voice-card"),wSum=el("summary");
   add(wSum,el("span","Lyric ideas for this style (optional)"),el("span","View ideas"));
   const wBody=el("div","","vocal-voice-body"),ul=el("ul","","vocal-writing-list");
   for(const tip of tips)ul.append(el("li",tip));
   add(wBody,el("p","Your lyrics are never edited automatically — borrow any of these ideas while writing, or skip them completely.","hint"),ul,btn("Add ideas to Reference notes",()=>{
    const header=activePresetMeta.label+" — lyric ideas:";
    const block=header+"\n"+tips.map(t=>"- "+t).join("\n");
    const existing=(project.reference_notes||"").trim();
    if(existing.includes(block)){notice("These lyric ideas are already in Reference notes.");return}
    const combined=existing?existing+"\n\n"+block:block;
    if(combined.length>16000)throw Error("Reference notes are full. Shorten them before adding more.");
    setField("reference_notes",combined);
    notice("Lyric ideas added to Reference notes. Save the song to keep them.")
   },"small"));
   wCard.append(wSum,wBody);
   writingTipsHost.append(wCard)
  }
 }

 function renderVoices(){
  voicesHost.replaceChildren();
  const voices=currentVoices();
  voices.forEach((v,idx)=>{
   const card=el("details","","vocal-voice-card"),sum=el("summary"),titleSpan=el("span",(voices.length===1?"Lead voice · ":"Voice "+(idx+1)+" · ")+v.label);
   add(sum,titleSpan,el("span","Edit voice details"));
   const body=el("div","","vocal-voice-body");
   const fieldsSpec=[
    ["Voice name","label",80],
    ["Bracketed vocal tag","anchor",90],
    ["Delivery tag","delivery_cue",110],
    ["Range & register","register",140],
    ["Tone & grit","timbre",180],
    ["Vocal style","action",140],
    ["Rhythm & phrasing","cadence",180],
    ["Intensity & attack","delivery",180],
    ["Mic & room feel","spatial",140]
   ];
   const [gb,gSel]=selectField("Gender setting",[["unspecified","Not specified"],["male","Male"],["female","Female"]],v.gender_hint||"unspecified");
   gSel.addEventListener("change",()=>{v.gender_hint=gSel.value;clearPreview()});
   for(const [lbl,key,max] of fieldsSpec){
    const [fb,inp]=field(lbl,v[key]||"",{max});
    inp.addEventListener("input",()=>{
     v[key]=inp.value;
     if(key==="label"){
      titleSpan.textContent=(voices.length===1?"Lead voice · ":"Voice "+(idx+1)+" · ")+(v.label.trim()||"Untitled voice");
      renderSections()
     }
     clearPreview()
    });
    body.append(fb)
   }
   body.insertBefore(gb,body.children[3]);
   card.append(sum,body);voicesHost.append(card)
  });
  voicesHost.append(btn("Reset voice defaults",()=>{
   const catMatch=activePresetMeta?findCatalogPreset(activePresetMeta.id):null;
   if(catMatch&&catMatch.cast_type===cast.value){
    voiceDrafts[cast.value]=(catMatch.voices||[catMatch.voice]).map(v=>({...v}));
    musicDraft={...catMatch.music};
    presetExcludeDraft=mergeClientExclusions(project.exclude||"",catMatch.exclude||"");
    renderPresetDetails()
   }else{
    voiceDrafts[cast.value]=clonePresets(cast.value)
   }
   clearPreview();renderVoices();renderSections();notice("Voice traits reset to preset defaults.")
  },"small"))
 }

 let lastSectionsSig="";
 function getActiveAssignments(){
  const secs=parseClientLyricSections(lyricsInput.value),voices=currentVoices(),validIds=new Set(voices.map(v=>v.id));
  let verseOrd=0;
  return secs.map(sec=>{
   const key=sec.index+":"+sec.label.toLowerCase(),byName=[...sectionPlans.entries()].find(([k])=>k.endsWith(":"+sec.label.toLowerCase()))?.[1];
   const fallback=defaultVocalSectionPlan(sec.index,verseOrd,sec.label,cast.value,voices);
   if(/verse/i.test(sec.label))verseOrd++;
   if(sec.lineCount===0)return {sec,plan:null};
   let plan=sectionPlans.get(key)||byName||fallback;
   let pattern=voices.length===1?"solo_lead":(plan.pattern||fallback.pattern);
   let primary=validIds.has(plan.primary_voice)?plan.primary_voice:fallback.primary_voice;
   let secondary=voices.length>1?(voices.find(v=>v.id!==primary)?.id||null):null;
   const resolved={pattern,primary_voice:primary,secondary_voice:secondary,turn_lines:[1,2,4].includes(Number(plan.turn_lines))?Number(plan.turn_lines):2};
   sectionPlans.set(key,resolved);
   return {sec,plan:resolved}
  })
 }

 function collectSectionPayload(){
  return getActiveAssignments().filter(x=>x.plan!==null).map(({sec,plan})=>{
   const multiPattern=["line_by_line_exchange","call_and_response","unison","harmony"].includes(plan.pattern);
   const item={section_index:sec.index,pattern:plan.pattern,primary_voice:plan.primary_voice};
   if(multiPattern&&plan.secondary_voice)item.secondary_voice=plan.secondary_voice;
   if(plan.pattern==="line_by_line_exchange")item.turn_lines=plan.turn_lines;
   return item
  })
 }

 function renderSections(){
  sectionsHost.replaceChildren();
  const rows=getActiveAssignments(),voices=currentVoices();
  lastSectionsSig=JSON.stringify(rows.map(r=>[r.sec.index,r.sec.label,r.sec.lineCount]));
  if(!rows.length){
   sectionsHost.append(el("p","Write or paste your lyrics on the left to assign voices to each section.","hint"));
   return
  }
  sectionsHost.append(el("h3","Section vocal plan"));
  for(const {sec,plan} of rows){
   const box=el("div","","vocal-section-card"),head=el("div","","vocal-section-head");
   add(head,el("strong",sec.label),el("span",sec.lineCount===0?"Instrumental":sec.lineCount+(sec.lineCount===1?" line":" lines")));
   box.append(head);
   if(!plan){
    box.append(el("p","Instrumental section — keeps production cues in place with no vocal cue added.","hint"));
    sectionsHost.append(box);continue
   }
   const key=sec.index+":"+sec.label.toLowerCase();
   const patternOpts=voices.length===1?[["solo_lead",VOCAL_PATTERN_LABELS.solo_lead]]:[
    ["section_handoff",VOCAL_PATTERN_LABELS.section_handoff],
    ["line_by_line_exchange",VOCAL_PATTERN_LABELS.line_by_line_exchange],
    ["call_and_response",VOCAL_PATTERN_LABELS.call_and_response],
    ["unison",VOCAL_PATTERN_LABELS.unison],
    ["harmony",VOCAL_PATTERN_LABELS.harmony],
    ["solo_lead",VOCAL_PATTERN_LABELS.solo_lead]
   ];
   const [pb,pSel]=selectField("Performance",patternOpts,plan.pattern);
   pb.querySelector("select").setAttribute("aria-label",sec.label+" performance");
   const voiceRoleLabel=plan.pattern==="harmony"?"Lead singer":["line_by_line_exchange","call_and_response","unison"].includes(plan.pattern)?"Starts first":"Singer";
   const voiceOpts=voices.map((v,i)=>[v.id,(voices.length===1?"Lead: ":"Voice "+(i+1)+": ")+(v.label.trim()||"Voice "+(i+1))]);
   const [vb,vSel]=selectField(voiceRoleLabel,voiceOpts,plan.primary_voice);
   vb.querySelector("select").setAttribute("aria-label",sec.label+" singer");
   box.append(pb,vb);
   if(voices.length>1&&["line_by_line_exchange","call_and_response","unison","harmony"].includes(plan.pattern)){
    const partner=voices.find(v=>v.id!==plan.primary_voice);
    if(partner)box.append(el("p",(plan.pattern==="harmony"?"Harmony voice: ":"Second voice: ")+(partner.label.trim()||"Voice 2"),"hint"));
    if(plan.pattern==="line_by_line_exchange"){
     const [tb,tSel]=selectField("Lines per turn",[["1","1 line each"],["2","2 lines each"],["4","4 lines each"]],String(plan.turn_lines||2));
     tb.querySelector("select").setAttribute("aria-label",sec.label+" lines per turn");
     tSel.addEventListener("change",()=>{plan.turn_lines=Number(tSel.value);sectionPlans.set(key,plan);clearPreview()});
     box.append(tb)
    }
   }
   pSel.addEventListener("change",()=>{plan.pattern=pSel.value;sectionPlans.set(key,plan);clearPreview();renderSections()});
   vSel.addEventListener("change",()=>{plan.primary_voice=vSel.value;plan.secondary_voice=voices.find(v=>v.id!==vSel.value)?.id||null;sectionPlans.set(key,plan);clearPreview();renderSections()});
   sectionsHost.append(box)
  }
 }

 function renderPreviewCard(){
  previewHost.replaceChildren();
  if(!previewData)return;
  const card=el("div","","breakdown-card"),badges=el("div","","chip-row");
  add(badges,chip("Preview (not saved yet)"),...(previewData.preset?.label?[chip(previewData.preset.label)]:[]),chip(VOCAL_CAST_LABELS[previewData.cast_type]||"Vocal setup"),chip("Suno "+previewData.model));
  card.append(badges);
  renderVocalChecks(card,previewData.checks,previewData.voices.length>1&&!previewData.single_singer_multi_mode);
  for(const w of previewData.warnings||[])card.append(el("p",w,"hint"));
  renderVocalFields(card,previewData.fields);
  card.append(el("p","Preview only — click Build vocal plan & prompts below when you are ready to review, approve, and save this vocal setup.","hint"));
  previewHost.append(card)
 }

 async function syncRunAndState(nextState){
  const id=run.run_id;
  const freshRun=await call("resume_song",{run_id:id});
  if(epoch!==viewEpoch||run?.run_id!==id)return;
  run=freshRun;
  vocalInfo=nextState||await loadVocalState(id);
  renderManagedState()
 }

 function renderSectionSummary(parent,take){
  const bars=el("div","","breakdown-bars"),byId=new Map((take.voices||[]).map(v=>[v.id,v.label]));
  for(const s of take.sections||[]){
   const row=el("div","","breakdown-bar"),lead=byId.get(s.primary_voice)||"Voice 1",partner=s.secondary_voice?byId.get(s.secondary_voice):null;
   const who=partner&&["line_by_line_exchange","call_and_response","unison","harmony"].includes(s.pattern)?lead+" + "+partner:lead;
   add(row,el("strong",s.section_label),el("span",who+" · "+(VOCAL_PATTERN_LABELS[s.pattern]||s.pattern)));
   bars.append(row)
  }
  parent.append(bars)
 }

 function renderManagedState(){
  output.replaceChildren();
  const state=vocalInfo;
  if(!state)return;
  if(!state.methods_current){
   const box=el("div","","breakdown-card");
   add(box,chip("Update available"),el("h3","Updated vocal methods available"),el("p","Update this song to build new vocal versions while keeping every earlier version in History.","hint"),btn("Update song methods",async()=>{
    if(dirty)throw Error("Save your current edits before updating song methods.");
    const next=await (await request(API_SONGS_VOCAL,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"refresh",run_id:run.run_id,expected_knowledge_sha256:state.knowledge_sha256})})).json();
    await syncRunAndState(next);notice("Song methods updated. Earlier versions remain in History.")
   },"secondary"));
   output.append(box)
  }
  if(dirty&&state.saved_package){
   const box=el("div","","breakdown-card");
   add(box,chip("Unsaved edits"),el("p","You edited this song after saving your vocal prompts. Save your manual edits, or build and approve a fresh vocal plan for verified Suno fields.","hint"));
   output.append(box)
  }else if(state.draft_status==="draft_edited"){
   const box=el("div","","breakdown-card");
   add(box,chip("Edited after approval"),el("p","Your manual edits are saved in this song, and your earlier approved vocal version stays in History. Build and approve a new vocal plan whenever you want a fresh Suno set.","hint"));
   output.append(box)
  }

  const take=state.active_take;
  if(!take){
   output.append(el("p","Choose solo or duet voices, assign your sections above, and click Build vocal plan & prompts. Your current draft stays safe in History.","hint"));
   return
  }

  const card=el("div","","breakdown-card"),badges=el("div","","chip-row");
  const stageLabels={needs_review:["Step 1 · Review",false],ready_to_approve:["Step 2 · Approve",false],approved_unsaved:["Step 3 · Save to song",false],suno_ready:["Ready to paste into Suno",true],needs_new_take:["Set aside",false],stale:["Out of date",false],draft_edited:["Edited after approval",false],invalid:["Check failed",false]};
  const [badgeText,badgeDone]=stageLabels[take.stage]||["Draft",false];
  add(badges,chip(badgeText,badgeDone),chip("Version "+take.take_number),...(take.preset?.label?[chip(take.preset.label)]:[]),chip(VOCAL_CAST_LABELS[take.cast_type]||"Vocal setup"));
  add(card,badges,el("p",(take.preset?.label?take.preset.label+" · ":"")+(VOCAL_CAST_LABELS[take.cast_type]||"Vocal arrangement")+(take.single_singer_multi_mode?" (one singer across both styles)":"")+" · "+(take.sections?.length||0)+" sections · Suno "+take.model,"result-text"));
  renderSectionSummary(card,take);
  renderVocalChecks(card,take.checks,(take.voices?.length||1)>1&&!take.single_singer_multi_mode);
  for(const w of take.warnings||[])card.append(el("p",w,"hint"));

  if(take.stage==="needs_review"){
   add(card,el("h3","Review vocal plan & prompts"),el("p","Check the section voice cues, lyrics, style, and exclusions below before approving.","hint"));
   renderVocalFields(card,take.fields);
   const actions=el("div","","actions");
   add(actions,btn("Looks good",async()=>{
    if(dirty)throw Error("Save your unsaved edits first, or build a fresh vocal plan.");
    const next=await (await request(API_SONGS_VOCAL,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"review",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,decision:"keep"})})).json();
    await syncRunAndState(next);notice("Vocal plan checked. Approve it for Suno when ready.")
   },"primary"),btn("Adjust vocal plan",async()=>{
    const next=await (await request(API_SONGS_VOCAL,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"review",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,decision:"revise"})})).json();
    await syncRunAndState(next);notice("Set aside in History. Adjust your voices or section plan above and build a new version.")
   },"secondary"));
   card.append(actions)
  }else if(take.stage==="ready_to_approve"){
   add(card,el("h3","Confirm vocal prompt check"));
   renderVocalFields(card,take.fields);
   const [checkRow,approveBox]=checkOption("Voice cues, lyrics, style, and exclusions look right.");
   const approveBtn=btn("Approve for Suno",async()=>{
    if(!approveBox.checked)throw Error("Check the confirmation box before approving.");
    if(dirty)throw Error("Save your unsaved edits first, or build a fresh vocal plan.");
    const next=await (await request(API_SONGS_VOCAL,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"approve",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,approved:true})})).json();
    await syncRunAndState(next);notice("Approved. Save it to your song to get your final Suno prompts.")
   },"primary");
   approveBtn.disabled=true;
   approveBox.addEventListener("change",()=>{approveBtn.disabled=!approveBox.checked});
   add(card,checkRow,approveBtn)
  }else if(take.stage==="approved_unsaved"){
   add(card,el("h3","Save & get Suno prompts"),el("p","Saving updates your song with these vocal cues while keeping your earlier version in History and preserving your musical style and arrangement plan.","hint"));
   renderVocalFields(card,take.fields);
   const saveHandoffBtn=btn("Save & get Suno prompts",async()=>{
    if(dirty)throw Error("You edited this song after approving the vocal plan. Save your edits first, then build a fresh vocal plan.");
    const r=await (await request(API_SONGS_VOCAL,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"handoff",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,request_id:randomHex16(),expected_revision:project.revision})})).json();
    project=r.working_copy;dirty=false;pendingSave=null;
    lyricsInput.value=project.lyrics;
    refreshLyricsStats();
    const st=$("save-state");if(st){st.textContent="Saved";st.className="save-state saved"}
    await syncRunAndState(r.state);
    notice("Vocal prompts saved. Paste each field into Suno Custom mode.")
   },"primary");
   card.append(saveHandoffBtn)
  }else if(take.stage==="suno_ready"&&!dirty){
   add(card,el("h3","Ready to paste into Suno"));
   const opts=take.provider_options||{model:take.model,single_voice_id_allowed:take.cast_type==="solo"||take.single_singer_multi_mode,vocal_gender:null};
   const settings=el("div","","chip-row");
   add(settings,chip("Suno Custom mode"),chip("Model: "+opts.model),chip(opts.vocal_gender?"Vocal Gender: "+opts.vocal_gender:!opts.single_voice_id_allowed?"Multi-voice: leave Vocal Gender unselected":"Single vocalist"));
   add(card,settings,el("p","Text prompts only — Suno generates the audio. Open Suno Custom mode, choose your model, leave Vocal Gender unselected for multi-voice songs (and skip single-voice Personas), and paste each field one by one below. Suno can still swap or blend voices, so compare both clips Suno generates.","hint"));
   const takeSliderHint=formatSuggestedSliders(take.preset?.suggested_controls);
   if(takeSliderHint)card.append(el("p",takeSliderHint,"hint"));
   renderVocalFields(card,take.fields);
   const bottomActions=el("div","","actions"),suno=link("Open Suno","https://suno.com/create","secondary");
   suno.target="_blank";suno.rel="noopener noreferrer";
   add(bottomActions,btn("Copy combined text (for notes)",()=>copy("Lyrics\n"+take.fields.lyrics+"\n\nStyle\n"+take.fields.style+"\n\nExclude\n"+take.fields.exclude,"Combined notes copied"),"secondary"),suno);
   card.append(bottomActions)
  }else if(take.stage==="needs_new_take"){
   add(card,el("p","Set aside in History. Adjust your vocal setup, voice details, or section assignments above and build a new vocal plan.","hint"))
  }else if(take.stage==="stale"||take.stage==="draft_edited"){
   add(card,el("p","This vocal plan was created before your latest song changes and stays in History. Build a fresh vocal plan & prompts above to approve an updated set for Suno.","hint"));
   renderVocalFields(card,take.fields)
  }
  output.append(card);

  if(state.saved_package&&state.saved_package.candidate_id!==take.candidate_id&&!dirty){
   const kept=el("div","","breakdown-card");
   add(kept,chip("Saved in song",true),el("p","Your song still keeps its approved "+(VOCAL_CAST_LABELS[state.saved_package.cast_type]||"vocal")+" prompts until you approve and save a new version.","hint"));
   output.append(kept)
  }
 }

 function presetRequestExtras(){
  if(!activePresetMeta)return {};
  const hasSongStyle=hasNonVocalStyleClauses(project.style||"");
  const extras={
   preset_selection:activePresetMeta,
   preserve_existing_style:Boolean(hasSongStyle&&keepExistingStyle)
  };
  if(musicDraft)extras.musical_style={...musicDraft};
  return extras
 }
 function effectiveExclude(){
  return activePresetMeta?(presetExcludeDraft||""):(project.exclude||"")
 }

 const previewBtn=btn("Preview fields",async()=>{
  if(!lyricsInput.value.trim())throw Error("Write or paste your lyrics first before previewing vocal prompts.");
  const id=++requestSeq,target=project;
  previewHost.replaceChildren(el("p","Building vocal preview…","hint"));
  try{
   const resp=await request(API_SONGS_VOCAL,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"preview",run_id:run.run_id,title:project.title.trim()||"Untitled song",lyrics:lyricsInput.value,cast_type:cast.value,voices:currentVoices(),section_assignments:collectSectionPayload(),existing_style:project.style||"",exclude:effectiveExclude(),model:model.value,single_singer_multi_mode:Boolean(cast.value==="clean_harsh_contrast"&&singleBox.checked),...presetRequestExtras()})});
   const data=await resp.json();
   if(epoch!==viewEpoch||id!==requestSeq||project!==target)return;
   previewData=data.preview;renderPreviewCard()
  }catch(e){if(epoch===viewEpoch&&id===requestSeq)previewHost.replaceChildren();throw e}
 },"secondary");

 const buildBtn=btn("Build vocal plan & prompts",async()=>{
  if(!lyricsInput.value.trim())throw Error("Write or paste your lyrics first before building a vocal plan.");
  if(saving)throw Error("A save is already running. Try again in a moment.");
  if(dirty)await save();
  if(dirty)throw Error("Save your current edits before building a vocal plan.");
  const id=++requestSeq;
  const resp=await request(API_SONGS_VOCAL,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"take",run_id:run.run_id,title:project.title.trim()||"Untitled song",cast_type:cast.value,voices:currentVoices(),section_assignments:collectSectionPayload(),exclude:effectiveExclude(),model:model.value,single_singer_multi_mode:Boolean(cast.value==="clean_harsh_contrast"&&singleBox.checked),expected_revision:project.revision,...presetRequestExtras()})});
  const next=await resp.json();
  if(epoch!==viewEpoch||id!==requestSeq)return;
  clearPreview();
  await syncRunAndState(next);
  notice("Vocal plan and prompts built. Review them below.")
 },"primary");

 presetSel.addEventListener("change",()=>{
  const chosenId=presetSel.value;
  if(!chosenId){
   activePresetMeta=null;activePresetCastType=null;musicDraft=null;presetExcludeDraft="";
   voiceDrafts[cast.value]=clonePresets(cast.value);
   sectionPlans=new Map();
  }else{
   const cp=findCatalogPreset(chosenId);
   if(cp)applyCatalogPresetToDraft(cp)
  }
  updateArt();clearPreview();renderPresetDetails();renderVoices();renderSections()
 });
 cast.addEventListener("change",()=>{
  if(activePresetMeta&&cast.value!==activePresetCastType){
   presetSel.value="";activePresetMeta=null;activePresetCastType=null;musicDraft=null;presetExcludeDraft="";
   renderPresetDetails()
  }
  sectionPlans=new Map();updateArt();clearPreview();renderVoices();renderSections()
 });
 singleBox.addEventListener("change",()=>{updateArt();clearPreview()});
 model.addEventListener("change",()=>{userPickedModel=true;clearPreview()});
 lyricsInput.addEventListener("input",()=>{
  clearPreview();
  const nextRows=parseClientLyricSections(lyricsInput.value),sig=JSON.stringify(nextRows.map(r=>[r.index,r.label,r.lineCount]));
  if(sig!==lastSectionsSig)renderSections();
  renderManagedState()
 });
 window.addEventListener("studio-vocal-updated",()=>{if(epoch===viewEpoch&&output.isConnected)renderManagedState()});

 const buildActions=el("div","","actions");
 add(buildActions,buildBtn,previewBtn);
 updateArt();renderPresetDetails();renderVoices();renderSections();renderManagedState();
 add(p,prb,presetInfoHost,cb,singleRow,mb,voicesHost,presetMusicHost,writingTipsHost,sectionsHost,buildActions,previewHost,output);
 return p
}
function lyrics(){const layout=el("div","","split"),p=panel("Write your lyrics","Start a verse, shape a hook, or refine a line.");const [b,input]=field("Your lyrics",project.lyrics,{rows:18,max:50000,cls:"editor",placeholder:"Start with a line, a verse, or a chorus…"});const bar=el("div","","toolbar");for(const s of ["Verse","Chorus","Bridge","Breakdown","Outro"])bar.append(btn("+ "+s,()=>insertAt(input,"\n["+s+"]\n"),"small"));bar.append(btn("+ Vocal cue",()=>insertAt(input,"\n[Vocal: ]\n[Vocal Delivery: ]\n"),"small"));p.append(bar,b);const stat=el("p","","editor-stats"),outline=el("div","","section-outline");outline.setAttribute("aria-label","Song sections");function update(){const lines=input.value.split("\n"),words=lines.map(x=>x.replace(/\[[^\]]*\]/g,"").trim()).filter(Boolean);const sections=[];let at=0;for(const line of lines){const m=/^\s*\[((?:intro|verse|pre-chorus|chorus|hook|bridge|breakdown|interlude|solo|outro)\b[^\]]*)\]/i.exec(line);if(m)sections.push([m[1],at,line.length]);at+=line.length+1}stat.textContent=words.join(" ").split(/\s+/).filter(Boolean).length+" words · "+words.length+" lyric lines · "+sections.length+" sections";outline.replaceChildren();for(const [label,start,length] of sections)outline.append(btn(label,()=>{input.focus();input.setSelectionRange(start,start+length)},"small"));outline.hidden=!sections.length}input.addEventListener("input",()=>{setField("lyrics",input.value);update()});update();p.insertBefore(outline,b);p.insertBefore(stat,b);add(p,btn("Copy lyrics",()=>copy(input.value,"Lyrics copied"),"quiet"));const side=el("div","","stack");add(side,vocalDirector(input,update),lyricWorkbench(input),collaboration("lyrics",input));add(layout,p,side);$("page").append(layout)}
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
 const r=await request(API_SONGS_BREAKDOWN+"?run_id="+encodeURIComponent(id));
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
 p.classList.add("breakdown-tool");p.prepend(artImage("breakdown-tool.webp","breakdown-tool-art",132,99,false));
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
    const next=await (await request(API_SONGS_BREAKDOWN,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"refresh",run_id:run.run_id,expected_knowledge_sha256:state.knowledge_sha256})})).json();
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
    const next=await (await request(API_SONGS_BREAKDOWN,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"review",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,decision:"keep"})})).json();
    await syncRunAndState(next);notice("Breakdown checked. Approve it for Suno when ready.")
   },"primary"),btn("Try another",async()=>{
    const next=await (await request(API_SONGS_BREAKDOWN,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"review",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,decision:"revise"})})).json();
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
    const next=await (await request(API_SONGS_BREAKDOWN,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"approve",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,approved:true})})).json();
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
    const r=await (await request(API_SONGS_BREAKDOWN,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"handoff",run_id:run.run_id,candidate_id:take.candidate_id,package_sha256:take.package_sha256,request_id:randomHex16(),expected_revision:project.revision,replace_existing:Boolean(replaceBox?.checked)})})).json();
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
  const next=await (await request(API_SONGS_BREAKDOWN,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"take",run_id:run.run_id,title:project.title.trim()||"Untitled breakdown",duration:Number(duration.value),profile:profile.value,bpm:Number(tempo.value),model:model.value,expected_revision:project.revision})})).json();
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
 const side=el("div","","stack");let arrangement=arrangementPlanner(input);const refreshPlanner=()=>{const next=arrangementPlanner(input);arrangement.replaceWith(next);arrangement=next};if(run?.manifest?.mode==="compose"){const vLink=panel("Vocal & duet director","Assign solo or duet voices, trade lines, harmonies, and call-and-response by section without overwriting your sound details.");vLink.classList.add("vocal-tool");vLink.prepend(artImage((vocalInfo?.active_take||vocalInfo?.saved_package)?.cast_type&&((vocalInfo?.active_take||vocalInfo?.saved_package)?.cast_type!=="solo")&&!(vocalInfo?.active_take||vocalInfo?.saved_package)?.single_singer_multi_mode?"duet-tool.webp":"vocal-tool.webp","vocal-tool-art",132,99,false));vLink.append(link("Open Vocal & duet director","#song/"+run.run_id+"/lyrics","secondary"));side.append(vLink)}add(side,breakdownBuilder(input,exclude,refreshPlanner),arrangement,collaboration("style",input));add(layout,p,side);$("page").append(layout)
}
function normalizeQuery(q){return q.normalize("NFKC").trim().replace(/^(?:i want (?:a song )?(?:like|by)|(?:something|a song|music) like|the band|the artist|songs by)\s+/i,"").replace(/[“”‘’]/g,"").replace(/\s+/g," ").trim()}
function similarSpellings(q){const n=normalizeQuery(q),low=n.toLowerCase();const phon=low.replace(/g(?=[eiy])/g,"j").replace(/e(?=n)/g,"i").replace(/i(?=r)/g,"e");const variants=[n,phon,phon.replace(/([rln])a\b/g,"$1"),low.replace(/\s+/g,""),low.replace(/[^\p{L}\p{N}\s]/gu,"")];return [...new Set(variants.map(x=>x.trim()).filter(Boolean))].slice(0,5)}
function referenceError(r){return {not_configured:"This provider is not connected.",cooldown:"Please try again in a moment.",provider_busy:"The reference service is busy. Try again later.",provider_error:"The reference service returned an error.",provider_unavailable:"The reference service is unavailable.",invalid_response:"The service returned an unexpected result."}[r.status]||"No results available."}
function references(){
 const notesPanel=panel("Inspiration notes","Save ideas about phrasing, structure, sound and emotion.");const [nb,notes]=field("What should influence your song?",project.reference_notes,{rows:12,max:16000,placeholder:"Describe the qualities you want to bring into your own work."});notes.addEventListener("input",()=>setField("reference_notes",notes.value));add(notesPanel,nb,btn("Save reference notes",save,"primary"),...(!isCustomerSurface?[btn("Discuss these references with ChatGPT",()=>handoff("Study the saved reference notes and use them to inform original songwriting, including specific lyrical and musical decisions."))]:[]));
 if(isCustomerSurface){$("page").append(notesPanel);return}
 const layout=el("div","","split"),p=panel("Find inspiration","Search for a song, artist or band.");const [qb,q]=field("Search songs or artists","",{placeholder:"Type or dictate an artist or track name",max:180}),[pb,provider]=selectField("Search source",[["both","Both reference services"],["lrclib","Lyrics & timing (LRCLIB)"],["genius","Song discovery (Genius)"]],"both");const form=el("form");add(form,qb,pb);const submit=el("button","Search","primary");submit.type="submit";form.append(submit);const result=el("div","","stack"),alternatives=el("div","","toolbar");p.append(form,alternatives,el("hr","","line"),result);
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
 for(const c of run.candidates){const d=c.draft,id="candidate:"+c.candidate_id,prior=run.candidates.find(x=>x.candidate_id===d.parent_candidate_id)?.draft,bd=d.breakdown_execution,vd=d.vocal_execution;
  rows.push({id,type:bd?"Breakdown draft":vd?"Vocal arrangement":"Suggested edit",label:d.title||"Untitled alternative",at:candidateEvents.get(c.candidate_id)?.at||"",data:d,fields:prior?fields.filter(k=>(d[k]||"")!==(prior[k]||"")):fields.filter(k=>d[k]),current:!project.revision&&project.source_candidate_id===c.candidate_id,archived:visibility.get(id)===true,description:bd?(bd.planned_seconds+"s · "+bd.receipt.inputs.bpm+" BPM · Suno "+(d.model||"v6.1")):vd?(((vd.validation_receipt?.preset_selection?.label?vd.validation_receipt.preset_selection.label+" · ":"")+(VOCAL_CAST_LABELS[vd.validation_receipt?.cast_type]||"Vocal setup"))+" · Suno "+(d.model||"v6.1")):(d.revision_note||d.branch||"Song revision"),candidateId:c.candidate_id});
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
async function openProject(id,tab,epoch,keep=false){if(!token)return signedOut();if(!validRun(id))throw Error("Song not found.");if(!keep||run?.run_id!==id||!project){pendingSave=null;const d=await call("resume_song",{run_id:id});if(epoch!==viewEpoch)return;run=d;project={...d.working_copy};dirty=false;if(d.manifest?.mode==="instrumental"){vocalInfo=null;try{breakdownInfo=await loadBreakdownState(id)}catch{breakdownInfo=null}}else if(d.manifest?.mode==="compose"){breakdownInfo=null;try{vocalInfo=await loadVocalState(id)}catch{vocalInfo=null}}else{breakdownInfo=null;vocalInfo=null}}if(epoch!==viewEpoch)return;lastSongHash="#song/"+id+(tab?"/"+tab:"");sessionStorage.setItem(LAST_SONG_KEY,lastSongHash);const title=project.title||"Untitled song";setCrumbs([["My songs","#songs"],[title,tab?"#song/"+id:null],...(tab?[[pageNames[tab],null]]:[])]);projectTop(tab);({lyrics,style,references,versions}[tab]||overview)()}
async function settings(){
 if(!token)return signedOut();
 pageHero("Your account","Manage your workspace and account access.",returnLink(),"settings");
 const profile=panel("Account","Your signed-in workspace.");
 const plan=panel("Membership","Your current access and billing details.");
 const layout=el("div","","account-layout");add(layout,profile,plan);$("page").append(layout);
 if(!isCustomerSurface){
  const backup=panel("Your work","Keep a personal copy of your workspace.");
  const file=el("input");file.type="file";file.accept=".json";file.setAttribute("aria-label","Choose a workspace backup");
  const restore=el("details");add(restore,el("summary","Restore a workspace backup"),el("p","Restoring a different workspace will not overwrite your existing songs."),file,btn("Restore backup",async()=>{const f=file.files[0];if(!f)throw Error("Choose a backup file.");if(f.size>32*1024*1024)throw Error("Backup too large.");if(!confirm("Restore the selected backup?"))return;await request("/api/import",{method:"POST",headers:{"Content-Type":"application/json"},body:f});notice("Backup restored.")}));
  const sync=el("details"),researchFile=el("input");researchFile.type="file";researchFile.accept=".json";researchFile.setAttribute("aria-label","Choose a prepared private research update");
  const result=el("p","","hint");add(sync,el("summary","Synchronize private research"),el("p","Add reviewed research to this workspace without replacing songs or existing research history. Use a prepared additive update that matches your latest backup."),researchFile,btn("Apply private research update",async()=>{const f=researchFile.files[0];if(!f)throw Error("Choose the prepared research update.");if(f.size>32*1024*1024)throw Error("Research update exceeds the workspace limit.");if(!confirm("Synchronize this private research update? Your existing songs and history must remain unchanged."))return;result.textContent="Verifying private research and existing songs…";try{const r=await request("/api/private-research-sync",{method:"POST",headers:{"Content-Type":"application/json"},body:f});const v=await r.json();result.textContent=v.added_revisions+" reviewed revisions added; "+v.songs_preserved+" songs preserved. "+v.records+" knowledge records available.";notice("Private research synchronized.")}catch(e){result.textContent="Update not confirmed. Download a fresh backup and check the hosted record count before retrying.";throw e}}),result);backup.append(sync);
  add(backup,btn("Download workspace backup",async()=>{const r=await request("/api/export");const url=URL.createObjectURL(await r.blob());const a=link("",url);a.download="songwriterengine-backup.json";a.click();URL.revokeObjectURL(url)}),restore);
  $("page").append(backup)
 }
 try{
  const r=await request(API_ACCOUNT);const a=await r.json();
  add(profile,el("div",a.session==="authenticated"?"Signed in":"Session unavailable","account-state"),el("p",a.account_label),btn("Sign out",()=>$("logout").click(),"secondary"));
  if(isCustomerSurface){
   add(plan,el("div",a.membership_label,"account-state"),el("p",a.billing_enabled?"Sandbox mode — no real charges. View your test credit balance or preview membership plans (AI credit tools remain turned off in this workspace).":"Available songwriting tools are free to use right now — paid memberships aren't turned on."));
   if(a.billing_enabled)plan.append(link("Open sandbox membership & credits","/customer","secondary"))
  }else{
   add(plan,el("div",a.membership_label,"account-state"),el("p",a.billing_enabled?"Manage your membership.":"You do not have a paid subscription."))
  }
 }catch{add(profile,el("p","Account details are unavailable. Please sign in again."));add(plan,el("p","Membership details are unavailable."))}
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
 try{if(target)await openProject(target.id,target.tab,epoch,keep);else switch(view){case"songs":await songs(epoch);break;case"tests":if(isCustomerSurface){go("#songs");break}await songs(epoch,true);break;case"new":newSong();break;case"settings":await settings();break;default:go("#songs")}
 if(epoch===viewEpoch){document.title=(token?(pageNames[view]||"Workspace")+" | ":"")+"SongwriterEngine";window.scrollTo(0,0)}
 }catch(e){if(epoch===viewEpoch)notice(e.message,true)}finally{if(epoch===viewEpoch)loading=false}
}
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});
window.addEventListener("hashchange",()=>safe(route)());
window.addEventListener("focus",()=>{if(token&&!dirty&&!loading&&!saving&&!$("modal").open&&location.hash===previousHash&&songPath(location.hash)?.tab==="versions")safe(route)()});
$("login").addEventListener("click",safe(login));$("logout").addEventListener("click",()=>{if(dirty&&!confirm("Sign out without saving?"))return;dirty=false;pendingSave=null;sessionStorage.removeItem(CREATE_PENDING);token=undefined;location.replace(BASE_PATH)});
async function start(){if(isCustomerSurface)$("login").textContent="Sign in with Google";const r=await fetch(API_CONFIG,{cache:"no-store"});if(!r.ok)throw Error("Studio setup is unavailable.");config=await r.json();await callback();$("login").hidden=!!token;$("logout").hidden=!token;$("connection").textContent=token?"Connected":"Sign in";if(token){if(isCustomerSurface)await request("/api/customer/workspace/session",{method:"POST"});else{await rpc("initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"songwriterengine-browser",version:"2"}});tools=(await rpc("tools/list")).tools}}await route()}
safe(start)();
