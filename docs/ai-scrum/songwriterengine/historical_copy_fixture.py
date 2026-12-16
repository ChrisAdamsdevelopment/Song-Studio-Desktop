"""Test-only reconstruction of the frozen copy experiment, not current app input."""
import hashlib
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import copy_execution as original

BASE = original.BASE
ROOT = original.ROOT

def install(case, *modules):
    temp = TemporaryDirectory(prefix="swe-historical-copy-")
    case.addClassCleanup(temp.cleanup)
    target = Path(temp.name)
    for ext in ("js", "css"):
        name = "song_studio_host." + ext
        data = subprocess.check_output(
            ["git", "show", BASE + ":apps/song-studio-hosted/" + name], cwd=ROOT)
        (target / name).write_bytes(data)
        if ext == "js" and hashlib.sha256(data).hexdigest() != original.SOURCE:
            raise RuntimeError("historical copy source hash changed")
    source = target / "song_studio_host.js"
    for module in modules:
        guard = patch.object(module, "JS", source)
        guard.start()
        case.addClassCleanup(guard.stop)
    return source
