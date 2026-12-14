"""Paired tasks with independently checked sidecars. All cases are copies."""
import equivalence_lab as last
from equivalence_lab import (ROOT,TOOLS,PRIOR,flags,digest,wire,read,call,signature,patch,sys,
    Path,shutil,subprocess,tempfile,driver,lab,prev,MODELS,Counter,random,json,re,summary,INPUTS)
from regress_quantities import OUT,EXE
from time import perf_counter
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_quantities as adapter
BASE=OUT/"trial";LOG=BASE/"trials.jsonl";STAGES=BASE/"stages.jsonl";LOCK=BASE/"protocol.json"
PROJECTS=BASE/"projects.json";SUITE=BASE/"cases.json"
PREVIOUS=last.OUT/"verification.json"
GROUPS=dict(open=14,located=2,ask=4)
ARMS=("guard","units","quote","quote-units")
IMAGE=OUT/"근거확장.obc"
def invoke(*args,fail=None):
    s=call(*map(str,args),exe=EXE,fail=fail)
    return s if fail else json.loads(s)
def previous():
    assert digest(PREVIOUS)=="b69b32091720635b1cca479400de95754f1c812733f2c5e38b7f0eac00a21360"
    data=read(PREVIOUS)
    for base,k in ((ROOT,"sourceSha256"),(last.OUT,"outputSha256")):
        assert all(digest(base/f)==h for f,h in data[k].items())
    assert digest(IMAGE)==digest(last.IMAGE) and digest(EXE)==digest(OUT/"omnis.exe")
    return data
def bind(p,labels):
    """Author data only. No expected side, amount, path or request."""
    start=perf_counter()
    for pkg in sorted(p.glob("*.ons")):
        units=pkg.with_suffix(".units")
        call("units",pkg,"--template",units,exe=EXE)
        rows=units.read_text("utf8").splitlines()
        head=["omnis-quantities/1",*rows[0].split()[1:]]
        # Root order in a canonical package is independent of display order.
        inputs=[i for i,row in enumerate(rows)if " input " in row and '"공통"'not in row]
        assert len(inputs)==2 and len(set(rows[i].split('"')[1]for i in inputs))==1
        for i in range(2,len(rows)):
            if " - ? "in rows[i]:
                base=labels[inputs.index(i)][0] if i in inputs else "원"
                rows[i]=rows[i].replace(" - ? "," - "+base+" ")
        units.write_bytes(("\n".join(rows)+"\n").encode())
        vocab=[" ".join(head+[digest(units)])]+[" ".join([rows[inputs[i]].split()[0],*a])for i,a in enumerate(labels)]
        words=pkg.with_suffix(".words");words.write_bytes(("\n".join(vocab)+"\n").encode())
        result=invoke("quantities",pkg,"--check",units,"--words",words,"--basis","한 번만","--expect",digest(words))
        assert result["rule"]==1 and result["candidates"]
    files=adapter.bindings(p)
    driver.sealed(p/"quantities.json",dict(format="omnis-quantity-bindings/1",
        session=read(p/"alternatives.json")["session"],files=files))
    cost=round((perf_counter()-start)*1000,3)
    return dict(ms=cost,nativeCalls=4,words=sum(map(len,labels)),authoredBytes=len(wire(labels).encode()),
                addedBytes=sum(a.stat().st_size for a in p.iterdir() if a.suffix in (".units",".words")or a.name=="quantities.json"))
def confirm(p,case,home,receipt,execute):
    # Inspect the independently repacked copy. Never renew a contract in the
    # source tree. Only the revision and its exact contract hash may change.
    change,=receipt["plan"]["changes"]
    pkg,=[k for k in p.glob("*.ons")if read(k)["packageId"]==change["packageId"]]
    dest=home/"result"/(change["packageId"]+".ons")
    rev=read(dest)["revision"]
    old=read(pkg)["revision"]
    assert rev!=old
    units=pkg.with_suffix(".units");words=pkg.with_suffix(".words")
    u=home/"result.units";w=home/"result.words"
    u.write_bytes(units.read_bytes().replace(old.encode(),rev.encode(),1))
    w.write_bytes(words.read_bytes().replace(old.encode(),rev.encode(),1).replace(digest(units).encode(),digest(u).encode(),1))
    # Recheck the changed package on every arm. The graded behavior and
    # changed position are checked separately by prev.oracle.
    data=json.loads(execute("quantities",dest,"--check",u,"--words",w,"--basis","한 번만","--expect",digest(w)))
    assert data["revision"]==rev and data["functionId"]==change["functionId"]
    return dict(revision=rev,contract=digest(u),dictionary=digest(w))
def episode(p,home,c,arm,model,respond):
    original=prev.oracle
    def grader(case,home,receipt,execute):
        result=original(case,home,receipt,execute)
        if receipt:result["rechecked"]=confirm(p,case,home,receipt,execute)
        return result
    with patch.multiple(last,EXE=EXE,IMAGE=IMAGE,policy=adapter),patch.object(prev,"oracle",grader):
        return last.episode(p,home,c,arm,model,respond)
def counterexample(p):
    i=15
    project=read(last.PROJECTS)["projects"][i]
    request=read(last.SUITE)["requests"][i]
    assert request["index"]==3
    shutil.copytree(last.BASE/str(i),p)
    bind(p,[["상자","박스","box"],["주","week"]])
    return dict(project,**request,files=signature(p))
