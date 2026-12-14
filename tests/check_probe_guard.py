"""Re-run released candidate conversations without new inference or saving."""
from trial_probes import *
from check_probes import BOOK
import subprocess
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_checked as guarded
assert guarded.candidate.ui.HERE==OUT
def direct(root):
    src,lock,*libs=paths(root/"요금")
    cmd=[sys.executable,"-I","-X","utf8",root/"omnis_checked.py","--source",src,"--lock",lock,
         "--request",DEMO["request"],"--stdio","--run-examples"]
    for k in libs:cmd+=["--library",k]
    results={}
    def send(name,*records,error=False):
        snap=files(src.parent)
        p=subprocess.run(cmd,cwd=root,capture_output=True,timeout=45,input=("\n".join(
            s if isinstance(s,str)else wire(s)for s in records)+"\n").encode())
        assert p.returncode==(2 if error else 0)and not p.stderr and files(src.parent)==snap,(p.stderr,p.stdout[:140])
        turns=[json.loads(s)for s in p.stdout.splitlines()]
        assert turns[-1]["saved"]is False
        results[name]=dict(status=turns[-1]["status"],calls=len(turns)-1)
        return turns
    read=dict(tool="list");propose=dict(tool="edit",slot=3,new=6);approve=dict(tool="confirm")
    ask=dict(tool="ask",slot=1,new=44)
    assert send("ask",ask,read,propose,approve)[-1]["status"]=="ask"
    assert send("stop",read,ask,propose,approve)[-1]["status"]=="ask"
    assert send("halt preview",read,propose,ask,approve)[-1]["status"]=="ask"
    assert [d["calls"] for d in results.values()]==[1,2,3]
    assert send("two commands",read,propose,'{"tool":"ask","tool":"confirm"}',error=True)[-1]["reason"]=="E_INPUT"
    assert send("changed confirmation",read,propose,dict(approve,new=5),dict(approve,new=4))[-1]["status"]=="limit"
    r=send("confirmed",read,propose,approve)[-1]
    assert r["status"]=="review"and r["proposal"]["change"]["literalPath"]=="$.R"
    assert [t["after"]for t in r["proposal"]["probes"]]==["18","30","33","18","27","30"]
    return results
def unit(w):
    root=w/"user";root.mkdir()
    for f in ("omnis.exe","omnis_probes.py","omnis_checked.py","omnis_review.py","omnis_literals.py"):
        shutil.copyfile(OUT/f,root/f)
    shutil.copytree(BOOK,root/"요금")
    checks=direct(root)
    for idx in range(4):
        p=w/str(idx);shutil.copytree(BOOK,p)
        src,lock,*libs=paths(p)
        tool=guarded.Review(src,lock,libs);tool.samples=True
        def answer(messages,schema,i):
            if i==2:
                with tool.inputs[idx].open("ab")as f:f.write(b"\n")
            return dict(answer=wire([dict(tool="list"),dict(tool="edit",slot=3,new=6),dict(tool="confirm")][i]))
        r=tool.run(DEMO["request"],answer,RULE)
        assert r["status"]=="stale" and not tool.refs and tool.closed and not tool.pending
        assert [t["command"]for t in r["commands"]]==["literals","preview-literals","preview-literals"]
    return checks

def replay():
    cfg,cs=inspect_suite()
    altered=[];total=0
    for oldrow in (json.loads(s)for s in LOG.read_bytes().splitlines()):
        if oldrow["arm"]=="current":continue
        total+=1
        idx=oldrow["index"];folder=BASE/str(idx)
        src,lock,*libs=paths(folder)
        actor=guarded.Review(src,lock,libs);actor.samples=oldrow["arm"]=="run"
        def answer(msgs,schema,i):
            recorded=oldrow["turns"][i]
            assert msgs[0]["content"]==RULE
            assert key(wire(msgs))==recorded["prompt"] and recorded["schema"]==schema
            return recorded["reply"]
        result=actor.run(cs[idx]["request"],answer,RULE)
        assert not actor.refs and not actor.pending and actor.closed
        assert files(folder)==cs[idx]["files"]
        if result["turns"][-1].get("ignoredExtraFields"):
            assert result["status"]=="ask"
            cutoff=len(result["turns"])
            assert oldrow["turns"][cutoff-1]["action"]is None
            altered.append(dict(model=oldrow["model"],case=idx+1,arm=oldrow["arm"],group=oldrow["group"],
                           stoppedAt=cutoff,prior=oldrow["status"],priorCorrectEdit=oldrow["check"]["complete"]))
        else:
            assert result["status"]==("review"if oldrow["status"]=="saved"else oldrow["status"])
            if result["status"]=="review":
                for k in ("ticket","change"):
                    assert result["turns"][-1]["result"][k]==oldrow["turns"][-1]["result"][k]
        assert all(t["command"]in ("literals","preview-literals")for t in result["commands"])
    assert total==40
    return dict(total=total,altered=altered)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=dict(cli=unit(Path(d)),stale=4)
    if "--unit"in sys.argv:print(result);raise SystemExit()
    result["replay"]=replay()
    if "--record"in sys.argv:save("guard",result)
    assert result==get("guard")
    print("PASS",len(result["replay"]["altered"]))
