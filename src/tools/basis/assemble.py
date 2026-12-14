"""Stage a separate opt-in editor. The archived editors and their hashes stay intact."""
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
TOOLS=HERE.parent
ROOT=TOOLS.parents[1]
EXE=ROOT/"output/board-0.23/release/omnis.exe"
CORE=ROOT/"output/phrases-0.23"
BUILD=ROOT/"build/basis"
SRC=HERE/"수량표현.omni"
MODULES=("omnis_anchors","omnis_successor","omnis_phrases","omnis_checked_alternatives",
         "omnis_choices","omnis_intent","omnis_review_intent","omnis_alternatives",
         "omnis_quantities","project_labels")
INPUTS={m+".py":TOOLS/(m+".py") for m in MODULES}
INPUTS["omnis_rebind.py"]=TOOLS/"omnis_rebind.py"
INPUTS.update({k+".obc":CORE/(k+".obc") for k in ("근거확장","구절검사","후보판정")})
INPUTS["omnis.exe"]=EXE


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def replace(s,old,new):
    if s.count(old)!=1:
        raise RuntimeError("Editor source changed")
    return s.replace(old,new)


def files(dest):
    if sha(EXE)!="efe87f9a35d8996c588d524215a3586bde469b031e501f0584bcf6722135f848":
        raise ValueError("E_COMPILER")
    if sha(INPUTS["omnis_phrases.py"])!="406f3fdf5307ac9c171dedd8fca8b96f341d2f61e534eabe8d97e7407ccc4489":
        raise ValueError("E_READER")
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        image=Path(d)/"수량표현.obc"
        subprocess.run([EXE,"build",SRC,image],check=True,timeout=60,stdout=subprocess.PIPE)
        bundle={k:p.read_bytes() for k,p in INPUTS.items()}
        # Same narrow, read-only helper used in the standalone phrase kit.
        helper=bundle["omnis_rebind.py"].split(b"\ndef only_change(",1)[1].split(b"\ndef native_text(",1)[0]
        bundle["omnis_rebind.py"]=(b"from copy import deepcopy\nfrom omnis_intent import wire\n"
            b"def require(ok,code):\n    if not ok:raise ValueError(code)\n\ndef only_change("+helper)
        bundle[image.name]=image.read_bytes()
        bundle[SRC.name]=SRC.read_bytes()
        bundle["basis_reader.py"]=(('BASIS_SHA="'+sha(image)+'"\n').encode()+(HERE/"reader.py").read_bytes())
    s=INPUTS["omnis_phrases.py"].read_text("utf8")
    s=replace(s,'    if rule<0 or len(known)>1', """    partial=False
    if rule==0 and not known:
        from basis_reader import read_basis
        rule,partial=read_basis(invoke,image,core,need,detail,report,signals)
    if rule<0 or len(known)>1""")
    s=replace(s,'    if explicit and explicit!=[rule]:','    if explicit and explicit!=[rule] and not partial:')
    bundle["omnis_phrases.py"]=s.encode()
    # Same short-name policy in the two experiment arms. Keep this local to
    # the optional command-line kit, never mutate process-global functions.
    s=INPUTS["omnis_intent.py"].read_text("utf8")
    s=replace(s,"def signals(q,meta,index):","""def signals(q,meta,index):
    from project_labels import recognize
    return recognize(base_signals,q,meta,index)

def base_signals(q,meta,index):""")
    bundle["omnis_intent.py"]=s.encode()
    return bundle


def build(dest=BUILD):
    dest.mkdir(exist_ok=True,parents=True)
    bundle=files(dest)
    for name,raw in bundle.items():
        p=dest/name
        if not p.exists() or p.read_bytes()!=raw:
            p.write_bytes(raw)
    return {n:sha(dest/n) for n in bundle}


if __name__=="__main__":
    print(build()["수량표현.obc"])
