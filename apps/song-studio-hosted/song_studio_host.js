"use strict";
const $=id=>document.getElementById(id);
let config,token,seq=0,tools=[],project=null,run=null,dirty=false,viewEpoch=0,routeLock=false,loading=false,saving=false;
let lastSongHash=sessionStorage.getItem("studio-last-song")||"",songQuery="",libraryQuery="",historyFilter="all";
const pageNames={songs:"My songs",new:"New song",library:"Knowledge library",settings:"Settings",tests:"Test projects",overview:"Overview",lyrics:"Lyrics",style:"Style",references:"References",versions:"History"};
const el=(tag,text="",cls="")=>{const n=document.createElement(tag);if(text!=="")n.textContent=text;if(cls)n.className=cls;return n};
const add=(parent,...nodes)=>{parent.append(...nodes);return parent};
function notice(text="",error=false){$("notice").hidden=!text;$("notice").textContent=text;$("notice").className="notice"+(error?" error":"")}
function safe(fn){return async e=>{e?.preventDefault?.();const b=e?.currentTarget;if(b?.tagName==="BUTTON")b.disabled=true;try{await fn(e)}catch(err){notice(err.message||"Something went wrong. Try again.",true)}finally{if(b?.tagName==="BUTTON")b.disabled=false}}}
function btn(text,fn,cls="secondary"){const b=el("button",text,cls);b.type="button";b.addEventListener("click",safe(fn));return b}
function link(text,href,cls=""){const a=el("a",text,cls);a.href=href;return a}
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
 if(!config?.client_id)throw Error("Browser sign-in is not configured.");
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
 if(/^#(?:songs|new|library|settings|tests|song\/[a-f0-9]{32}(?:\/(?:lyrics|style|references|versions))?)$/.test(p.returnTo||""))history.replaceState(null,"","/"+p.returnTo)
}
async function request(path,opts={}){
 if(!token)throw Error("Sign in to open your songs.");
 const r=await fetch(path,{...opts,headers:{...opts.headers,Authorization:"Bearer "+token},cache:"no-store"});
 if(r.status===401||r.status===403){token=undefined;$("login").hidden=false;$("logout").hidden=true;$("connection").textContent="Signed out";throw Error("Your session ended. Sign in again.")}
 if(!r.ok)throw Error("Request failed ("+r.status+").");return r
}
async function rpc(method,params={}){
 const r=await request("/mcp",{method:"POST",headers:{"Content-Type":"application/json",Accept:"application/json, text/event-stream","MCP-Protocol-Version":"2025-11-25"},body:JSON.stringify({jsonrpc:"2.0",id:++seq,method,params})});
 const v=await r.json();if(v.error)throw Error(v.error.message||"Studio request failed");return v.result
}
async function call(name,args={}){const r=await rpc("tools/call",{name,arguments:args});if(r.isError){const t=r.content?.find(x=>x.type==="text")?.text||"";throw Error(/Song changed elsewhere/.test(t)?"Song changed elsewhere. Copy your edits before reloading.":"Studio could not complete that action. Check your input or try again.")}if(r.structuredContent!==undefined)return r.structuredContent.result??r.structuredContent;const t=r.content?.find(x=>x.type==="text")?.text;return t?JSON.parse(t):r}
function go(hash){location.hash=hash}
function songPath(hash){const m=/^#song\/([a-f0-9]{32})(?:\/(lyrics|style|references|versions))?$/.exec(hash);return m?{id:m[1],tab:m[2]||""}:null}
function returnLink(){if(lastSongHash&&songPath(lastSongHash))return link("← Back to song",lastSongHash,"quiet");return link("← My songs","#songs","quiet")}
function setCrumbs(parts){const box=$("breadcrumbs");box.replaceChildren();for(const [i,part] of parts.entries()){if(i)box.append(el("span"," / ","crumb-sep"));box.append(part[1]?link(part[0],part[1]):el("span",part[0],"crumb-current"))}}
function labelField(k){return {title:"Title",lyrics:"Lyrics",style:"Style",exclude:"Exclude",reference_notes:"References"}[k]||k}
function pageHero(title,desc,action,view){const h=heading(title,desc,action);h.classList.add("page-hero");h.dataset.art=view;return h}

function signedOut(){heading("Your music. Your workspace.","Create, refine and organize your songs in one place.");const p=panel("Welcome to Song Studio","Sign in to work on private projects and collaborate with your ChatGPT assistant.");p.append(btn("Sign in",login,"primary"));$("page").append(p)}
function dateLabel(s){if(!s)return"Not saved yet";const d=new Date(s);return Number.isFinite(+d)?d.toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"}):"Saved"}
async function songs(epoch,testOnly=false){
 pageHero(testOnly?"Test projects":"My songs",testOnly?"Internal checks, kept separate from your music.":"Your songs, all in one place.",testOnly?link("← Settings","#settings","quiet"):add(el("div","","actions"),...(lastSongHash&&songPath(lastSongHash)?[link("Continue last song",lastSongHash,"quiet")]:[]),link("＋ New song","#new","primary")),testOnly?"tests":"songs");
 if(!token)return signedOut();const [box,input]=field("Find a song",testOnly?"":songQuery,{placeholder:"Search by title…"});$("page").append(box);
 const grid=el("div","","grid");$("page").append(grid);grid.append(el("p","Loading songs…"));
 const allRows=await call("list_song_runs",{limit:100});if(epoch!==viewEpoch)return;const rows=allRows.filter(r=>Boolean(r.test_project)===testOnly);
 function render(){grid.replaceChildren();grid.hidden=false;const q=input.value.toLowerCase().trim();if(!testOnly)songQuery=input.value;const matches=rows.filter(r=>String(r.title||"").toLowerCase().includes(q));
 if(!matches.length){if(!q&&!rows.length&&!testOnly)grid.append($("empty-template").content.cloneNode(true));else grid.append(el("p",testOnly?"No test projects.":"No songs match your search."));return}
 for(const r of matches){if(!validRun(r.run_id))continue;const c=link("","#song/"+r.run_id,"card song-card");add(c,el("span","♫","art-slot art-song"),el("h2",r.title||"Untitled song"),el("p",r.has_lyrics&&r.has_style?"Lyrics & sound":r.has_lyrics?"Lyrics":r.has_style?"Sound":"New song","excerpt"));const chips=el("div","","chip-row");add(chips,chip(r.has_lyrics?"Lyrics":"Add lyrics",r.has_lyrics),chip(r.has_style?"Style":"Add style",r.has_style));add(c,chips,el("span",dateLabel(r.updated_at||r.created),"meta"));grid.append(c)}}
 input.addEventListener("input",render);render()
}
function newSong(){if(!token)return signedOut();pageHero("New song","Start with a lyric, a sound, or an idea.",returnLink(),"new");const p=panel("Song details"),form=el("form"),[tb,title]=field("Song title","",{placeholder:"Untitled song",max:200}),[ib,idea]=field("What's the idea?","",{rows:4,placeholder:"A story, emotion, sound, or anything you want to explore.",max:8000}),[mb,mode]=selectField("Where do you want to begin?",[["lyrics","Lyrics"],["style","Style"],["","Overview"]],"lyrics");add(form,tb,ib,mb);const b=el("button","Create song","primary");b.type="submit";form.append(b);form.addEventListener("submit",safe(async()=>{b.disabled=true;try{const name=title.value.trim()||"Untitled song";const r=await call("start_song",{brief:idea.value.trim()||name,mode:"compose"});const w=await call("save_song_working_copy",{run_id:r.run_id,expected_revision:0,title:name,lyrics:"",style:"",exclude:"",reference_notes:""});dirty=false;project=w;run=null;go("#song/"+r.run_id+(mode.value?"/"+mode.value:""))}finally{b.disabled=false}}));p.append(form);$("page").append(p)}
function markDirty(){dirty=true;const s=$("save-state");if(s){s.textContent="Unsaved changes";s.className="save-state unsaved"}}
function setField(k,v){project[k]=v;markDirty()}
async function save(){if(!run||!project||saving)return;saving=true;try{const target=project,id=run.run_id,originalTitle=project.title;const fields={title:target.title.trim()||"Untitled song",lyrics:target.lyrics,style:target.style,exclude:target.exclude,reference_notes:target.reference_notes,source_candidate_id:target.source_candidate_id||null};const r=await call("save_song_working_copy",{run_id:id,expected_revision:target.revision,...fields});if(run?.run_id===id&&project===target){const changed=Object.keys(fields).some(k=>k!=="source_candidate_id"&&(target[k]||"")!==(k==="title"?originalTitle:fields[k]||""));if(changed){project.revision=r.revision;project.updated_at=r.updated_at}else{project=r;dirty=false}const s=$("save-state");if(s){s.textContent=dirty?"Unsaved changes":"Saved";s.className="save-state "+(dirty?"unsaved":"saved")}notice(dirty?"Saved. New edits still need saving.":"Song saved.")}}finally{saving=false}}
function projectTop(tab){const view=tab||"overview",h=pageHero(tab?pageNames[view]:project.title||"Untitled song",tab?project.title||"Untitled song":"Your song at a glance.",btn("Save song",save,"primary"),view);const l=el("div","","toolbar");const state=el("span",dirty?"Unsaved changes":project.updated_at?"Saved":"Ready to edit","save-state"+(dirty?" unsaved":" saved"));state.id="save-state";l.append(state);if(tab)l.append(link("← Overview","#song/"+run.run_id,"small"));else l.append(link("← My songs","#songs","small"));h.firstChild.append(l);const tabs=el("nav","","tabs");tabs.setAttribute("aria-label","Song sections");for(const [key,label] of [["","Overview"],["lyrics","Lyrics"],["style","Style"],["references","References"],["versions","History"]]){const a=link(label,"#song/"+run.run_id+(key?"/"+key:""),key===tab?"active":"");if(key===tab)a.setAttribute("aria-current","page");tabs.append(a)}$("page").append(tabs)}
function previewCard(title,key,desc){const p=panel(title,desc);const text=project[key]||"";p.append(el("div",text||"Nothing here yet. Start when you're ready.","preview"));const a=el("div","","actions");add(a,link(text?"Edit "+title.toLowerCase():"Create "+title.toLowerCase(),"#song/"+run.run_id+"/"+key,"primary"));if(text)a.append(btn("Copy",()=>copy(text,title+" copied"),"quiet"));p.append(a);return p}
function overview(){const [b,i]=field("Project title",project.title,{max:200});i.addEventListener("input",()=>setField("title",i.value));$("page").append(b);const grid=el("div","","overview-grid");add(grid,previewCard("Lyrics","lyrics","Words, structure and performance cues."),previewCard("Style","style","Sound, instruments, vocals and production."));$("page").append(grid);const p=panel("Make your track","Copy your lyrics and sound, or keep writing.");const bar=el("div","","actions");add(bar,btn("Copy song fields",()=>copy("Lyrics\n"+project.lyrics+"\n\nStyle\n"+project.style+"\n\nExclude\n"+project.exclude,"Song fields copied"),"primary"),btn("Continue with ChatGPT",()=>handoff("Review the song as a whole and suggest targeted improvements.")),link("Song history","#song/"+run.run_id+"/versions","quiet"));p.append(bar);if(project.exclude)p.append(el("p","Exclude: "+project.exclude));$("page").append(el("div","","section-title"),p);if(run.manifest.brief){const details=el("details","","song-notes");add(details,el("summary","Song notes"),el("div",run.manifest.brief,"result-text"));$("page").append(details)}}
async function handoff(goal,selection=""){if(dirty)await save();const text="Open Triple7 Song Studio and use resume_song for this project: "+run.run_id+". Read the saved working_copy (revision "+project.revision+"), its reference_notes, and existing candidates. "+goal+(selection?"\nSelected text: "+selection:"")+"\nUse the applicable songwriting knowledge, preserve my intent, and propose a distinct revision. Keep the existing working copy unless I explicitly ask to apply a change. If a new save tool is available, use expected_revision and preserve untouched fields. Do not start an unrelated song.";await copy(text,"ChatGPT instructions copied. Paste them into your Song Studio conversation.");const body=$("modal-body");body.replaceChildren(el("h2","Continue in ChatGPT"),el("p","Your project has been saved. Paste the copied instruction into a conversation with the Song Studio plugin. Find saved edits in History."),link("Open ChatGPT","https://chatgpt.com/","primary"));body.lastChild.target="_blank";body.lastChild.rel="noopener noreferrer";$("modal").showModal()}
function insertAt(input,s){const a=input.selectionStart,b=input.selectionEnd;input.setRangeText(s,a,b,"end");input.dispatchEvent(new Event("input"));input.focus()}
function collaboration(type,input){const p=panel("Writing tools","Select any lines you want to work on.");const actions=type==="lyrics"?[["Write a first draft","Develop original lyrics from the project's idea and reference notes."],["Refine selected lines","Refine the selected lyric passage while preserving surrounding text."],["Improve flow & rhyme","Review cadence, stresses, rhyme and breath; suggest specific improvements."],["Add vocal direction","Add useful local performance cues that serve the lyrics."]]:[["Build a style prompt","Build an original, self-contained style prompt using relevant music knowledge."],["Refine the sound","Improve the existing sound description and instrumental relationships."],["Try a different direction","Propose a distinct alternate sonic direction without replacing the current style."]];const list=el("div","","stack");for(const [label,goal] of actions)list.append(btn(label,()=>handoff(goal,input.value.substring(input.selectionStart,input.selectionEnd))));add(p,list,el("hr","","line"),link("Explore song references","#song/"+run.run_id+"/references","secondary"));if(project.reference_notes)add(p,el("h3","Reference notes"),el("div",project.reference_notes,"result-text"));return p}
function lyrics(){const layout=el("div","","split"),p=panel("Write your lyrics","Start a verse, shape a hook, or refine a line.");const [b,input]=field("Your lyrics",project.lyrics,{rows:18,max:50000,cls:"editor",placeholder:"Start with a line, a verse, or a chorus…"});const bar=el("div","","toolbar");for(const s of ["Verse","Chorus","Bridge","Breakdown","Outro"])bar.append(btn("+ "+s,()=>insertAt(input,"\n["+s+"]\n"),"small"));bar.append(btn("+ Vocal cue",()=>insertAt(input,"\n[Vocal: ]\n[Vocal Delivery: ]\n"),"small"));p.append(bar,b);const stat=el("p","","hint");function update(){stat.textContent=input.value.trim()?input.value.trim().split(/\s+/).length+" words · "+input.value.split("\n").filter(x=>x.trim()).length+" lines":"No lyrics yet"}input.addEventListener("input",()=>{setField("lyrics",input.value);update()});update();add(p,stat,btn("Copy lyrics",()=>copy(input.value,"Lyrics copied"),"quiet"));add(layout,p,collaboration("lyrics",input));$("page").append(layout)}
function style(){const layout=el("div","","split"),p=panel("Shape your sound","Genre, rhythm, instruments, vocals and production.");const [b,input]=field("Style",project.style,{rows:10,cls:"style-editor",max:1000,placeholder:"Genre, pulse, instruments, vocal character, dynamics and production…"});const stat=el("p","","hint");function update(){stat.textContent=Array.from(input.value).length+" / 1000 characters"}input.addEventListener("input",()=>{setField("style",input.value);update()});update();const [eb,exclude]=field("Exclude (optional)",project.exclude,{rows:3,max:2000,placeholder:"Sounds or traits you don't want"});exclude.addEventListener("input",()=>setField("exclude",exclude.value));add(p,b,stat,eb,el("h3","Build your sound"),el("p","Add the elements that define your track."));const bar=el("div","","toolbar");for(const s of ["Genre","Rhythm","Guitars / instruments","Bass","Drums","Vocal performance","Atmosphere","Production"])bar.append(btn(s,()=>insertAt(input,(input.value?"; ":"")+s.toLowerCase()+": "),"small"));add(p,bar,el("hr","","line"),btn("Copy style",()=>copy(input.value,"Style copied"),"quiet"),btn("Copy excludes",()=>copy(exclude.value,"Exclude copied"),"quiet"));add(layout,p,collaboration("style",input));$("page").append(layout)}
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
 const fields=["title","lyrics","style","exclude","reference_notes"];
 for(let i=0;i<saved.length;i++){const e=saved[i],d=e.data,prior=saved[i-1]?.data;
  rows.push({id:"saved:"+d.revision,type:"Saved version",label:"Version "+d.revision,at:e.at,data:d,fields:prior?fields.filter(k=>(d[k]||"")!==(prior[k]||"")):fields.filter(k=>d[k]),current:d.revision===project.revision,archived:visibility.get("saved:"+d.revision)===true,description:prior?"Song edit":"First version"});
 }
 for(const c of run.candidates){const d=c.draft,id="candidate:"+c.candidate_id,prior=run.candidates.find(x=>x.candidate_id===d.parent_candidate_id)?.draft;
  rows.push({id,type:"Suggested edit",label:d.title||"Untitled alternative",at:candidateEvents.get(c.candidate_id)?.at||"",data:d,fields:prior?fields.filter(k=>(d[k]||"")!==(prior[k]||"")):fields.filter(k=>d[k]),current:!project.revision&&project.source_candidate_id===c.candidate_id,archived:visibility.get(id)===true,description:d.revision_note||d.branch||"Song revision",candidateId:c.candidate_id});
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
   if(!r.current){if(!r.archived){if(r.candidateId){actions.append(btn("Use lyrics",()=>applyHistory(r,["lyrics"]),"small"),btn("Use style",()=>applyHistory(r,["style","exclude"]),"small"),btn("Use both",()=>applyHistory(r,["lyrics","style","exclude"]),"small"))}else{actions.append(btn("Restore lyrics",()=>applyHistory(r,["lyrics"]),"small"),btn("Restore all",()=>applyHistory(r,["title","lyrics","style","exclude","reference_notes"]),"small"))}}
    actions.append(btn(r.archived?"Unarchive":"Archive",()=>archiveHistory([r.id],!r.archived),"small"))}
   box.append(actions);content.append(box)
  }if(!rows.length)content.append(el("p",filter==="archived"?"No archived versions.":"No matching versions yet.","hint"));
 }
 for(const [k,label] of [["all","All changes"],["lyrics","Lyrics"],["style","Style"],["reference_notes","References"],["archived","Archived"]]){const b=btn(label,()=>{filter=k;historyFilter=k;for(const x of bar.children)x.setAttribute("aria-pressed",String(x===b));draw()},"small");b.setAttribute("aria-pressed",String(k===filter));bar.append(b)}
 const cleanup=btn("Archive older saved edits",async()=>{const ids=all.filter(r=>!r.current&&!r.archived&&!r.candidateId).map(r=>r.id);if(ids.length&&confirm("Archive "+ids.length+" older versions?")){for(let i=0;i<ids.length;i+=200)await call("set_song_history_archived",{run_id:run.run_id,entry_ids:ids.slice(i,i+200),archived:true});await route()}},"quiet");
 cleanup.disabled=dirty||!all.some(r=>!r.current&&!r.archived&&!r.candidateId);
 add(p,bar,btn("Refresh history",async()=>{if(dirty)throw Error("Save your edits before refreshing.");await route()},"quiet"),cleanup,content);$("page").append(p);draw();
}
async function openProject(id,tab,epoch,keep=false){if(!token)return signedOut();if(!validRun(id))throw Error("Song not found.");if(!keep||run?.run_id!==id||!project){const d=await call("resume_song",{run_id:id});if(epoch!==viewEpoch)return;run=d;project={...d.working_copy};dirty=false}if(epoch!==viewEpoch)return;lastSongHash="#song/"+id+(tab?"/"+tab:"");sessionStorage.setItem("studio-last-song",lastSongHash);const title=project.title||"Untitled song";setCrumbs([["My songs","#songs"],[title,tab?"#song/"+id:null],...(tab?[[pageNames[tab],null]]:[])]);projectTop(tab);({lyrics,style,references,versions}[tab]||overview)()}
function researchDetail(x){
 const body=$("modal-body");body.replaceChildren(el("h2",x.title));
 if(x.artifact_status==="plan")body.append(el("p","Research plan · awaiting results","hint"));
 else if(x.artifact_status==="preview")body.append(el("p","Research notes · generation results not yet tested","hint"));
 let styles=null;const start=x.content.indexOf("\n\n[");
 if(start>=0)try{const data=JSON.parse(x.content.slice(start+2));if(Array.isArray(data)&&data.length&&data.every(v=>typeof v.style==="string"&&typeof v.exclude==="string"))styles=data}catch{}
 if(styles){
  for(const v of styles){
   const c=panel([v.era,v.label||v.id].filter(Boolean).join(" · ")||"Style prompt");
   add(c,el("div",v.style,"preview"),btn("Copy style",()=>copy(v.style,"Style copied"),"small"),el("h3","Exclude"),el("div",v.exclude,"preview"),btn("Copy excludes",()=>copy(v.exclude,"Excludes copied"),"small"));body.append(c)
  }
  const notes=el("details");add(notes,el("summary","Complete research notes"),el("div",x.content,"preview"));body.append(notes)
 }else body.append(el("div",x.content,"preview"));
 body.append(btn("Copy research notes",()=>copy(x.content),"primary"));$("modal").showModal()
}
async function library(epoch){
 const own=Boolean(token);pageHero("Knowledge library",own?"Explore your research, sounds and techniques for the next song.":"Explore shared sounds, techniques and ideas.",returnLink(),"library");
 const form=el("form","","searchbar"),input=el("input");input.placeholder="Search an artist, genre or technique…";input.value=libraryQuery;input.maxLength=300;input.setAttribute("aria-label","Search knowledge");const b=el("button","Search","primary");form.append(input,b);
 const result=el("div","","grid"),nav=el("div","","actions");$("page").append(form,result,nav);
 if(!own)$("page").append(btn("Sign in to explore your research",login,"secondary"));
 let searchEpoch=0,offset=0;const size=30;
 async function search(reset=true){
  if(reset)offset=0;const at=++searchEpoch,query=input.value.trim();libraryQuery=query;
  result.replaceChildren(el("p","Finding techniques…"));nav.replaceChildren();
  const r=own?await request("/api/knowledge?q="+encodeURIComponent(query)+"&limit="+size+"&offset="+offset):await fetch("/api/shared-knowledge?q="+encodeURIComponent(query),{cache:"no-store"});
  if(!r.ok)throw Error("Knowledge library unavailable.");const data=await r.json();if(epoch!==viewEpoch||at!==searchEpoch)return;
  result.replaceChildren();for(const x of data.records){
   const c=panel(x.title),excerpt=own?x.excerpt:x.content;add(c,el("p",excerpt.slice(0,230)+(excerpt.length>230?"…":"")),btn("Read technique",async()=>{
    const v=own?await (await request("/api/knowledge/"+encodeURIComponent(x.id)+"?revision="+x.revision)).json():x;
    if(epoch!==viewEpoch||at!==searchEpoch)return;researchDetail(v)
   }));result.append(c)
  }
  if(!data.records.length)result.append(el("p",own?"No matching research. Try an artist, genre or technique.":"No matching shared techniques yet."));
  if(own){if(offset>0)nav.append(btn("Previous",()=>{offset=Math.max(0,offset-size);return search(false)},"secondary"));nav.append(el("span","Page "+(Math.floor(offset/size)+1),"hint"));if(data.has_more)nav.append(btn("Next",()=>{offset+=size;return search(false)},"secondary"))}
 }
 form.addEventListener("submit",safe(()=>search(true)));await search()
}
async function settings(){pageHero("Settings","Connections, backups and account settings.",returnLink(),"settings");if(!token)return signedOut();const p=panel("Connections","Check which reference services are ready.");try{const r=await call("reference_provider_status");add(p,el("p","LRCLIB: "+(r.lrclib.configured?"Ready":"Unavailable")),el("p","Genius: "+(r.genius.configured?"Configured":"Not connected")))}catch{p.append(el("p","Provider status unavailable."))}const backup=panel("Workspace backup","Download your private workspace or restore a compatible backup.");const file=el("input");file.type="file";file.accept=".json";add(backup,btn("Download backup",async()=>{const r=await request("/api/export");const url=URL.createObjectURL(await r.blob());const a=link("",url);a.download="triple7-studio-export.json";a.click();URL.revokeObjectURL(url)}),el("hr","","line"),file,btn("Restore backup",async()=>{const f=file.files[0];if(!f)throw Error("Choose a backup file.");if(f.size>32*1024*1024)throw Error("Backup too large.");if(!confirm("Restore the selected backup? Existing different workspace data will be refused."))return;await request("/api/import",{method:"POST",headers:{"Content-Type":"application/json"},body:f});notice("Backup restored.")}));
 const diag=el("details"),summary=el("summary","Developer diagnostics");diag.append(summary,link("View test projects","#tests","secondary"));const [sb,s]=selectField("Tool",tools.map(t=>[t.name,t.name]),tools[0]?.name),[ab,args]=field("Arguments","{}",{rows:5}),out=el("pre");add(diag,sb,ab,btn("Run tool",async()=>{out.textContent=JSON.stringify(await call(s.value,JSON.parse(args.value)),null,2)}),out);$("page").append(p,el("div","","section-title"),backup,diag)}
let previousHash="#songs";
async function route(){
 if(routeLock)return;
 const hash=location.hash||"#songs",target=songPath(hash),prior=songPath(previousHash),sameSong=!!target&&target.id===prior?.id&&run?.run_id===target.id;
 if(saving&&hash!==previousHash){history.replaceState(null,"",previousHash);notice("Saving your song…");return}
 if(dirty&&!sameSong&&hash!==previousHash){if(!confirm("Leave without saving your song?")){history.replaceState(null,"",previousHash);return}dirty=false}
 if(dirty&&hash===previousHash)return;
 const keep=sameSong&&dirty;
 const epoch=++viewEpoch;previousHash=hash;loading=true;notice();$("page").replaceChildren();
 const path=hash.slice(1).split("/"),view=target?target.tab||"overview":path[0];
 document.body.dataset.view=view;setCrumbs([[pageNames[view]||"My songs",null]]);
 for(const a of document.querySelectorAll("[data-nav]")){const active=a.dataset.nav===(target?"songs":view==="tests"?"settings":view);a.classList.toggle("active",active);if(active)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")}
 try{if(target)await openProject(target.id,target.tab,epoch,keep);else switch(view){case"songs":await songs(epoch);break;case"tests":await songs(epoch,true);break;case"new":newSong();break;case"library":await library(epoch);break;case"settings":await settings();break;default:go("#songs")}
 if(epoch===viewEpoch){document.title=(pageNames[view]||"Song Studio")+" | Triple7";window.scrollTo(0,0)}
 }catch(e){if(epoch===viewEpoch)notice(e.message,true)}finally{if(epoch===viewEpoch)loading=false}
}
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});
window.addEventListener("hashchange",()=>safe(route)());
window.addEventListener("focus",()=>{if(token&&!dirty&&!loading&&!saving&&!$("modal").open&&location.hash===previousHash&&songPath(location.hash)?.tab==="versions")safe(route)()});
$("login").addEventListener("click",safe(login));$("logout").addEventListener("click",()=>{if(dirty&&!confirm("Sign out without saving?"))return;dirty=false;token=undefined;location.replace("/")});
async function start(){const r=await fetch("/api/config",{cache:"no-store"});if(!r.ok)throw Error("Studio setup is unavailable.");config=await r.json();await callback();$("login").hidden=!!token;$("logout").hidden=!token;$("connection").textContent=token?"Connected":"Sign in";if(token){await rpc("initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"triple7-browser",version:"2"}});tools=(await rpc("tools/list")).tools}await route()}
safe(start)();
