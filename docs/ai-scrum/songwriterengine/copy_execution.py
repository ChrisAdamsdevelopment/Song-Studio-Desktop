"""One bounded local contract. Approved rules and public keys are external inputs."""
import hashlib
import json
import subprocess
import time
import uuid
from pathlib import Path


from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fixture_authority import Authority, message
from mission_gate import digest, evaluate_dependencies
from pilot_evaluation import METHOD

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DOC = ROOT/'docs/copywriting-workflow.md'
JS = ROOT/'apps/song-studio-hosted/song_studio_host.js'
PROBE = HERE/'copy_probe.js'
SOURCE = 'ef9fb242eca27c1ebe9a3cc2146f020285221a4de2124ba34f07f6b44750a024'
BASE = '581039ad72c9398d32a37663e75f20d7bfddb004'
OLD = 'Copy excludes'
NEW = 'Copy exclusions'
BUTTON = 'btn("Copy excludes",()=>copy(exclude.value,"Exclude copied"),"quiet")'
HELPER = 'function copy(text,label="Copied"){return navigator.clipboard.writeText(text).then(()=>notice(label))}'
STAGES = ('brief', 'codex', 'gap', 'outline', 'draft', 'edit', 'critique', 'local_release')
HEADINGS = ('Business brief','Customer codex','Gap/intent','Outline','Draft','Edit','Critique','Release')
PREDICATES = ('source_action','inferred_job','compare_neighbor','action_and_object',
              'distinct_options','one_label_only','clipboard_controls','syntax_and_replay')
TTL = 3600


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def scope():
    return dict(version=1, project='SongwriterEngine', tenant='offline',
                task='style.exclude.label', revision=1, source_revision=BASE,
                source=SOURCE, method=METHOD, method_path='docs/copywriting-workflow.md',
                probe=sha(PROBE.read_bytes()), adapter=sha(Path(__file__).read_bytes()),
                environment='fixture', target='local candidate only', ttl=TTL,
                required=dict(zip(STAGES,PREDICATES)), allowed=[OLD,NEW])


def deliver(policy):
    require(policy == scope(), 'unapproved scope or dependency')
    method, source = DOC.read_bytes(), JS.read_bytes()
    require(sha(method)==METHOD and sha(source)==SOURCE, 'source drift')
    lines = method.decode().splitlines()
    rules = [next(line for line in lines if line.startswith(f'{n}. {title}:'))
             for n,title in enumerate(HEADINGS,1)]
    return rules,source


def run_stage(stage, prior, source):
    """Execute an authored microcopy worksheet. No claim of model or human review."""
    text = source.decode()
    if stage=='brief':
        require(text.count(BUTTON)==1 and HELPER in text, 'claim source')
        return dict(audience='creator editing sound', claim='copies the exclusion field',
                    support=[BUTTON,HELPER], limits='No save, generator delivery or pricing promise')
    if stage=='codex':
        return dict(job='Reuse my exclusions separately from the style prompt',
                    objection='Will this copy both fields?', basis='inference from separate controls')
    if stage=='gap':
        require('btn("Copy style"' in text, 'neighbor')
        return dict(current=OLD, neighbor='Copy style', question='Which field will I copy?',
                    finding='Excludes reads like a verb beside the noun style.')
    if stage=='outline':
        return dict(pattern='Copy + field noun', next_step='Paste into the destination field')
    if stage=='draft':
        return dict(options=['Copy exclusions','Copy excluded styles','Copy list'],
                    rejected=['Styles narrows the possible contents.', 'List omits which field.'])
    if stage=='edit':
        label = prior['draft']['options'][0]
        require(label==NEW, 'unsupported wording')
        candidate = source.replace(BUTTON.encode(), BUTTON.replace(OLD,label).encode())
        return dict(before=OLD, after=label, candidate=sha(candidate),
                    rationale='Short action plus object. No promise of sending or saving.',
                    pending='Read aloud, phone fit and creator comprehension need human review.')
    candidate = source.replace(BUTTON.encode(), BUTTON.replace(OLD,NEW).encode())
    require(sha(candidate)==prior['edit']['candidate'], 'candidate mismatch')
    if stage=='critique':
        control = BUTTON.replace(OLD,NEW)
        require(control in candidate.decode() and HELPER in candidate.decode(), 'handler')
        result = subprocess.run(['node',str(PROBE)],input=json.dumps([HELPER,control]),
                                capture_output=True,text=True,check=True,timeout=15)
        return dict(controls=json.loads(result.stdout), subject=sha(candidate),
                    finding='Copies only exclusion text. Failure must suppress success notice.',
                    residual='Exclude copied still uses a singular label. Semantic review pending.')
    subprocess.run(['node','--check'],input=candidate,capture_output=True,check=True,timeout=15)
    return dict(subject=sha(candidate), syntax='pass', deployed=False, human=False)


def expected_trace(policy, run, clock, sign=None, supplied=None):
    rules,source = deliver(policy)
    data = {}
    rows = []
    chain = digest([policy,run])
    last = 0

    def event(kind, role, content):
        nonlocal chain,last
        index = len(rows)
        stamp = clock() if supplied is None else supplied[index]['body']['time']
        require(type(stamp)==int and last<=stamp<=clock()<=stamp+TTL, 'time')
        body = dict(scope=digest(policy),run=run,time=stamp,previous=chain,
                    kind=kind,role=role,content=content)
        if supplied is None:
            row = sign(body,role)
        else:
            row = supplied[index]
            require(digest(row['body'])==digest(body),kind+' content')
            require(sign.valid(row,'copy-v1',role),kind+' signature')
        rows.append(row)
        chain,last = digest(row),stamp

    event('discovered','builder',policy['method_path'])
    event('selected','owner',policy['required'])
    event('retrieved','builder',sha(DOC.read_bytes()))
    event('delivered','builder',digest(rules))
    for index,stage in enumerate(STAGES):
        role = 'observer' if index>=6 else 'builder'
        call = dict(stage=stage, invocation=run+'/'+stage, rule=digest(rules[index]),
                    inputs=[SOURCE,METHOD,digest(data)], predicate=PREDICATES[index])
        event('invoke',role,call)
        data[stage] = run_stage(stage,data,source)
        event('output',role,dict(call,output=data[stage]))
    event('linked','observer',data['edit']['candidate'])
    event('reviewed','observer',dict(check='deterministic only',results=digest(data)))
    return rows,source.replace(BUTTON.encode(),BUTTON.replace(OLD,NEW).encode())


def generate(folder, clock=time.time_ns):
    folder.mkdir(exist_ok=False)
    keys = {r:Ed25519PrivateKey.generate() for r in ('builder','owner','observer')}
    registry = {r:k.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
                for r,k in keys.items()}
    def sign(body,role):
        return dict(body=body,signature=keys[role].sign(message('copy-v1',body)).hex())
    policy = scope()
    run = uuid.uuid4().hex
    rows,candidate = expected_trace(policy,run,lambda:clock()//10**9,sign)
    write(folder/'trace.json',dict(policy=policy,run=run,rows=rows))
    write(folder/'public.json',registry)
    (folder/'candidate.js').write_bytes(candidate)
    return digest([registry,policy,run])


def write(path,item):
    path.write_bytes((json.dumps(item,indent=2,sort_keys=True)+'\n').encode())


def verify(folder,pin,now):
    result = dict(complete=False,production_verified=False,human_accepted=False,
                  improvement='UNMEASURED',semantic_review='PENDING',launch_authorized=False)
    try:
        public = json.loads((folder/'public.json').read_bytes())
        trace = json.loads((folder/'trace.json').read_bytes())
        require(set(trace)=={'policy','run','rows'},'unexpected claim')
        policy,run = trace['policy'],trace['run']
        require(digest([public,policy,run])==pin,'external pin')
        authority = Authority({r:Ed25519PublicKey.from_public_bytes(bytes.fromhex(v))
                               for r,v in public.items()},[])
        rows,candidate = expected_trace(policy,run,lambda:now,authority,trace['rows'])
        require(rows==trace['rows'],'extra events')
        require((folder/'candidate.js').read_bytes()==candidate,'artifact changed')
        criteria = {'copy':policy}
        approved = dict(mission_id=run,objective=policy['target'],criteria=criteria,
                        dependencies={'copy':['trace.json','public.json']})
        mission = dict(mission_id=run,objective=policy['target'],
                       deliverables=[dict(id='copy',acceptance=policy)])
        review = dict(mission_id=run,deliverable='copy',decision='accept',
                      reviewer='offline deterministic replay',criterion_sha256=digest(policy),
                      artifacts=[dict(path='candidate.js',sha256=sha(candidate))],
                      dependencies=[dict(path=name,sha256=sha((folder/name).read_bytes()))
                                    for name in approved['dependencies']['copy']])
        result.update(evaluate_dependencies(folder,mission,approved,{'copy':review},required={'copy'}))
        result['accepted_scope']='local deterministic checks only' if result['complete'] else None
    except (ValueError,KeyError,IndexError,TypeError,AttributeError,StopIteration,
            OSError,subprocess.SubprocessError) as exc:
        result['errors']=[str(exc) or type(exc).__name__]
    return result
