"""Compile the existing quantity reader and the opt-in quote entry point together."""
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXE = ROOT / "output/board-0.23/release/omnis.exe"
BUILD = ROOT / "build/quote"
BASE = HERE.parent / "basis/수량표현.omni"
SRC = HERE / "인용검사.omni"


def build(dest=BUILD):
    if sha256(EXE.read_bytes()).hexdigest() != "efe87f9a35d8996c588d524215a3586bde469b031e501f0584bcf6722135f848":
        raise ValueError("E_COMPILER")
    dest.mkdir(parents=True, exist_ok=True)
    source = dest / SRC.name
    blob = BASE.read_bytes().rstrip() + b"\n\n" + SRC.read_bytes()
    if not source.exists() or source.read_bytes() != blob:
        source.write_bytes(blob)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        image = Path(tmp) / "인용검사.obc"
        subprocess.run([EXE,"build",source,image],check=True,timeout=60,stdout=subprocess.PIPE)
        raw = image.read_bytes()
    result = dest / image.name
    if not result.exists() or result.read_bytes() != raw:
        result.write_bytes(raw)
    return sha256(raw).hexdigest()


if __name__ == "__main__":
    print(build())
