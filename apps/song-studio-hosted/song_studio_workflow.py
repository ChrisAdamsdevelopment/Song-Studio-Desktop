"""Versioned song craft contracts; no provider or filesystem access."""
import difflib
import re

STAGES = ("intent", "concept", "identity", "plan")
TOPICS = {
    "semantic": ("meaning", "narrator", "emotion"),
    "originality": ("specificity", "cliche", "reference_leakage"),
    "prosody": ("stress", "breath", "rhyme"),
    "cross_field": ("field_allocation", "audible_direction", "contradictions"),
}
TEXT = {"type": "string", "minLength": 1, "maxLength": 8000}
TEXTS = {"type": "array", "items": TEXT, "maxItems": 80}

def obj(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}

SCHEMAS = {
    "intent": obj(dict(objective=TEXT, audience=TEXT, emotional_posture=TEXT, keep=TEXTS, avoid=TEXTS, assumptions=TEXTS)),
    "concept": obj(dict(premise=TEXT, narrator=TEXT, belief=TEXT, evidence={**TEXTS,"minItems":1}, contradiction=TEXT, stakes=TEXT, turn=TEXT, subtext=TEXT, resolution=TEXT)),
    "identity": obj(dict(voice=TEXT, diction=TEXT, perspective=TEXT, time=TEXT, imagery=TEXT, rhythm=TEXT,
                         influences={"type":"array","maxItems":20,"items":obj(dict(function=TEXT,traits=TEXT,source=TEXT))})),
    "plan": obj(dict(sections={"type":"array","minItems":1,"maxItems":40,"items":obj(dict(label=TEXT,purpose=TEXT,energy=TEXT,delivery=TEXT))},
                     hook_strategy=TEXT,rhyme_strategy=TEXT,performance=TEXT,contrast=TEXT,
                     branches={"type":"array","minItems":1,"maxItems":6,"items":obj(dict(name=TEXT,direction=TEXT))},
                     single_branch_reason={"type":"string","maxLength":8000})),
}
FINDING_SCHEMA = obj(dict(topic=TEXT,quote=TEXT,observation=TEXT,action=TEXT))
FEEDBACK_SCHEMA = obj(dict(liked=TEXTS,change=TEXTS,keep=TEXTS,notes={"type":"string","maxLength":8000}))
OUTCOME_SCHEMA = obj(dict(status={"type":"string","enum":["creator_reported"]},description=TEXT,reference={"type":"string","maxLength":4000}))
REVISION_MODES = ("proofreading","minimal","phonetic-prosodic","meaning-preserving","compression","structural","stylistic","reinterpretation","melody-constrained","experimental")


def check_schema(value, schema, path="payload"):
    typ=schema["type"]
    if typ=="object":
        if not isinstance(value,dict) or set(value)!=set(schema["properties"]):
            raise ValueError(path+": exact fields required: "+", ".join(schema["properties"]))
        for key,child in schema["properties"].items():check_schema(value[key],child,path+"."+key)
    elif typ=="array":
        if not isinstance(value,list) or not schema.get("minItems",0)<=len(value)<=schema.get("maxItems",100):
            raise ValueError(path+": invalid list length")
        for i,item in enumerate(value):check_schema(item,schema["items"],path+"["+str(i)+"]")
    elif typ=="string":
        if not isinstance(value,str) or len(value)>schema.get("maxLength",8000) or (schema.get("minLength",0)>0 and not value.strip()):
            raise ValueError(path+": nonempty bounded text required")
        if "enum" in schema and value not in schema["enum"]:raise ValueError(path+": invalid value")
    else:raise ValueError("unknown schema type")


def required_stages(mode):return tuple(s for s in STAGES if mode not in ("style","instrumental") or s!="concept")
def required_reviews(mode):return ("originality","cross_field") if mode in ("style","instrumental") else tuple(TOPICS)


def workflow_contract():
    return {
        "version":"song-studio/0.2",
        "stage_order":list(STAGES),"stage_schemas":SCHEMAS,
        "review_topics":TOPICS,"review_finding_schema":FINDING_SCHEMA,
        "review_recommendations":["retain","revise"],"feedback_schema":FEEDBACK_SCHEMA,"outcome_schema":OUTCOME_SCHEMA,
        "revision_modes":REVISION_MODES,"compression_metrics":["words","lines"],
        "style_only":{"stages":required_stages("style"),"reviews":required_reviews("style"),"concept":"not_applicable: no lyrics are requested"},
        "instrumental":{"stages":required_stages("instrumental"),"reviews":required_reviews("instrumental"),"concept":"not_applicable: instrumental production cues, no sung words"},
        "branch_rule":"Provide materially different branches or one branch with a concrete reason. Variants are optional; no forced rewrite of a focused edit.",
        "stage_status_semantics":"recorded means schema-checked attributed creative evidence, not proof of artistic truth. Required artifacts and exact review anchors are checked by code. All judgments remain attributed.",
        "role_policy":{"writer":"current conversation assistant, model recorded if known","critic":"separate reviewer/context when available; self-review disclosed","model_selection":"No provider is selected by reputation or inventory alone. External provider routing remains unavailable until role benchmarks and per-call authorization.","independence":"caller-declared only, never runtime-verified"},
        "review_rules":"Quote literal candidate text, cover every required topic, explain observed effect and action. A revise recommendation blocks this candidate; submit an actual revision, then review it anew.",
        "audio_fit":"Prosody is textual judgment. Exact melody alignment and duration remain unknown without separately verified timing/audio evidence; this runtime does not analyze audio.",
        "prohibited_claims":["artistically approved from hard checks","verified independent reviewer from caller name","audio aligned without analysis","Suno generated without provider receipt"],
        "fourteen_stage_mapping":{
            "intent":"intent","semantic concept":"concept","stylistic DNA":"identity","composition plan":"plan",
            "candidate branches":"plan.branches and separate candidates","lyrics":"submit actual candidate artifact",
            "semantic validation":"semantic review","originality validation":"originality review","prosody validation":"prosody review",
            "deterministic constraints":"automatic candidate checks","targeted revision":"parent candidate and generated diff",
            "selection":"explicit creator declaration bound to exact package hash","standalone Suno translation":"six style components plus cross_field review",
            "knowledge capture":"private feedback and outcome events; canonical promotion remains separately reviewed"},
        "founder_method_enforcement":{
            "schema":"songwriterengine-method-enforcement/1",
            "rule":"A technique being retrieved does not prove it was applied; candidate evaluation records retrieved, declared, and deterministically corroborated techniques while separating deterministic checks, attributed model critique, and actual listening evidence.",
        },
    }


def revision_diff(source, candidate):
    before=source.splitlines();after=candidate.splitlines()
    return {"source_lines":len(before),"candidate_lines":len(after),
            "unified":"\n".join(difflib.unified_diff(before,after,fromfile="source",tofile="candidate",lineterm=""))}


def scope_check(source,candidate,editable):
    if editable is None:return True,[]
    # Fixed line positions remove ambiguous alignments of repeated lines. This is
    # intentionally an explicit line-edit contract, not a semantic edit detector.
    before=source.splitlines();after=candidate.splitlines()
    if len(before)!=len(after):return False,["Line-scoped edits must preserve the line count; start a structural run for insertions/deletions."]
    bad=[i+1 for i,(a,b) in enumerate(zip(before,after)) if a!=b and i+1 not in editable]
    return not bad,bad


def lyric_observations(text):
    rows=[]
    for i,line in enumerate(text.splitlines(),1):
        if not line.strip() or re.fullmatch(r"\s*\[[^\]\r\n]+\]\s*",line):continue
        tokens=re.findall(r"[^\W_]+(?:['\u2019][^\W_]+)*",line,re.UNICODE)
        # Word groups and line lengths are measurable; syllables/stress are not
        # guessed by an English-only heuristic for multilingual/rap writing.
        rows.append({"line":i,"text":line,"words":len(tokens),"end_word":tokens[-1] if tokens else ""})
    return {"lines":rows,"alignment_status":"unknown","syllable_counts":"not_measured","stress":"requires attributed performance review","breath":"requires delivery-aware review"}
