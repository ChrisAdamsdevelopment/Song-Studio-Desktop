"""Explicit one-time private Render workspace import; no network-facing bypass."""
import base64,gzip,io,json,os
from pathlib import Path
from song_studio_host_store import Workspace,MAX_BYTES
from song_studio import sha
SECRET=Path("/etc/secrets/song-studio-import.b64")
RESEARCH_SECRET=Path("/etc/secrets/song-studio-research.b64")
def read_research():
    envelope=json.loads(RESEARCH_SECRET.read_text(encoding="utf-8"))
    if set(envelope)!={"sha256","gzip"}:raise ValueError("Invalid research envelope")
    raw=base64.b64decode(envelope["gzip"],validate=True)
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:body=f.read(2*1024*1024+1)
    if len(body)>2*1024*1024:raise ValueError("Research envelope too large")
    batch=json.loads(body)
    if sha(batch)!=envelope["sha256"]:raise ValueError("Research checksum mismatch")
    return batch

def main():
    if RESEARCH_SECRET.is_file():
        if SECRET.is_file():raise ValueError("Research and workspace imports must be separate")
        from song_studio_research_import import merge_research
        ws=Workspace(os.environ["SONG_STUDIO_DATABASE_URL"],os.environ["SONG_STUDIO_OWNER_SUB_SHA256"])
        receipt=merge_research(ws,read_research())
        print("SONG_STUDIO_PRIVATE_RESEARCH_VERIFIED",json.dumps(receipt),flush=True)
        return
    if not SECRET.is_file():return
    envelope=json.loads(SECRET.read_text(encoding="utf-8"))
    raw=base64.b64decode(envelope["gzip"],validate=True)
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
        body=f.read(MAX_BYTES+1)
    if len(body)>MAX_BYTES:raise ValueError("Import exceeds workspace limit")
    bundle=json.loads(body)
    if sha(bundle)!=envelope["sha256"]:raise ValueError("Import checksum mismatch")
    ws=Workspace(os.environ["SONG_STUDIO_DATABASE_URL"],os.environ["SONG_STUDIO_OWNER_SUB_SHA256"])
    result=ws.import_bundle(bundle)
    if sha(ws.export_bundle())!=envelope["sha256"]:raise RuntimeError("Imported checksum mismatch")
    print("SONG_STUDIO_PRIVATE_IMPORT_VERIFIED",json.dumps(result),flush=True)
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("Song Studio import failed:",type(e).__name__,flush=True)
        raise SystemExit(1)
