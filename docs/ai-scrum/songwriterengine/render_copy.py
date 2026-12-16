"""Loopback-only disposable fixture. No remote backend or customer data."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import json,time
from hashlib import sha256
A=Path(__file__).resolve().parents[3]/'apps/song-studio-hosted'
BOOT="""
token='fixture';project={title:'Example',lyrics:'',style:'folk',exclude:'no brass'};run={run_id:'fixture'};
$('page').replaceChildren();
let calls=[];
call=async (name,args)=>{calls.push([name,args]);return {run_id:'fixture'}};
const task=location.search.slice(1);
function record(action){
 const node=task==='style'?[...document.querySelectorAll('button')].find(b=>b.textContent==='Copy exclusions'):document.querySelector('.heading p');
 const rect=node.getBoundingClientRect();
 const row={task,action,width:innerWidth,height:innerHeight,label:node.textContent,
 fit:rect.left>=0&&rect.right<=innerWidth&&document.documentElement.scrollWidth<=innerWidth,
 browser:navigator.userAgent};
 fetch('/result',{method:'POST',body:JSON.stringify(row)}).then(()=>notice('Recorded: '+action));
}
go=hash=>{if(hash==='#song/fixture/style'&&calls.length===2&&calls[0][0]==='start_song'&&calls[1][0]==='save_song_working_copy'&&calls[1][1].lyrics===''&&calls[1][1].style==='')record('empty-style-route')};
if(task==='new'){newSong()}else{
 style();
 const target=[...document.querySelectorAll('button')].find(b=>b.textContent==='Copy exclusions');
 const test=document.createElement('textarea');test.placeholder='Paste to verify';
 target.parentElement.append(test);
 let clicked=false;
 target.addEventListener('click',e=>clicked=e.isTrusted);
 test.addEventListener('paste',e=>{e.preventDefault();if(clicked&&e.isTrusted&&e.clipboardData.getData('text/plain')==='no brass'&&$('notice').textContent==='Exclude copied'){test.value='Verified';record('clipboard-roundtrip')}});
 target.scrollIntoView({block:'center'});
}
"""
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        p=urlsplit(self.path)
        if p.path=='/':
            name,size=p.query.split('-')
            w,h=(390,844) if size=='phone' else (1280,800)
            data=f'<body style="margin:0"><iframe style="border:none" width="{w}" height="{h}" src="/page?{name}"></iframe>'.encode()
            typ='text/html'
        elif p.path=='/page':
            data=(A/'song_studio_host.html').read_bytes().replace(b'/studio.js',b'/studio.js?'+p.query.encode())
            typ='text/html'
        elif p.path=='/studio.js' and p.query in ('style','new'):
            raw=Path(p.query+'.js').read_bytes()
            data=raw.replace(b'safe(start)();',BOOT.encode())
            typ='text/javascript'
        elif p.path in ('/studio.css','/studio-arrangement.js'):
            data=(A/('song_studio_host.css' if p.path.endswith('css') else 'song_studio_arrangement.js')).read_bytes()
            typ='text/css' if p.path.endswith('css') else 'text/javascript'
        else:
            self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type',typ+'; charset=utf-8')
        self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def do_POST(self):
        if self.path!='/result' or self.headers.get('Origin')!='http://127.0.0.1:8361':
            self.send_error(403);return
        row=json.loads(self.rfile.read(min(int(self.headers['Content-Length']),3000)))
        if row['task'] not in ('new','style'):self.send_error(400);return
        row.update(at=int(time.time()),candidate=sha256(Path(row['task']+'.js').read_bytes()).hexdigest(),
                   harness=sha256(Path(__file__).read_bytes()).hexdigest(),
                   css=sha256((A/'song_studio_host.css').read_bytes()).hexdigest())
        with open('observations.jsonl','a') as f:print(json.dumps(row),file=f)
        self.send_response(204);self.end_headers()
if __name__=='__main__':
    HTTPServer(('127.0.0.1',8361),Handler).serve_forever()
