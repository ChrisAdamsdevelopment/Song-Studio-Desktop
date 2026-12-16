/* Deterministic musical planning; no audio-duration or generator guarantee. */
(function(root){
"use strict";
const METERS={"2/4":2,"3/4":3,"4/4":4,"5/4":5,"7/4":7,"6/8":2,"9/8":3,"12/8":4};
const section=/^\s*\[\s*(intro|verse|pre[ -]chorus|chorus|post[ -]chorus|hook|bridge|breakdown|interlude|solo|outro|instrumental|drop|build|refrain)(?:\s+(\d{1,2}|[A-Za-z]))?(?=\s|:|-|\])[^\]\r\n]*\]/i;
const prefix="Arrangement plan:";
const validLabel=/^[A-Za-z][A-Za-z0-9 -]{0,31}$/;
function sections(lyrics){
 return String(lyrics||"").split(/\r?\n/).flatMap(line=>{const m=section.exec(line);return m?[m[1].toLowerCase().replace(/ /g,"-").replace(/^[a-z]/,c=>c.toUpperCase())+(m[2]?" "+m[2].toUpperCase():"")]:[]});
}
function defaultBars(label){return /^(intro|outro|build)$/i.test(label)?4:8}
function rowsFor(labels,old=[]){
 const pools=new Map();for(const r of old){const k=r.label.toLowerCase();if(!pools.has(k))pools.set(k,[]);pools.get(k).push(r.bars)}
 return labels.map(label=>({label,bars:pools.get(label.toLowerCase())?.shift()??defaultBars(label)}))
}
function integer(value,min,max,name){if(!/^\d+$/.test(String(value))||!Number.isSafeInteger(Number(value))||Number(value)<min||Number(value)>max)throw Error(name+" must be "+min+"–"+max+".");return Number(value)}
function calculate(plan){
 const bpm=integer(plan.bpm,20,400,"Tempo"),target=integer(plan.target,15,900,"Target seconds"),meter=plan.meter;
 if(!Object.hasOwn(METERS,meter))throw Error("Choose a supported time signature.");
 if(!Array.isArray(plan.rows)||!plan.rows.length||plan.rows.length>40)throw Error("Plan 1–40 sections.");
 const rows=plan.rows.map(r=>{const label=String(r.label).trim();if(!validLabel.test(label))throw Error("Use a section name of 1–32 letters, numbers, spaces or hyphens.");return {label,bars:integer(r.bars,1,128,"Section bars")}});
 const bars=rows.reduce((n,r)=>n+r.bars,0),secondsPerBar=60*METERS[meter]/bpm,seconds=bars*secondsPerBar,maxBars=Math.floor(target/secondsPerBar+1e-9);
 return {bpm,meter,target,rows,bars,seconds,maxBars,overrunBars:Math.max(0,bars-maxBars),source:plan.source==="lyrics"?"lyrics":"manual"};
}
function timeLabel(seconds){const s=Math.max(0,Math.round(seconds));return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")}
function format(plan){const p=calculate(plan);return prefix+" "+p.bpm+" BPM, "+p.meter+(p.meter.endsWith("/8")?" (dotted-quarter pulse)":"")+", target "+timeLabel(p.target)+", "+(p.source==="lyrics"?"lyric sections":"manual sections")+", "+p.rows.map(r=>r.label+" "+r.bars+" bars").join(" > ")}
function parseNote(note){
 const m=/^Arrangement plan: (\d+) BPM, (\d+\/\d+)(?: \(dotted-quarter pulse\))?, target (\d+):([0-5]\d), (lyric|manual) sections, (.+)$/.exec(note.trim());
 if(!m)throw Error("Existing arrangement note is not in the planner format. Edit it manually before replacing.");
 const rows=m[6].split(" > ").map(s=>{const t=/^([A-Za-z][A-Za-z0-9 -]{0,31}) (\d+) bars$/.exec(s);if(!t)throw Error("Existing arrangement has an invalid section.");return {label:t[1],bars:Number(t[2])}});
 return calculate({bpm:m[1],meter:m[2],target:Number(m[3])*60+Number(m[4]),rows,source:m[5]==="lyric"?"lyrics":"manual"});
}
function notes(style){return String(style||"").split(";").map((text,index)=>({text,index})).filter(p=>p.text.trim().toLowerCase().startsWith(prefix.toLowerCase()))}
function saved(style){const ns=notes(style);if(ns.length>1)throw Error("Multiple arrangement notes. Keep one before applying a new plan.");return ns.length?parseNote(ns[0].text):null}
function stale(lyrics,plan){const labels=sections(lyrics);return (labels.length>0||plan.source==="lyrics")&&(plan.source!=="lyrics"||labels.length!==plan.rows.length||labels.some((l,i)=>l.toLowerCase()!==plan.rows[i].label.toLowerCase()))}
function cleanStyle(style){
 const raw=String(style||""),ns=notes(raw);
 if(!ns.length)return raw;
 saved(raw);
 return raw.split(";").filter((_,i)=>!ns.some(n=>n.index===i)).join(";").trim();
}
function checkPlan(style,plan,lyrics){
 const p=calculate(plan);if(stale(lyrics,p))throw Error("Lyric sections changed. Sync the arrangement before applying.");
 const raw=String(style||""),ns=notes(raw);saved(raw);const parts=raw.split(";");
 const base=parts.filter((_,i)=>!ns.some(n=>n.index===i)).join(";");
 if(/\b\d+\s*(?:[-–/]|to)\s*\d+\s*BPM\b/i.test(base))throw Error("Resolve the existing tempo range in Style first.");
 const tempos=[...base.matchAll(/\b(\d+(?:\.\d+)?)\s*BPM\b/gi)].map(m=>Number(m[1]));
 if(tempos.some(t=>t!==p.bpm))throw Error("Style specifies a different tempo. Resolve it before applying.");
 const meters=[...base.matchAll(/\b(2\/4|3\/4|4\/4|5\/4|7\/4|6\/8|9\/8|12\/8)\b/g)].map(m=>m[1]);
 if(meters.some(t=>t!==p.meter))throw Error("Style specifies a different time signature. Resolve it before applying.");
 return {p,raw,ns,parts,base,tempos,meters};
}
function keep(style,plan,lyrics){
 const {p,tempos,meters}=checkPlan(style,plan,lyrics);
 let result=cleanStyle(style);
 const pulse=[...(!tempos.length?[p.bpm+" BPM"]:[]),...(!meters.length?[p.meter+(p.meter.endsWith("/8")?" (dotted-quarter pulse)":"")]:[])].join(", ");
 if(pulse)result+=(result.trim()?(result.trimEnd().endsWith(";")?" ":"; "):"")+pulse;
 if(result.length>1000)throw Error("The tempo and meter would exceed the 1000-character Style limit.");
 return {style:result,arrangement_note:format(p)};
}
function sectionCues(plan){
 const p=calculate(plan);
 return p.rows.map(r=>"["+r.label+"]\n[Arrangement: "+r.bars+" bars]").join("\n\n");
}
function apply(style,plan,lyrics){
 const {p,raw,ns,parts}=checkPlan(style,plan,lyrics);
 const note=format(p);let result;
 if(ns.length){const i=ns[0].index,leading=/^\s*/.exec(parts[i])[0],trailing=/\s*$/.exec(parts[i])[0];parts[i]=leading+note+trailing;result=parts.join(";")}
 else result=raw+(raw.trim()?(raw.trimEnd().endsWith(";")?" ":"; "):"")+note;
 if(result.length>1000)throw Error("The arrangement would exceed the 1000-character Style limit. Shorten Style or the plan.");
 return result;
}
const api={METERS,sections,rowsFor,calculate,timeLabel,format,saved,stale,apply,cleanStyle,keep,sectionCues,parseNote};
if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.SongArrangement=api;
})(globalThis);
