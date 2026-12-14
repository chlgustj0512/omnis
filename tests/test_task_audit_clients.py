"""Negative controls for capture inspection and source-to-execution joins."""
import io,json,subprocess,sys,tempfile
from pathlib import Path
from copy import deepcopy
from test_build_audit import (ROOT,OUT,TOOL,FRESH,MAIN,FOUND,MISS,tools,digest,ok,wire,save,packed,
                              TaskAudit,programs,inspect_image,parsed)
from task_sites import wait_sites
from test_write_history import refuse
from review_task_audit import source

def audit(key):
    return (OUT/"captures"/(key+".jsonl")).read_bytes()
def decode(raw):
    return list(map(json.loads,raw.splitlines()))
def invalid():
    rejected=[]
    def test(name,rows):
        raw=b"".join(wire(row).encode()+b"\n" for row in rows)
        refuse(TaskAudit,io.BytesIO(raw),artifact_sha256=base[0]["artifactSha256"])
        rejected.append(name)
    base=decode(audit("found"))
    test("truncated",base[:-1]);test("double",base+[base[-1]])
    test("no site",[v for v in base if v["event"]!="site"])
    test("no finish",[v for v in base if v["event"]!="finish"])
    for event,k,val in [("read","first",False),("read","settled",True),("read","pc",300),("admit","ticket",3),
                        ("admit","owner",1),("admit","actor",1),("read","actor",2),("finish","outcome","cancelled"),
                        ("result","accepted",2),("result","peak",0),("result","reads",True),("result","unread",1),
                        ("result","distinctRead",3),("result","cleanupFailures",1),("result","settledMembers",1)]:
        bad=deepcopy(base)
        next(r for r in bad if r["event"]==event)[k]=val;test(event+"/"+k,bad)
    raw=audit("found")
    refuse(TaskAudit,io.BytesIO(raw.replace(b'"reads":1',b'"reads":0,"reads":1')),artifact_sha256=base[0]["artifactSha256"])
    rejected.append("duplicate key")
    for key,event,k,val in [("full","deny","ticket",1),("doubleCancel","request","accepted","yes"),
                            ("clean","finish","ticket",1),("noScope","deny","reason","bad")]:
        base=decode(audit(key));bad=deepcopy(base)
        next(r for r in bad if r["event"]==event)[k]=val;test(key,bad)
    return rejected

def test_views():
    results={}
    for key in programs():
        data=audit(key);header=decode(data)[0]
        log=TaskAudit(io.BytesIO(data),artifact_sha256=header["artifactSha256"])
        views={}
        for kind,metric in (("denials","denied"),("unread-errors","unreadFailures"),
                            ("unsettled","unsettledMemberFailures"),("cleanup-failures","cleanupFailures")):
            v=log.view(kind)
            assert len(v["records"])==log.end[metric]
            views[kind]=len(v["records"])
            assert log.count(kind)=={"view":kind,"count":views[kind]}
            log.count(kind).clear()
            assert log.count(kind)["count"]==views[kind]
            v["records"].clear()
            assert len(log.view(kind)["records"])==log.end[metric]
        refuse(log.count,"ticket");refuse(log.count,1);refuse(log.count,"")
        refuse(log.view,"ticket",ticket=True);refuse(log.view,"ticket",ticket=log.end["started"]+1)
        refuse(log.view,"denials",ticket=1)
        results[key]=views
    assert results["foreignFalse"]["unsettled"]==1 and results["foreignFalse"]["unread-errors"]==0
    return results

def test_link(w):
    path=OUT/"captures/linked-참.jsonl";base=digest(path)
    lock=OUT/"작업.lock";library=OUT/"작업분기.ons"
    def view(src=MAIN,stamp=base,lib=library,lockfile=lock,contexts=("current","child","scope","cleanup")):
        return wait_sites(TOOL,src,path,stamp=stamp,contexts=contexts,lock=lockfile,libraries=[lib])
    one,*unused=view()
    assert (one["possible"],one["observed"])==(2,1) and not any(v["possible"] for v in unused)
    assert one["sites"][0]["reads"]==1 and one["sites"][1]["reads"]==0
    refuse(view,stamp="0"*64);refuse(view,contexts=["unknown"]);refuse(view,contexts=["scope","scope"])
    alt=w/MAIN.name
    alt.write_bytes(MAIN.read_bytes().replace("일반:참".encode(),"일반:거짓".encode()))
    refuse(view,src=alt)
    other=w/"edited.ons";other.write_bytes(library.read_bytes().replace("보관".encode(),"임시".encode()))
    try:view(lib=other)
    except subprocess.CalledProcessError as e:assert not e.stdout and b"E_" in e.stderr
    else:raise AssertionError("invalid package accepted")
    new=packed(w,"작업분기",(ROOT/"tests/작업분기.omni").read_text(encoding="utf8").replace("보관","대기값"))
    new_lock=w/"new.lock";ok(FRESH,"lock",new_lock,new,"저장소","기록")
    refuse(view,lib=new,lockfile=new_lock)
    refuse(parsed,path.read_bytes(),other)
    log=parsed(path.read_bytes(),OUT/"작업연결.obc",base)
    cli=ROOT/"experiments/ai_view"
    assert json.loads(ok(sys.executable,"-X","utf8",cli/"task_audit.py",path,"--ticket","1","--detail",
                         "--artifact",OUT/"작업연결.obc","--sha256",base))==log.view("ticket",ticket=1,detail=True)
    cmd=[sys.executable,"-X","utf8",cli/"task_audit.py",path,"--artifact",OUT/"작업연결.obc","--sha256",base,"--count"]
    assert json.loads(ok(*cmd,"--view","unsettled"))==dict(captureSha256=base,artifactSha256=digest(OUT/"작업연결.obc"),
                                                            view="unsettled",count=0)
    for bad in (["--detail"],["--ticket","1"],["--view","missing"]):
        p=subprocess.run([*cmd,*bad],capture_output=True,timeout=15)
        assert p.returncode!=0 and not p.stdout
    assert json.loads(ok(sys.executable,"-X","utf8",cli/"task_sites.py",TOOL,MAIN,path,"--sha256",base,
                         "--lock",lock,"--library",library))==[one]
    return one

def context_checks(w):
    results={}
    for name in ("interrupted","doubleCancel","two-pcs","foreignFalse","handled","no-waits","size-96"):
        p=packed(w,name,programs()[name])
        path=OUT/f"captures/{name}.jsonl"
        entries=wait_sites(TOOL,p,path,stamp=digest(path),contexts=["current","scope","child","cleanup"])
        end=decode(path.read_bytes())[-1]
        assert sum(s["reads"] for item in entries for s in item["sites"])==end["reads"]
        assert sum(s["parks"] for item in entries for s in item["sites"])==end["parks"]
        results[name]=entries
    args=w/"data.omni";image=w/"data.obc"
    args.write_bytes("1 function main\n1-1 input i type:integer\n1-2 output integer\n1-3 return 7\n".encode())
    ok(TOOL,"build",args,image)
    first,second=[inspect_image(image,"--arg",k)[0] for k in ("1","2")]
    assert first["value"]==second["value"]=="7" and first["entryDataSha256"]!=second["entryDataSha256"]
    return results

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        data=dict(toolSha256=tools(),rejected=invalid(),views=test_views(),linked=test_link(w),contexts=context_checks(w))
        save("views",data)
        print("PASS",len(data["rejected"]),len(data["views"]),len(data["contexts"]))
if __name__=="__main__":main()
