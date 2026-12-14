"""Exercise field/element origins through old packages, bytecode and current source."""
import argparse
import io
import json
from pathlib import Path
import tempfile
from unicodedata import normalize
import zipfile

from test_file_sites import ROOT,call,forms,sha
from test_files import fn,entry,OPEN
from test_channel_records import EXAMPLE as GAME, EXPECTED as GAME_RESULT
from source_fixture import fixed_id
from operand_history import explain,terms


PRIOR=ROOT/"output/operand-trace-0.23"
SCORE=ROOT/"examples/records/두팀점수.omni"
FILES=["--read-file",ROOT/"examples/files/인사.txt"]
BOARD="점수판(홈: 5, 원정: 5, 메모: 없음)"
EXPECTED=f"[{BOARD}, {BOARD.replace('원정: 5','원정: 7')}]"


def suite(exe,work,out):
    old=work/"prior.exe"
    with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as z: old.write_bytes(z.read("build/omnis.exe"))
    assert sha(old.read_bytes())==json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
    cases={}
    def run(name,source,expected,check,opts=(),native_paths=()):
        raw,pkg,image=forms(exe,work,name,source)
        previous=work/(name+"-previous.obc")
        oldpkg=work/(name+"-previous.ons")
        call(old,"pack",oldpkg,raw)
        call(old,"build",pkg,previous)
        assert oldpkg.read_bytes()==pkg.read_bytes() and previous.read_bytes()==image.read_bytes()
        for f in (raw,pkg,previous):
            legacy=call(old,"trace-operands",f,*opts)
            assert call(exe,"trace-operands",f,*opts)==legacy
            original=json.loads(legacy.splitlines()[-1])
            trace=call(exe,"trace-operands",f,"--members",*opts)
            terminal=json.loads(trace.splitlines()[-1])
            assert {k:v for k,v in terminal.items() if k!="operandDefinitions"}=={
                k:v for k,v in original.items() if k!="operandDefinitions"}
            assert original["value"]==expected and call(old,"run",f,*opts).decode().strip()==expected
            def query(path=(),**kw):
                p=explain(io.BytesIO(trace),member_path=path,**kw)
                assert p["artifactSha256"]==sha(f.read_bytes()) and p["captureSha256"]==sha(trace)
                return p
            check(query)
            for keys,value,tags in native_paths:
                args=[a for key in keys for a in ("--member",key)]
                projection=json.loads(call(exe,"result-at",f,*args,*opts))
                assert projection["value"]==value and projection["artifactSha256"]==sha(f.read_bytes())
                assert [step["through"] for step in projection["path"]]==tags
                assert [step["member"] for step in projection["path"]]==keys and projection["type"]
                selected=query(keys)
                assert [s.get("through",[]) for s in selected["selectedMembers"]]==tags
                assert ("packageRevision" in projection)==(f==pkg)
            if f==pkg:
                capture=trace
                if out and name=="score":
                    (out/"score.ons").write_bytes(pkg.read_bytes())
                    (out/"score.members.jsonl").write_bytes(trace)
                    save(out/"away.json",query(["2","원정"]))
            if name=="score": assert explain(io.BytesIO(legacy))["result"]==expected
        cases[name]=expected
        return pkg,capture
    def literals(p):
        return [(p["sites"][str(r[2])]["id"],r[7]) for r in p["steps"] if r[1]=="literal" and len(r)>7]
    def score(q):
        for path,want in ((["1","홈"],[("2-2","5")]),(["1","원정"],[("2-3","5")]),
                          (["2","홈"],[("2-2","5")]),(["2","원정"],[("2-3","5"),("2-5","2")])):
            p=q(path)
            assert p["allDataOriginsTraced"] and literals(p)==[(fixed_id("score/0/"+s),v) for s,v in want]
        p=q(["2","메모"])
        assert "root" not in p and p["implicitValue"]["tag"]=="none" and p["selectedMembers"][-1]["state"]=="default-none"
        assert p["steps"]==[]
    pkg,trace=run("score",SCORE.read_text(encoding="utf8"),EXPECTED,score,native_paths=[
        (["1","원정"],"5",[[],[]]),(["2",normalize("NFD","원정")],"7",[[],[]]),(["2","메모"],"없음",[[],[]])])
    # A real structural edit found through the selected component. The native
    # patch checks the base revision. Both old and new runtimes execute it.
    packet=explain(io.BytesIO(trace),member_path=["2","원정"])
    uid=next(k for k,v in literals(packet) if v=="2")
    revision=json.loads(pkg.read_bytes())["revision"]
    dest=work/"candidate.ons"
    call(exe,"patch",pkg,revision,dest,uid,"value","3")
    changed=EXPECTED.replace("원정: 7","원정: 8")
    assert call(exe,"run",dest).decode().strip()==call(old,"run",dest).decode().strip()==changed
    assert call(exe,"run",pkg).decode().strip()==EXPECTED
    candidate={"from":revision,"to":json.loads(dest.read_bytes())["revision"],"editedId":uid,"value":changed}
    if out: (out/"candidate.ons").write_bytes(dest.read_bytes())

    branched=fn(1,"main",[],"list<list<integer>>",["const a value:5","const b value:5",
        "const c value:7","const x value:[a]","const y value:list.append(x,b)",
        "const z value:list.append(x,c)","return [x,y,z]"])
    def fork(q):
        for route,where,value in ((["1","1"],"1-2","5"),(["2","1"],"1-2","5"),
                                  (["2","2"],"1-3","5"),(["3","2"],"1-4","7")):
            assert literals(q(route))==[(fixed_id("fork/0/"+where),value)]
        try: q(["1","2"])
        except ValueError: pass
        else: raise AssertionError("new append visible in old list")
    run("fork",branched,"[[5], [5, 5], [5, 7]]",fork,native_paths=[(["2","2"],"5",[[],[]]),(["3","2"],"7",[[],[]])])

    inner=fn(1,"main",[],"integer",["const a value:3","const b value:3","const c value:9",
        "var sum type:integer value:0","loop mode:each items:[[c,a],[a,b]] name:row"
        "\n@-1 loop mode:each items:row name:x\n@-1-1 set target:sum value:sum+x","return sum"])
    def loops(q):
        p=q()
        assert p["allDataOriginsTraced"]
        events=[(r[0],p["memberAccess"][str(r[0])]["member"]) for r in p["steps"] if r[1]=="element"]
        assert [k for _,k in events]==[1,2,1,2]
        assert [literals(q(event_id=n))[-1][1] for n,_ in events]==["9","3","3","3"]
    run("nested-iteration",inner,"18",loops)

    opt=fn(1,"main",[],"list<option<integer>>",["const p value:1","const a value:7","const b value:7",
        "const xs value:[a,b]","return [xs[p+1],xs[0],xs[-1],xs[123456789012345678901234567890123456789]]"])
    def indices(q):
        first=q(["1"])
        assert sorted(literals(first))==sorted((fixed_id("indices/0/"+s),v) for s,v in
                                                 (("1-2","1"),("1-4","7"),("1-6","1")))
        lookup=next(e for e in first["memberAccess"].values() if e["state"]=="value")
        assert lookup["member"]==2 and "indexEvent" in lookup
        for index in ("2","3","4"):
            p=q([index])
            assert any(r[1]=="index-none" for r in p["steps"])
            assert any(a["state"]=="out-of-range" and "originEvent" not in a for a in p["memberAccess"].values())
            assert all(uid!=fixed_id("indices/0/1-4") for uid,_ in literals(p))
    run("indices",opt,"[있음(7), 없음, 없음, 없음]",indices)
    envelope=fn(1,"main",[],"result<integer,list<integer>>",["return err([4,8])"])
    def failed(q):
        p=q(["2"])
        assert p["selectedMembers"][0]["through"]==["err"] and literals(p)[0][1]=="8"
    run("failed-payload",envelope,"실패([4, 8])",failed,native_paths=[(["2"],"8",[["err"]])])
    def game(q):
        p=q(["위치","세로"])
        assert p["allDataOriginsTraced"] and p["selectedMembers"][0]["through"]==["ok"]
        assert literals(p)[-1][1]=="34"
        full=q(event_id=p["selectedMembers"][0]["containerEvent"])
        assert any(r[1]=="receive" for r in full["steps"]) and any(r[1]=="send" for r in full["steps"])
        assert q(["압력"])["selectedMembers"][-1]["state"]=="default-none"
    src=GAME.read_text(encoding="utf8")
    game_paths=[(["위치","세로"],"34",[["ok"],[]]),(["누름"],"모름",[["ok"]])]
    run("buffered-game",src,GAME_RESULT,game,native_paths=game_paths)
    run("direct-game",src.replace("연결.열기<","연결.직접열기<"),GAME_RESULT,game,native_paths=game_paths)
    def task(q):
        p=q(["2"])
        assert p["selectedMembers"][0]["through"]==["ok","ok"] and literals(p)[0][1]=="9"
    body=fn(1,"body",[],"result<list<integer>,text>",["return ok([4,9])"])
    run("task-result",body+entry("list<integer>","text",()),"성공(성공([4, 9]))",task,
        native_paths=[(["2"],"9",[["ok","ok"]])])
    def task_failure(q):
        p=q(["1"])
        assert p["selectedMembers"][0]["through"]==["ok","err","execution_failed"]
        assert literals(p)[0][1]=="6"
    worker=fn(1,"body",[],"result<integer,list<integer>>",["return err([6])"])
    run("task-failure",worker+entry("integer","list<integer>",()),"성공(실패(실행실패([6])))",task_failure,
        native_paths=[(["1"],"6",[["ok","err","execution_failed"]])])
    big="123456789012345678901234567890123456789"
    def nested_option(q):
        p=q(["1","1"])
        assert p["allDataOriginsTraced"] and p["selectedMembers"][-1]["through"]==["some","some"]
    wrapped=fn(1,"main",[],"list<option<option<list<integer>>>>",[
        "const saved value:[some(["+big+"])]","return [saved[1],saved[2]]"])
    run("nested-some",wrapped,"[있음(있음(["+big+"])), 없음]",nested_option,
        native_paths=[(["1","1"],big,[[],["some","some"]]),(["2"],"없음",[[]])])

    ref=fn(1,"body",[("inputFile","file.source")],"result<option<integer>,file.error>",[OPEN,
        "const xs value:[2,4]","const k value:2","match xs[k]\n@-1 case pattern:없음\n@-1-1 return ok(none)"
        "\n@-2 case pattern:있음(v)\n@-2-1 return file.byte_at(r,v+0)"])+entry()
    def offset(q):
        p=q(file_read=1)
        assert p["fileRead"]["offset"]==4 and p["allDataOriginsTraced"]
        graph=terms(p)
        assert [r[7] for r in graph["steps"] if r[1]=="literal"]==["4","0"]
        assert len(p["memberAccess"])==1
    run("computed-file-offset",ref,"성공(성공(있음(83)))",offset,FILES)
    def busy(q):
        p=q(["257"])
        assert p["allDataOriginsTraced"] and any(r[1]=="math" for r in p["steps"])
    long_list=fn(1,"main",[],"list<integer>",["var xs type:list<integer> value:[0]",
        "var n type:integer value:0","loop mode:times count:256\n@-1 set target:n value:n+1\n@-2 set target:xs value:list.append(xs,n)",
        "return xs"])
    run("radix-growth",long_list,"["+ ", ".join(map(str,range(257)))+"]",busy,
        native_paths=[(["17"],"16",[[]]),(["257"],"256",[[]])])
    rejected=[]
    def reject(name,data=trace,**kwargs):
        try: explain(io.BytesIO(data),**kwargs)
        except ValueError: rejected.append(name)
        else: raise AssertionError(name)
    for path in (["0"],["3"],["2","방문"],["1","메모","1"],["1","홈","1"]):
        reject("/".join(path),member_path=path)
    reject("foreign digest",digest="0"*64)
    reject("missing event",event_id=1000000)
    reject("legacy capture with member path",call(old,"trace-operands",pkg),member_path=["1"])
    rows=trace.splitlines(keepends=True)
    reject("missing layout",b"".join(r for r in rows if b'"event":"layout"' not in r))
    reject("truncated",b"".join(rows[:-1]))
    layout=next(r for r in rows if b'"event":"layout"' in r)
    reject("duplicate layout",trace.replace(layout,layout+layout,1))
    for key in ("0","3","-1","99999999999999999999999999"):
        call(exe,"result-at",pkg,"--member",key,error="E_VIEW")
        rejected.append("native position "+key)
    for bad in (["2","없는칸"],["2","메모","1"],["2","홈","1"]):
        call(exe,"result-at",pkg,*[arg for key in bad for arg in ("--member",key)],error="E_VIEW")
        rejected.append("native field "+"/".join(bad))
    return {"runtime":sha(exe.read_bytes()),"previous":sha(old.read_bytes()),"cases":cases,
            "rejected":rejected,"candidate":candidate}


def save(path,result):
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--report",type=Path)
    args=parser.parse_args()
    if args.out: args.out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d: result=suite(args.exe.resolve(),Path(d),args.out)
    report=args.report or (args.out/"verification.json" if args.out else None)
    if report: save(report,result)
    print(f'Verified {len(result["cases"])} collection programs, {len(result["rejected"])} refusals and a revision-bound edit.')
