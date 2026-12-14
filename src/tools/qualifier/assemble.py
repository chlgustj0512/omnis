"""Compile the existing quantity reader and the opt-in exclusion checker together."""
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXE = ROOT / "output/board-0.23/release/omnis.exe"
BUILD = ROOT / "build/qualifier"
BASE = HERE.parent / "basis/수량표현.omni"
SRC = HERE / "적용범위.omni"


def build(dest=BUILD):
    if sha256(EXE.read_bytes()).hexdigest() != "efe87f9a35d8996c588d524215a3586bde469b031e501f0584bcf6722135f848":
        raise ValueError("E_COMPILER")
    dest.mkdir(parents=True, exist_ok=True)
    source = dest / SRC.name
    blob = BASE.read_bytes().rstrip() + b"\n\n" + SRC.read_bytes()
    if not source.exists() or source.read_bytes() != blob:
        source.write_bytes(blob)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        image = Path(tmp) / "적용범위.obc"
        subprocess.run([EXE,"build",source,image],check=True,timeout=60,stdout=subprocess.PIPE)
        raw = image.read_bytes()
    result = dest / image.name
    if not result.exists() or result.read_bytes() != raw:
        result.write_bytes(raw)
    return sha256(raw).hexdigest()



def files(dest):
    from importlib.util import module_from_spec, spec_from_file_location
    spec=spec_from_file_location("quantity_kit",HERE.parent/"basis/assemble.py")
    kit=module_from_spec(spec)
    spec.loader.exec_module(kit)
    data=kit.files(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        folder=Path(d)
        fingerprint=build(folder)
        for ext in ("omni","obc"):
            p=folder/("적용범위."+ext)
            data[p.name]=p.read_bytes()
    data["qualifier_reader.py"]=(f'EXPECTED="{fingerprint}"\n'.encode()+(HERE/"reader.py").read_bytes())
    source=data["omnis_anchors.py"].decode()
    source=kit.replace(source,"import omnis_phrases as ph","import omnis_phrases as ph\nimport qualifier_reader as guard")
    source=kit.replace(source,'    r=ph.review(folder,frame["clean"],image,invoke)',"""    qualification=guard.qualify(folder,frame,request,meta,invoke,guard.IMAGE,ph)
    if qualification:
        if qualification["status"]!="qualified":
            return qualification
        frame=dict(frame,clean=qualification["clean"])
    r=ph.review(folder,frame["clean"],image,invoke)""")
    source=kit.replace(source,'    evidence=dict(request=request,source=source)',"""    evidence=dict(request=request,source=source)
    if qualification:
        guard.confirm(qualification["condition"],r["intent"],row)
        evidence["condition"]=qualification["condition"]""")
    data["omnis_anchors.py"]=source.encode()
    return data


def stage():
    BUILD.mkdir(exist_ok=True,parents=True)
    data=files(BUILD)
    for name,raw in data.items():
        path=BUILD/name
        if not path.exists() or path.read_bytes()!=raw:
            path.write_bytes(raw)
    return sha256(data["적용범위.obc"]).hexdigest()


if __name__ == "__main__":
    print(stage())
