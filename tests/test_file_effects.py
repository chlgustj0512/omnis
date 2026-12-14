"""Prove that equal return values and equal I/O counts can conceal a different order."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from test_file_sites import ROOT, PROBE, call, forms, stale_program
from test_files import fn, SOURCE, OPEN, entry, RBYTE
from file_effects import first_change, read_observation
from review_member_edit import case_view, file_hash, file_verdict, overview, review


def write(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")


def suite(exe,work,out):
    src=ROOT/"examples/files/점수와읽기순서.omni"
    plain,pkg,image=forms(exe,work,"score",src.read_text(encoding="utf8"))
    data=work/"record.bin"
    data.write_bytes(b"AA")
    args=["--read-file",data,"--arg"]
    captures={}
    for flag in ("false","true"):
        cap=work/(flag+".jsonl")
        cap.write_bytes(call(exe,"trace-operands",pkg,"--members","--call-sites",*args,flag))
        captures[flag]=cap
    def inspect(flag,**opts):
        return review(captures[flag],pkg,["0"],9,exe=exe,arguments=[("file",data),("value",flag)],
                      call_adapter="점수정정",**opts)
    baseline=inspect("true",file_effects="returns-only")
    strict=inspect("true")
    assert all(r["available"] for r in baseline["choices"].values())
    assert strict["format"]=="omnis-member-edit-review/5" and strict["fileEffectsPolicy"]=="preserve"
    assert strict["review"]==inspect("true",file_effects="preserve",limit=0)["review"]
    assert strict["choices"]["single"]["available"] and not strict["choices"]["shared"]["available"]
    blocked=strict["choices"]["shared"]
    assert baseline["choices"]["shared"]["resultSha256"]==blocked["resultSha256"]
    assert strict["choices"]["single"]["resultSha256"]==blocked["resultSha256"]
    diff=blocked["fileEffects"]
    assert diff["beforeCount"]==diff["afterCount"]==4 and diff["firstDifference"]["index"]==2
    assert [diff["firstDifference"][k]["operation"]["offset"] for k in ("before","after")]==[0,1]
    tree=json.loads(call(exe,"result-tree",pkg,*args,"true"))["root"]
    tree["payload"]["payload"]["array"][0]["value"]="9"
    sheet=work/"cases.json"
    write(sheet,{"format":"omnis-review-cases/1","cases":[
        {"name":"기록 확인","args":[{"file":0},{"value":"true"}],"expect":{"result":tree}}]})
    extra=dict(cases=sheet,case_files=[data])
    assert all(r["available"] for r in inspect("false")["choices"].values())
    cases=inspect("false",**extra)
    assert cases["choices"]["single"]["available"] and not cases["choices"]["shared"]["available"]
    assert cases["choices"]["shared"]["fileEffects"]["state"]=="preserved"
    assert case_view(cases,"기록 확인")["choices"]["shared"]["fileEffects"]==diff
    assert overview(cases)["choices"]["shared"]["cases"]["firstFailure"]["fileEffectDifference"]==diff["firstDifference"]
    why=file_verdict(cases,"shared")
    assert why["checkedInputs"]==why["requiredInputs"]==2 and not why["available"]
    assert why["fileEffects"]["input"]=={"kind":"case","name":"기록 확인"} and why["fileEffects"]["beforeAction"]=="read"
    assert why["fileEffects"]["changedFields"]=={"offset":[0,1]}
    assert file_verdict(cases,"single")["fileEffects"]=={"state":"preserved"}
    candidate=work/"verified.ons"
    unsafe=work/"returns-only.ons"
    inspect("true",file_effects="returns-only",publish="shared",ticket=baseline["review"],out=unsafe)
    refused=[]
    def reject(label,action):
        try:
            action()
        except ValueError:
            refused.append(label)
            return
        raise AssertionError(label)
    reject("returns-only-ticket",lambda:inspect("true",publish="shared",ticket=baseline["review"],out=candidate))
    reject("changed-primary",lambda:inspect("true",publish="shared",ticket=strict["review"],out=candidate))
    reject("changed-extra",lambda:inspect("false",publish="shared",ticket=cases["review"],out=candidate,**extra))
    assert not candidate.exists()
    receipt=overview(inspect("false",publish="single",ticket=cases["review"],out=candidate,**extra))
    assert receipt["fileEffectsPolicy"]=="preserve" and receipt["additionalCasesPassed"]==1
    def record(artifact,label,params):
        dest=work/(label+".effects.jsonl")
        dest.write_bytes(call(exe,"trace-files",artifact,"--effects",*params))
        revision=json.loads(artifact.read_bytes())["revision"] if artifact.suffix==".ons" else None
        root,observation=read_observation(dest,file_hash(artifact),revision)
        assert root==json.loads(call(exe,"result-tree",artifact,*params))["root"]
        return root,observation
    logs={}
    for label,art in (("source",plain),("original",pkg),("old-image",image),("accepted",candidate),("changed",unsafe)):
        _,effect=record(art,label,[*args,"true"])
        logs[label]=effect
    assert all(logs["original"].compare(logs[k])["state"]=="preserved" for k in ("source","old-image","accepted"))
    assert logs["original"].compare(logs["changed"])==diff
    empty=work/"empty-effects.omni"
    empty.write_text(fn(1,"main",[],"integer",["return 5"]),encoding="utf8")
    _,none=record(empty,"empty-effects",[])
    for a,b,kind in ((none,logs["original"],"beforeAction"),(logs["original"],none,"afterAction")):
        changed=first_change(a.compare(b))
        assert changed[kind]=="absent" and {"state":"absent"} in changed["changedFields"]["grant"]
    data.write_bytes(b"AB")
    fresh=inspect("false",**extra)
    assert fresh["review"]!=cases["review"]
    reject("new-file-contents",lambda:inspect("false",**extra,publish="single",ticket=cases["review"],out=work/"stale.ons"))
    data.write_bytes(b"AA")
    prior=work/"prior.exe"
    with ZipFile(ROOT/"output/guarded-calls-0.23/trial-runtime.zip") as z:
        prior.write_bytes(z.read("build/omnis.exe"))
    product=work/"verified.obc"
    old=work/"prior.obc"
    call(exe,"build",candidate,product)
    call(prior,"build",candidate,old)
    assert product.read_bytes()==old.read_bytes()
    for flag in ("false","true"):
        assert call(prior,"run",product,*args,flag).decode().strip()=="성공(성공(배열[9, 8]))"
    for cmd,flags in (("trace-files",[]),("trace-tasks",[]),("trace-operands",["--members","--call-sites"])):
        assert call(prior,cmd,pkg,*flags,*args,"true")==call(exe,cmd,pkg,*flags,*args,"true")
    # Identical opens, zero reads, opposite cleanup order in two real concurrent
    # scopes. Extra work in the first scope allows the second to close first.
    worker=fn(1,"worker",[("inputFile",SOURCE),("delay","integer")],"result<integer,file.error>",[
        OPEN,"var counter type:integer value:0","loop mode:times count:delay\n@-1 set target:counter value:counter+1",
        "return ok(5)"])
    main=fn(2,"main",[("left",SOURCE),("right",SOURCE),("delay","integer")],
            "result<list<result<integer,task_reason<file.error>>>,task.start_error>",[
        "const a value:propagate(task.scope(worker(inputFile:left,delay:delay)))",
        "const b value:propagate(task.scope(worker(inputFile:right,delay:8)))",
        "return ok([task.wait(a),task.wait(b)])"])
    _,cleanup,_=forms(exe,work,"close-order",worker+main)
    close_logs=[]
    for n in (0,80):
        _,log=record(cleanup,"close"+str(n),["--read-file",data,"--read-file",data,"--arg",str(n)])
        close_logs.append(log)
    close_difference=close_logs[0].compare(close_logs[1])
    first=close_difference["firstDifference"]
    assert first["index"]==3 and all(first[k]["operation"]["event"]=="file-close" for k in ("before","after"))
    assert [first[k]["operation"]["grant"] for k in ("before","after")]==[1,2]
    # Turn the same race into two real edits of one program, with the SAME
    # arguments. Both return the same three results; only one reorders closes.
    close_source=(worker+main.replace('inputFile:left,delay:delay','inputFile:left,delay:((score()-5)*delay)')
                  .replace('list<result<integer,task_reason<file.error>>>','Report')
                  .replace('return ok([task.wait(a),task.wait(b)])','return ok(Report(left:task.wait(a),right:task.wait(b),points:score()))')
                  +fn(3,"score",[],"integer",["const base value:5","return base"])
                  +fn(4,"apply",[("n","integer")],"integer",["return n+4"])
                  +"5 record Report\n5-1 field left type:result<integer,task_reason<file.error>>\n"
                   "5-2 field right type:result<integer,task_reason<file.error>>\n5-3 field points type:integer\n")
    _,race,_=forms(exe,work,"scoped-edit",close_source)
    race_args=["--read-file",data,"--read-file",data,"--arg","20"]
    trace=work/"scoped-edit.jsonl"
    trace.write_bytes(call(exe,"trace-operands",race,"--members","--call-sites",*race_args))
    def race_review(**kwargs):
        return review(trace,race,["points"],9,exe=exe,arguments=[("file",data),("file",data),("value","20")],
                      call_adapter="apply",**kwargs)
    rr=race_review()
    left,right=rr["choices"]["single"],rr["choices"]["shared"]
    assert left["resultSha256"]==right["resultSha256"] and left["available"] and not right["available"]
    actual=right["fileEffects"]["firstDifference"]
    assert actual["index"]==3 and [actual[k]["operation"]["grant"] for k in ("before","after")]==[1,2]
    assert all(actual[k]["operation"]["event"]=="file-close" for k in ("before","after"))
    close_verdict=file_verdict(rr,"shared")
    assert close_verdict["fileEffects"]["afterAction"]=="close"
    assert close_verdict["fileEffects"]["changedFields"]["grant"]==[1,2]
    reject("reordered-scope-closes",lambda:race_review(publish="shared",ticket=rr["review"],out=work/"wrong-close.ons"))
    # A reader generation identifies the source of an expired access even if
    # its slot was reused. A successful handoff preserves the underlying lease.
    _,stale,_=forms(exe,work,"stale-generation",stale_program())
    _,sl=record(stale,"expired",["--read-file",data,"--read-file",data])
    stale_rows=list(map(json.loads,sl.path.read_bytes().splitlines()))
    read=next(r for r in stale_rows if r["event"]=="file-read")
    assert read["code"]=="expired" and read["reader"]==1 and "grant" not in read
    _,moved,_=forms(exe,work,"handoff",(ROOT/"examples/files/읽기인계.omni").read_text(encoding="utf8"))
    _,ml=record(moved,"handoff",["--read-file",data])
    transfer=next(r for r in map(json.loads,ml.path.read_bytes().splitlines()) if r["event"]=="file-move")
    assert transfer["reader"]!=transfer["nextReader"] and transfer["owner"]!=transfer["to"]
    # Invalid offsets do not collapse to the same failed operation.
    offsets=[]
    for i,n in enumerate((-1,-2,2**70)):
        _,bad,_=forms(exe,work,f"offset{i}",fn(1,"body",[("inputFile",SOURCE)],RBYTE,[OPEN,
                              f"return file.byte_at(r,{n})"])+entry())
        _,log=record(bad,"invalid-offset"+str(i),["--read-file",data])
        row=next(r for r in map(json.loads,log.path.read_bytes().splitlines()) if r["event"]=="file-read")
        assert row["invalidOffset"]==str(n) and row["code"]=="offset_range"
        offsets.append(log.digest)
    assert len(set(offsets))==3
    original_rows=list(map(json.loads,logs["original"].path.read_bytes().splitlines()))
    for label,changed in (("truncated",original_rows[:-1]),("lost-close",[r for r in original_rows if r["event"]!="file-close"]),
                          ("wrong-grant",[{**r,"grant":2} if r["event"]=="file-read" else r for r in original_rows])):
        path=work/(label+".jsonl")
        path.write_bytes(b"".join(json.dumps(r).encode()+b"\n" for r in changed))
        reject(label,lambda:read_observation(path,file_hash(pkg),json.loads(pkg.read_bytes())["revision"]))
    faults={}
    if exe==(ROOT/"build/omnis.exe").resolve():
        for mode in ("real","copy","read","close"):
            p=subprocess.run([PROBE,mode,"trace-files",pkg,"--effects",*args,"true"],capture_output=True,check=True)
            path=work/("probe-"+mode+".jsonl")
            path.write_bytes(p.stdout)
            _,obs=read_observation(path,file_hash(pkg),json.loads(pkg.read_bytes())["revision"])
            observed=[r for r in map(json.loads,p.stdout.splitlines()) if r.get("state")=="error"]
            faults[mode]={"audit":json.loads(p.stderr),"count":obs.count,"failures":observed}
            if mode!="real":
                assert len(observed)==1 and observed[0]["osCode"]>0,(mode,p.stdout,p.stderr)
        assert faults["real"]["audit"]["reads"]==2 and faults["real"]["audit"]["closed"]==1
        cli=[sys.executable,"-X","utf8",ROOT/"experiments/ai_view/review_member_edit.py",captures["true"],pkg,
             "--member","0","--new","9","--read-file",data,"--arg","true","--call-adapter","점수정정"]
        assert json.loads(subprocess.check_output(cli,timeout=40))==overview(strict)
        assert json.loads(subprocess.check_output([*cli,"--file-verdict","shared"],timeout=40))==file_verdict(strict,"shared")
    if out:
        out.mkdir(parents=True,exist_ok=True)
        for p in (pkg,product,candidate,unsafe,data,sheet,*captures.values(),*[logs[k].path for k in ("original","accepted","changed")],
                  cleanup,race,trace,*(o.path for o in close_logs)):
            shutil.copyfile(p,out/p.name)
        for name,obj in (("returns-only",baseline),("review",strict),("cases-review",cases),("receipt",receipt),
                         ("scope-review",rr),("read-verdict",why),("close-verdict",close_verdict)):
            write(out/(name+".json"),obj)
    return {"runtime":file_hash(exe),"bytesCompatible":True,"legacyTracesIdentical":True,"rejected":refused,
            "extraCase":overview(cases),"primaryDifference":diff,"closeDifference":close_difference,
            "move":transfer,"expired":read,"faults":faults}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path,nargs="?",default=ROOT/"build/omnis.exe")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        result=suite(args.exe.resolve(),Path(temp),args.out)
    if args.out:
        write(args.out/"verification.json",result)
    print("PASS ordered reads, close order, transfer, expiry and guarded publication")
