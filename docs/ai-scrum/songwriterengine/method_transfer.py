"""Local copy method adapter. Policy and receipt pins come from the trusted caller."""
import json
import subprocess
import time
from copy_execution import DOC, JS, SOURCE, METHOD, STAGES, HEADINGS, sha, digest, require

REV = 'b2301c6d685c43c685113f31d7db6b7ff1322788'
TASK = dict(task='new-song.orientation', revision=1, source=SOURCE, base=REV,
            project='SongwriterEngine', tenant='fixture', environment='offline',
            old='Start with a lyric, a sound, or an idea.', limit=125,
            needs=['how to begin','starting view choice','no generated content promise'],
            method=METHOD, stages=list(STAGES))
LABEL = dict(TASK,task='style.exclude.label',old='Copy excludes',limit=28,
             needs=['copy action','exclusion field only','no sending or saving promise'])


def retrieve(task):
    raw = DOC.read_bytes()
    require(sha(raw)==task['method']==METHOD and sha(JS.read_bytes())==task['source']==SOURCE,
            'method or source drift')
    lines = raw.decode().splitlines()
    return [next(x for x in lines if x.startswith(f'{n}. {h}:'))
            for n,h in enumerate(HEADINGS,1)]


def apply(task,text):
    require(isinstance(text,str) and 0<len(text.strip())<=task['limit']
            and not any(c in text for c in ['"',chr(92),chr(10),chr(13)]),'unsafe copy')
    source=JS.read_bytes()
    old=task['old'].encode()
    require(sha(source)==task['source'] and source.count(old)==1 and text.encode()!=old,'anchor')
    result=source.replace(old,text.encode())
    subprocess.run(['node','--check'],input=result,check=True,capture_output=True,timeout=15)
    return result


def step(task,trace,output,stamp=None):
    rules=retrieve(task)
    index=len(trace)
    stage=STAGES[index]
    event=dict(stage=stage,rule=sha(rules[index].encode()),scope=digest(task),
               inputs=digest([task['source'],trace]),output=output,
               at=int(time.time()) if stamp is None else stamp)
    trace.append(event)
    return event


def observe(task,text,rows,now):
    from pathlib import Path
    from copy_review import critique
    candidate=sha(apply(task,text))
    require(len(rows)==2,'both viewports required')
    key,action=('new','empty-style-route') if task==TASK else ('style','clipboard-roundtrip')
    for row,(width,height) in zip(rows,[(1280,800),(390,844)]):
        require(row['candidate']==candidate and row['task']==key and row['label']==text,
                'wrong rendered subject')
        require((row['width'],row['height'])==(width,height) and row['fit'] is True
                and 'HeadlessChrome/' in row['browser'] and row['action']==action,'environment')
        require(row['css']==sha(JS.with_suffix('.css').read_bytes())
                and row['harness']==sha(Path(__file__).with_name('render_copy.py').read_bytes()),
                'render dependencies')
        require(type(row['at'])==int and 0<=now-row['at']<=3600,'expired observation')
    return critique(task,text,candidate,rows)


def finish(task,trace,rows):
    text=trace[5]['output']['text']
    now=int(time.time())
    verdict=observe(task,text,rows,now)
    step(task,trace,verdict)
    step(task,trace,dict(candidate=verdict['subject'],renders=digest(rows),target='offline'))
    return dict(task=task,trace=trace,rows=rows)


def validate(task,record,pin,now):
    require(task in (TASK,LABEL) and record['task']==task,'wrong task')
    require(digest(record)==pin,'receipt changed')
    trace=record['trace']
    require(len(trace)==8,'missing stage')
    replay=[]
    for entry in trace:
        require(entry['output'] and type(entry['at'])==int and 0<=now-entry['at']<=3600,
                'missing output or expired stage')
        require(not replay or replay[-1]['at']<=entry['at'],'ordering')
        require(step(task,replay,entry['output'],entry['at'])==entry,'stage chain')
    options=trace[4]['output']
    edit=trace[5]['output']
    require(isinstance(options,list) and len(set(options))>=2 and edit['text'] in options
            and edit['why'].strip(),'draft linkage')
    rows=record['rows']
    verdict=observe(task,edit['text'],rows,now)
    require(trace[5]['at']<=rows[0]['at']<=rows[1]['at']<=trace[6]['at'],'render chronology')
    require(verdict==trace[6]['output'] and not verdict['problems'],'semantic evidence')
    require(trace[7]['output']==dict(candidate=verdict['subject'],renders=digest(rows),
                                      target='offline'),'release evidence')
    return verdict


def check_critique(record,review,review_pin,now):
    from local_critique import MODEL,prompt
    require(digest(review)==review_pin and review['record']==digest(record),'untrusted findings')
    row=record['rows'][0]
    require(review['candidate']==row['candidate'] and review['request']['prompt']==prompt(row),
            'wrong candidate review')
    require(record['rows'][1]['at']<=review['at']<=now<=review['at']+3600,'expired critique')
    reply=review['reply']
    require(review['model_digest'].startswith('8f68893c685c') and
            review['request']['model']==reply['model']==MODEL and reply['done'] is True
            and reply['done_reason']=='stop','incomplete critique')
    conclusion=reply['response'].strip().rstrip('.* ').split()[-1].strip('*')
    require(conclusion in ('ACCEPT','REVISE'),'ambiguous critique')
    body=reply['response'].lower()
    require(len(body.split())>=10 and 'risk' in body,'missing substantive critique')
    if 'raw' in review:
        raw=review['raw']
        require(raw['raw']['response']==reply['response'] and raw['record']==review['record']
                and raw['candidate']==review['candidate'] and raw['prompt']==prompt(row)
                and raw['raw']['metadata']['stopReason']=='eogToken','raw review drift')
    # Conservative triage only. An unresolved negative finding needs adjudication.
    concerns=('unclear','ambiguous','lacks clarity','misleading','inaccurate',
              'inconsistent','unsupported','unusable','confusing','incorrect')
    if conclusion=='ACCEPT' and any(term in body for term in concerns):
        return 'CONFLICTED'
    return conclusion


def retained(folder,record,now):
    from copy_execution import verify
    trace=(folder/'trace.json').read_bytes()
    require(sha(trace)==record['trace_sha']=='8c6358daf176db74cb80a34b1210c6b95d6af3831f323553c37aaf6c70fa2d81',
            'wrong historical trace')
    subject=sha((folder/'candidate.js').read_bytes())
    require(subject==record['rows'][0]['candidate'],'changed retained artifact')
    review=observe(LABEL,record['rows'][0]['label'],record['rows'],now)
    require(review==record['review'] and not review['problems'],'retained review mismatch')
    original=verify(folder,'0b2e310e5bb2258e6c437923b07620335a8ae5c20594c3e87f28adc38631675d',now)
    return review,original
