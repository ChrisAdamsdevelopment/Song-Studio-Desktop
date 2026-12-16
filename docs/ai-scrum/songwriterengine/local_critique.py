"""Optional offline review collection. Never called by validation or tests."""
import json,time,http.client
from pathlib import Path
from copy_execution import digest,sha

MODEL='qwen3:1.7b'
CONTEXT={
 'style': 'Next to Copy style. Field Exclude (optional), placeholder Sounds or traits you do not want. Creator wants to reuse exclusions separately. Clipboard roundtrip copied only that field. Success notice Exclude copied.',
 'new':'New song heading. Song title and idea optional. Selector Where do you want to begin? Lyrics, Style, Overview. Create song saves empty lyrics and style then routes to selection. Creator has a rough idea. Style route confirmed with fixture backend.'}


def prompt(row):
    return ('Act as an independent UX copy critic. Judge clarity, consistency with nearby controls, '
            'factual accuracy and fit to the creator task. State one concrete risk. Do not claim owner '
            'approval or live testing. End with ACCEPT or REVISE for this offline wording. Under 110 words. '
            +CONTEXT[row['task']]+' Candidate SHA256 '+row['candidate']+' Text: '+row['label'])


def collect(folder,name):
    data=json.loads((folder/(name+'.json')).read_bytes())
    row=data['rows'][0]
    request=dict(model=MODEL,think=False,stream=False,prompt=prompt(row),
                 options=dict(temperature=0,num_predict=280,num_ctx=1024,num_thread=2,num_gpu=0),keep_alive=0)
    conn=http.client.HTTPConnection('127.0.0.1',11434,timeout=240)
    conn.request('GET','/api/tags')
    models=json.loads(conn.getresponse().read())['models']
    identity=next(m['digest'] for m in models if m['name']==MODEL and m['digest'].startswith('8f68893c685c'))
    conn.request('POST','/api/generate',json.dumps(request),{'Content-Type':'application/json'})
    response=conn.getresponse()
    if response.status!=200: raise RuntimeError(response.status,response.read()[:300])
    reply=json.loads(response.read())
    reply.pop('context',None)
    result=dict(model_digest=identity,request=request,reply=reply,record=digest(data),
                candidate=row['candidate'],at=int(time.time()))
    with (folder/(name+'-review.json')).open('x',encoding='utf8') as f:
        json.dump(result,f,indent=2)
    print(name,digest(result),reply['response'],flush=True)

if __name__=='__main__':
    import sys
    for name in ('retained','transfer'):
        collect(Path(sys.argv[1]),name)
