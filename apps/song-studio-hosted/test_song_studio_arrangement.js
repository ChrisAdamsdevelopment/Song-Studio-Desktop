const test=require("node:test"),assert=require("node:assert/strict"),A=require("./song_studio_arrangement.js");
const lyrics="[Intro]\n[Verse 1]\nOne line\n[Chorus]\n[Chorus]\n[Outro]";
const plan={bpm:150,meter:"4/4",target:150,source:"lyrics",rows:A.sections(lyrics).map((label,i)=>({label,bars:[8,32,24,24,8][i]}))};
test("actual musical duration and overrun",()=>{let r=A.calculate(plan);assert.equal(r.bars,96);assert.ok(Math.abs(r.seconds-153.6)<1e-9);assert.equal(r.maxBars,93);assert.equal(r.overrunBars,3);assert.equal(A.timeLabel(r.seconds),"2:34")});
test("compound meter dotted-quarter pulse",()=>assert.ok(Math.abs(A.calculate({...plan,meter:"6/8"}).seconds-76.8)<1e-9));
test("ordered repeated section tags",()=>assert.deepEqual(A.sections(lyrics),["Intro","Verse 1","Chorus","Chorus","Outro"]));
test("reject stale structure and reconcile occurrences",()=>{let changed=lyrics.replace("[Verse 1]","[Bridge]");assert.throws(()=>A.apply("Rock",plan,changed),/Sync/);assert.equal(A.stale("",plan),true);assert.deepEqual(A.rowsFor(A.sections(changed),plan.rows).map(x=>x.bars),[8,8,24,24,8])});
test("preserve existing style, persist and replace idempotently",()=>{let s=A.apply("Rock; grit, 150 BPM",plan,lyrics);assert.ok(s.startsWith("Rock; grit, 150 BPM; "));assert.deepEqual(A.saved(s).rows,plan.rows);assert.equal(A.apply(s,plan,lyrics),s);let r=A.apply(s,{...plan,target:160},lyrics);assert.equal(r.match(/Arrangement plan:/g).length,1);assert.equal(A.saved(r).target,160)});
test("no silent overflow or conflicting instructions",()=>{assert.throws(()=>A.apply("x".repeat(990),plan,lyrics),/1000/);assert.throws(()=>A.apply("Rock 120 BPM",plan,lyrics),/different tempo/);assert.throws(()=>A.apply("Rock 140 to 150 BPM",plan,lyrics),/range/);assert.throws(()=>A.apply("Rock 3/4",plan,lyrics),/time signature/)});
test("bad inputs and duplicate notes fail closed",()=>{assert.throws(()=>A.calculate({...plan,bpm:0}));assert.throws(()=>A.calculate({...plan,rows:[]}));assert.throws(()=>A.calculate({...plan,rows:[{label:"Verse",bars:1.5}]}));assert.throws(()=>A.saved("Arrangement plan: broken"));let note=A.format(plan);assert.throws(()=>A.saved(note+"; "+note),/Multiple/)});

test("new plan stores separately and keeps actual musical direction",()=>{
 const lyrics="[Build]\n[Breakdown]\n[Outro]";
 const p={bpm:160,meter:"4/4",target:30,source:"lyrics",rows:[{label:"Build",bars:4},{label:"Breakdown",bars:12},{label:"Outro",bars:4}]};
 const before="Deathcore; low guitar attacks lock with kick; 160 BPM";
 const old=A.apply(before,p,lyrics);
 const next=A.keep(old,p,lyrics);
 assert.equal(next.style,before+"; 4/4");
 assert.equal(A.parseNote(next.arrangement_note).seconds,30);
 assert.equal(A.cleanStyle(old),before);
 assert.equal(A.keep(next.style,p,lyrics).style,next.style);
 assert.equal(A.sectionCues(p),"[Build]\n[Arrangement: 4 bars]\n\n[Breakdown]\n[Arrangement: 12 bars]\n\n[Outro]\n[Arrangement: 4 bars]");
 assert.throws(()=>A.cleanStyle("Rock; Arrangement plan: invalid"),/format/);
 assert.throws(()=>A.keep("Rock 140 BPM",p,lyrics),/tempo/);
 assert.throws(()=>A.keep(before,p,lyrics.replace("Build","Intro")),/Sync/);
});
test("new arrangement need not consume prompt limit",()=>{
 const p={bpm:160,meter:"4/4",target:60,source:"manual",rows:Array.from({length:40},(_,i)=>({label:"Section "+(i+1),bars:1}))};
 const raw="160 BPM, 4/4; "+"x".repeat(980);
 assert.ok(raw.length<=1000);
 const result=A.keep(raw,p,"");
 assert.equal(result.style,raw);assert.ok(result.arrangement_note.length>500);
});
