"""Explicit one-time private Render workspace import; no network-facing bypass."""
import base64,gzip,io,json,os
from pathlib import Path
from song_studio_host_store import Workspace,MAX_BYTES
from song_studio import sha
SECRET=Path("/etc/secrets/song-studio-import.b64")
def main():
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
