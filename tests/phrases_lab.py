"""The successor verifier remains frozen and is shared across all four reading strategies."""
import trial_successor as old
from trial_successor import (ROOT,TOOLS,EXE,Path,digest,read,wire,call,signature,sys,patch,prev,api,driver,lab,
    tempfile,json,perf_counter,Counter,random,subprocess,re,INPUTS,shutil)
from hashlib import sha256
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_phrases as ph
OUT=ROOT/"output/phrases-0.23"
IMAGE=OUT/"근거확장.obc";READER=OUT/"구절검사.obc"
BASE=OUT/"trial";LOCK=BASE/"protocol.json";PROJECTS=BASE/"projects.json";SUITE=BASE/"cases.json"
PLAN=ROOT/"docs/implementation/PHRASES-PLAN.md"
LOG=BASE/"trials.jsonl";RESPONSES=BASE/"responses.jsonl"
PREV=old.OUT/"verification.json"
MODELS=prev.MODELS
GROUPS={"single":[8,1],"chain":[3,2],"located":[1,1],"ask":[2,1]}
ROUTES=["original","local",*[m+"/"+a for m in MODELS for a in ("always","fallback")]]
def previous():
    assert digest(PREV)=="b1d949db392d9951b2dd9679fdbb9663a42111209925570da595cca4ddf344d3"
    data=read(PREV)
    for root,k in ((ROOT,"sourceSha256"),(old.OUT,"outputSha256")):
        for name,sha in data[k].items():assert digest(root/name)==sha,name
    assert digest(EXE)==digest(OUT/"omnis.exe")
    for name in ("후보판정.obc","근거확장.obc"):
        assert digest(OUT/name)==digest(old.OUT/name)
    return data
def action(*args):
    return decode(call(*map(str,args),exe=EXE))
def decode(value):
    return value if value in ("참","거짓") else json.loads(value)
def run(p,q,mode="local",respond=None,**options):
    return ph.review(p,q,IMAGE,action,mode,respond,**options)
def build():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        f=Path(d)/"test.obc"
        call("build",TOOLS/"구절검사.omni",f,exe=EXE)
        assert f.read_bytes()==READER.read_bytes()
