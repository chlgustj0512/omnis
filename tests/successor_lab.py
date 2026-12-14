"""Fresh processes for the editor, earlier compiler for the independent oracle."""
import choices_lab as prev
from choices_lab import (ROOT,TOOLS,flags,digest,wire,read,call,signature,patch,sys,Path,shutil,
    subprocess,tempfile,driver,lab,Counter,random,json,re,INPUTS,perf_counter)
from regress_successor import OUT,EXE
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_successor as api
IMAGE=OUT/"근거확장.obc"
BASE=OUT/"trial"
PLAN=ROOT/"docs/implementation/SUCCESSOR-PLAN.md"
LOCK=BASE/"protocol.json"
PROJECTS=BASE/"projects.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
OLD=prev.OUT/"verification.json"
ARMS=("search","measure")

def invoke(*args,fail=None):
    data=call(*map(str,args),fail=fail,exe=EXE)
    return data if fail else json.loads(data)

def earlier():
    assert digest(OLD)=="9cddec0c0d70e9aaccef31ea4940a8b676a7b1d283d625758439a82852199ad9"
    manifest=read(OLD)
    for root,key in ((ROOT,"sourceSha256"),(prev.OUT,"outputSha256")):
        for name,h in manifest[key].items():
            assert digest(root/name)==h,name
    for name in ("근거확장.obc","후보판정.obc"):
        assert digest(OUT/name)==digest(prev.OUT/name)
    assert digest(EXE)==digest(OUT/"omnis.exe")
    return manifest

def registration(p,c):
    start=perf_counter()
    with patch.object(prev,"EXE",EXE):
        prev.app_table(p,c["labels"])
    output=c["unit"]
    app=p/"app.units"
    app.write_bytes(app.read_bytes().replace(" - 원 #".encode(),f" - {output} #".encode()))
    for pkg in sorted(p.glob("*.ons")):
        unit=pkg.with_suffix(".units")
        call("units",pkg,"--template",unit,exe=EXE)
        lines=unit.read_text("utf8").splitlines()
        ids=[i for i,row in enumerate(lines)if " input " in row and '"공통"' not in row]
        assert len(ids)==2
        for i in range(2,len(lines)):
            label=c["labels"][ids.index(i)][0] if i in ids else output
            lines[i]=lines[i].replace(" - ? ",f" - {label} ")
        unit.write_bytes(("\n".join(lines)+"\n").encode())
        vocab=[" ".join(["omnis-quantities/1",*lines[0].split()[1:],digest(unit)])]
        vocab+=[" ".join([lines[i].split()[0],*words]) for i,words in zip(ids,c["labels"],strict=True)]
        pkg.with_suffix(".words").write_bytes(("\n".join(vocab)+"\n").encode())
        assert api.dictionary(pkg,"한 번만",invoke)["output"]==output
    listing=invoke("literals",*flags(p),"--context",1,128)
    driver.sealed(p/"quantities.json",api.registration(p,listing))
    api.check_registration(p,listing,api.bindings(p))
    assert api.validate_graph(p,invoke("project-units",*api.project_args(p)),api.bindings(p))
    return dict(ms=round(1000*(perf_counter()-start),3),calls=7)

def example(p):
    c=dict(prev.example(),unit="m",roles=["등반계산","하산계산"],axes=["구간수","경과시간"],
           labels=[["구간","section"],["시간","hour"]],func="경로",uid="reopen/dev")
    with patch.object(prev,"EXE",EXE):
        prev.prepare(p,c)
    c["setup"]=registration(p,c)
    c["files"]=signature(p)
    return c

DEV=["등반은 구간당 이동량을 27m에서 33m로 올려 줘.",
     "등반은 구간당 33m에서 31m로 바꿔 줘.",
     "하산은 per section 시간당 27m에서 40m로 고쳐 줘."]

def runedit(p,q,out=None,key=None,action=invoke,reader="measure"):
    return api.edit(p,q,IMAGE,action,[],out=out,expected=key,reader=reader)

def raw(p,edits):
    a=api.project_args(p)
    listing=invoke("literals",*flags(p),"--context",1,128)
    opts=[a[0],*a[a.index("--app"):],"--edit",*a[1:a.index("--app")],"--session",listing["session"]]
    for site,pos,old,new in edits:
        opts.extend(["--set",site,old,new,"--at",pos])
    return opts
