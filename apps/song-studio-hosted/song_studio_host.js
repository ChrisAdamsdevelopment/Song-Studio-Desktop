"use strict";
const $=id=>document.getElementById(id);
let config,token,seq=0,tools=[],activeRun,activeDetail;
const labels={intent:"Intention",concept:"Concept",identity:"Voice",plan:"Song plan"};
const status=s=>{$("status").textContent=s};
const show=(id,obj)=>{$(id).textContent=typeof obj==="string"?obj:JSON.stringify(obj,null,2)};
const b64url=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
const random=()=>b64url(crypto.getRandomValues(new Uint8Array(32)));
async function login(){
 if(!config.client_id)throw Error("Browser OAuth client not configured.");
 const state=random(),verifier=random(),challenge=b64url(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(verifier)));
 sessionStorage.setItem("studio-pkce",JSON.stringify({state,verifier}));
 const q=new URLSearchParams({client_id:config.client_id,response_type:"code",redirect_uri:location.origin+"/",scope:config.scope,audience:config.resource,resource:config.resource,state,code_challenge:challenge,code_challenge_method:"S256"});
 location.assign(config.issuer+"authorize?"+q);
}
async function callback(){
 const q=new URLSearchParams(location.search);if(!q.has("code"))return;
 const saved=sessionStorage.getItem("studio-pkce");sessionStorage.removeItem("studio-pkce");
 history.replaceState(null,"","/");
 if(!saved)throw Error("No matching OAuth login.");
 const p=JSON.parse(saved);if(p.state!==q.get("state"))throw Error("OAuth state mismatch.");
 const r=await fetch(config.issuer+"oauth/token",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({grant_type:"authorization_code",client_id:config.client_id,code:q.get("code"),redirect_uri:location.origin+"/",code_verifier:p.verifier})});
 if(!r.ok)throw Error("OAuth exchange failed.");
 const obj=await r.json();if(typeof obj.access_token!=="string")throw Error("OAuth token missing.");token=obj.access_token;
}
async function request(path,opts={}){
 if(!token)throw Error("Sign in first.");
 const r=await fetch(path,{...opts,headers:{...opts.headers,Authorization:"Bearer "+token},cache:"no-store"});
 if(r.status===401||r.status===403){token=undefined;$("workspace").hidden=true;$("login").hidden=false;$("logout").hidden=true;throw Error("Sign in again; access is not authorized.");}
 if(!r.ok)throw Error("Request failed ("+r.status+").");
 return r;
}
async function rpc(method,params={}){
 const r=await request("/mcp",{method:"POST",headers:{"Content-Type":"application/json",Accept:"application/json, text/event-stream","MCP-Protocol-Version":"2025-11-25"},body:JSON.stringify({jsonrpc:"2.0",id:++seq,method,params})});
 const v=await r.json();if(v.error)throw Error(v.error.message||"MCP error");return v.result;
}
async function call(name,args={}){
 const r=await rpc("tools/call",{name,arguments:args});
 if(r.isError)throw Error(r.content?.find(x=>x.type==="text")?.text||"Studio tool failed");
 if(r.structuredContent!==undefined)return r.structuredContent.result??r.structuredContent;
 const t=r.content?.find(x=>x.type==="text")?.text;return t?JSON.parse(t):r;
}
function button(label,handler,parent){const b=document.createElement("button");b.type="button";b.className="record";b.textContent=label;b.addEventListener("click",safe(handler));parent.append(b);}
function safe(fn){return async e=>{e?.preventDefault?.();const control=e?.currentTarget;const buttonControl=control?.tagName==="BUTTON"?control:control?.querySelector?.("button");if(buttonControl)buttonControl.disabled=true;try{await fn(e)}catch(err){status(err.message||"Operation failed.");}finally{if(buttonControl)buttonControl.disabled=false;}}}
async function list(){
 const rows=await call("list_song_runs");$("songs").replaceChildren();
 for(const row of rows)button(row.mode+" · "+row.brief,()=>openSong(row.run_id),$("songs"));
 if(!rows.length)show("songs","No saved songs.");
}
function textBlock(tag,text,parent,cls=""){const n=document.createElement(tag);n.textContent=text;n.className=cls;parent.append(n);return n;}
async function openSong(run){
 activeRun=run;const d=await call("resume_song",{run_id:run});activeDetail=d;
 show("detail",d);$("song-panel").hidden=false;$("song-heading").textContent=d.candidates?.at(-1)?.draft?.title||"A song in progress";$("song-brief").textContent=d.manifest.brief;
 $("stage-progress").replaceChildren();
 for(const key of ["intent",...(d.manifest.mode==="style"?[]:["concept"]),"identity","plan"])textBlock("span",labels[key]+(d.active_stages?.[key]?" ✓":""),$("stage-progress"),"chip"+(d.active_stages?.[key]?" done":""));
 $("direction").replaceChildren();for(const [key,v] of Object.entries(d.active_stages||{})){textBlock("h3",labels[key]||key,$("direction"));for(const [field,value] of Object.entries(v.payload||{})){textBlock("strong",field.replaceAll("_"," "),$("direction"));textBlock("p",typeof value==="string"?value:JSON.stringify(value),$("direction"));}}
 $("drafts").replaceChildren();$("packages").replaceChildren();$("creative-actions").replaceChildren();
 const exec=tools.find(t=>t.name==="execute_song_step");
 $("creative-note").textContent=exec?"Each creative step is saved. Review the result before continuing.":"Automated writing is not connected in this environment. Saved drafts and manual editing remain available.";
 if(exec){button("Continue creative development",()=>creativeStep("stage"),$("creative-actions"));button("Write an alternative",()=>creativeStep("draft"),$("creative-actions"));}
 for(const c of d.candidates||[]){
  const box=document.createElement("section");box.className="draft";$("drafts").append(box);
  textBlock("h3",c.draft.title,box);textBlock("p",c.draft.branch||"Draft",box,"muted");textBlock("div",c.draft.lyrics||c.draft.style,box,"lyric");
  const failures=(c.validation?.checks||[]).filter(x=>!x.passed);textBlock("p",failures.length?failures.map(x=>x.id.replaceAll("_"," ")).join(" · "):"Measured constraints passed; creative review is separate.",box,"muted");
  button("Edit this version",()=>editDraft(c,box),box);
  button("View Suno package",()=>showPackage(run,c.candidate_id),box);
  if(exec)button("Review this version",()=>creativeStep("review",c.candidate_id),box);
  const feedback=document.createElement("textarea");feedback.rows=2;feedback.placeholder="What works? What should change?";feedback.setAttribute("aria-label","Feedback on "+c.draft.title);box.append(feedback);
  button("Save feedback",async()=>{if(!feedback.value.trim())throw Error("Write your feedback first.");await call("record_song_feedback",{run_id:run,candidate_id:c.candidate_id,package_sha256:c.package_sha256,payload:{liked:[],change:[],keep:[],notes:feedback.value},scope:"song"});status("Feedback saved for this exact version.");},box);
 }
}
async function creativeStep(action,candidate){
 const schema=tools.find(t=>t.name==="execute_song_step")?.inputSchema;
 if(!schema)throw Error("Creative execution is not connected.");
 const args={run_id:activeRun,action};if(candidate)args.candidate_id=candidate;
 show("result",await call("execute_song_step",args));await openSong(activeRun);status("Creative step saved. Review the result.");
}
function editDraft(c,box){
 const form=document.createElement("form");const fields={title:c.draft.title,lyrics:c.draft.lyrics,...c.draft.style_parts,exclude:c.draft.exclude};const inputs={};
 for(const [key,value] of Object.entries(fields)){const label=textBlock("label",key.replaceAll("_"," "),form);const el=document.createElement("textarea");el.rows=key==="lyrics"?10:2;el.value=value||"";el.setAttribute("aria-label",key);label.append(el);inputs[key]=el;}
 const note=textBlock("label","What did you change?",form),input=document.createElement("input");input.required=true;note.append(input);
 const submit=document.createElement("button");submit.textContent="Save as a new version";form.append(submit);
 form.addEventListener("submit",safe(async()=>{const args=Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value]));const r=await call("submit_song_candidate",{...args,run_id:activeRun,parent_candidate_id:c.candidate_id,revision_note:input.value,branch:c.draft.branch});await openSong(activeRun);status(r.validation.pass?"New version saved. Its reviews must be completed.":"Draft saved with failed constraints. Review the findings.");}));box.append(form);inputs.lyrics.focus();
}
async function showPackage(run,cid){
 const pkg=await call("get_song_package",{run_id:run,candidate_id:cid}),box=$("packages");box.replaceChildren();textBlock("h3",pkg.package.title,box);
 for(const key of ["lyrics","style","exclude"]){const field=document.createElement("div");field.className="package-field";box.append(field);textBlock("h3",key==="exclude"?"Exclude":key[0].toUpperCase()+key.slice(1),field);textBlock("div",pkg.package[key]||"(empty)",field,"lyric");button("Copy "+key,async()=>{await navigator.clipboard.writeText(pkg.package[key]||"");status(key+" copied.");},field);}
 button("Choose this exact package",async()=>{await call("record_creator_selection",{run_id:run,candidate_id:cid,package_sha256:pkg.package_sha256,confirmation:"I approve this exact package"});status("Your selection was saved. No music generation was submitted.");},box);
}
function selectTool(){const t=tools.find(x=>x.name===$("tool").value);show("schema",t?.inputSchema||{});$("args").value="{}";}
async function start(){
 const r=await fetch("/api/config",{cache:"no-store"});if(!r.ok){status("Studio setup is incomplete.");return;}config=await r.json();
 await callback();if(!token){status(config.client_id?"Sign in to your private studio.":"Browser OAuth client setup required.");return;}
 $("workspace").hidden=false;$("login").hidden=true;$("logout").hidden=false;status("Signed in. Loading actual tool schemas…");
 await rpc("initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"triple7-browser",version:"1"}});
 const registry=await rpc("tools/list");tools=registry.tools;
 for(const t of tools){const option=document.createElement("option");option.value=t.name;option.textContent=t.name;$("tool").append(option);}selectTool();
 try{await list();const s=await call("knowledge_state");status("Connected · "+s.records+" canonical knowledge records");}catch(e){status(e.message+" — import your local workspace if not populated.");}
}
$("login").addEventListener("click",safe(login));$("logout").addEventListener("click",()=>{token=undefined;location.replace("/");});
$("refresh").addEventListener("click",safe(list));$("tool").addEventListener("change",selectTool);
$("mode").addEventListener("change",()=>{$("source-controls").hidden=!["revise","compress"].includes($("mode").value);$("compression-controls").hidden=$("mode").value!=="compress";});
$("new-song").addEventListener("submit",safe(async()=>{
 const mode=$("mode").value,args={brief:$("brief").value,mode};
 if(["revise","compress"].includes(mode)){args.source=$("source").value;args.protected=$("protected").value.split("\n").filter(x=>x.trim());if($("editable").value.trim()){args.editable_lines=$("editable").value.split(",").map(x=>Number(x.trim()));if(args.editable_lines.some(x=>!Number.isInteger(x)||x<1))throw Error("Editable lines must be positive whole numbers.");}}
 if(mode==="compress"){args.ratio=Number($("ratio").value)/100;args.compression_metric=$("metric").value;}
 const r=await call("start_song",args);await list();await openSong(r.run_id);status("Session saved. Develop the direction, then write and compare versions.");
}));
$("search").addEventListener("submit",safe(async()=>{const rows=await call("search_knowledge",{query:$("query").value});$("knowledge").replaceChildren();for(const r of rows)button(r.title,async()=>{const v=await call("get_knowledge",{id:r.id,revision:r.revision});show("detail",v);$("research-panel").hidden=false;$("research-title").textContent=v.title;$("research-body").textContent=v.content;},$("knowledge"));if(!rows.length)show("knowledge","No matches.");}));
$("execute").addEventListener("click",safe(async()=>show("result",await call($("tool").value,JSON.parse($("args").value)))));
$("import").addEventListener("click",safe(async()=>{const f=$("import-file").files[0];if(!f)throw Error("Choose a workspace JSON file.");if(f.size>32*1024*1024)throw Error("Workspace exceeds 32 MiB limit.");if(!confirm("Import the complete selected creator workspace? Existing different data will be refused."))return;const r=await request("/api/import",{method:"POST",headers:{"Content-Type":"application/json"},body:f});show("detail",await r.json());await list();status("Import verified.");}));
$("export").addEventListener("click",safe(async()=>{const r=await request("/api/export");const url=URL.createObjectURL(await r.blob());const a=document.createElement("a");a.href=url;a.download="triple7-studio-export.json";a.click();URL.revokeObjectURL(url);}));
async function sharedSearch(){
 const r=await fetch("/api/shared-knowledge?q="+encodeURIComponent($("shared-query").value),{cache:"no-store"});
 if(!r.ok)throw Error("Shared knowledge unavailable.");
 const data=await r.json(), box=$("shared-results");box.replaceChildren();
 for(const v of data.records){const el=document.createElement("section");el.className="draft";box.append(el);textBlock("h3",v.title,el);textBlock("p",v.evidence_type+" ? revision "+v.revision,el,"muted");textBlock("div",v.content,el,"lyric");textBlock("p",v.confidence_rationale,el,"muted");button("Copy method for AI",async()=>{await navigator.clipboard.writeText(v.title+"\n"+v.content+"\nEvidence: "+v.evidence_type+"; "+v.confidence_rationale);status("Shared method copied.");},el);}
 if(!data.records.length)textBlock("p","No shared methods match yet.",box);
}
$("shared-search").addEventListener("submit",safe(sharedSearch));
safe(sharedSearch)();
safe(start)();
