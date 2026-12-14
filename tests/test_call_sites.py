"""Keep the original call and bind one result adapter to its checked execution site."""
import argparse
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from test_file_sites import ROOT, call, forms, pin, sha
from test_files import OPEN, READER, SOURCE, entry, fn
from review_member_edit import case_view, overview, review
from operand_history import explain


def suite(exe, work, out):
    prior = ROOT/"output/entry-cases-0.23"
    base = prior/"sample.ons"
    adapter = (ROOT/"examples/collections/첫경기정정.omni").read_text(encoding="utf8")
    fragment = work/"adapter.omni"
    fragment.write_text(pin(adapter,"call-site-adapter",0,False), encoding="utf8")
    pkg = work/"prepared.ons"
    call(exe,"edit",base,json.loads(base.read_bytes())["revision"],pkg,"insert",fragment,"last","roots")
    cases = prior/"cases.json"
    blocked = []
    def reject(label, callback):
        try:
            callback()
        except ValueError as err:
            blocked.append(label)
            return str(err)
        raise AssertionError(label)
    def capture(package, *args, extended=True):
        return call(exe,"trace-operands",package,"--members",*(["--call-sites"] if extended else []),*args)
    cap = work/"game.jsonl"
    old = work/"game-v2.jsonl"
    cap.write_bytes(capture(pkg,"--arg","거짓"))
    old.write_bytes(capture(pkg,"--arg","거짓",extended=False))
    args = dict(arguments=[("value","거짓")],cases=cases,exe=exe)
    at = dict(call_adapter="첫경기정정")
    def check(record=cap, **kw):
        return review(record,pkg,["0"],9,**args,**kw)
    failed = check(old)
    assert not failed["choices"]["single"]["available"]
    report = check(**at)
    upgraded = check(old,**at)
    assert upgraded["caller"]==report["caller"]
    assert report["format"]=="omnis-member-edit-review/3"
    chosen = report["choices"]["single"]
    assert chosen["available"] and chosen["operation"][0]=="wrap-call"
    assert [x["changedCount"] for x in chosen["cases"]]==[1,0]
    assert case_view(report,"추가 경기 있음")["choices"]["single"]["available"]
    site, pc, callee, wrapper = chosen["operation"][1:]
    assert report["caller"]["statement"]["id"]==site
    assert check(call_adapter=wrapper,call_event=report["caller"]["event"])["review"]==report["review"]
    dest = work/"first.ons"
    reject("old-ticket",lambda:check(**at,publish="single",ticket=failed["review"],out=dest))
    reject("wrong-event",lambda:check(**at,call_event=1))
    reject("unknown-function",lambda:check(call_adapter="없는함수"))
    assert not dest.exists()
    receipt = overview(check(**at,publish="single",ticket=report["review"],out=dest))
    assert receipt["changedCount"]==1 and receipt["additionalCasesPassed"]==2
    back = work/"candidate.obc"
    call(exe,"build",dest,back)
    previous=work/"previous.exe"
    with ZipFile(prior/"trial-runtime.zip") as archive:
        previous.write_bytes(archive.read("build/omnis.exe"))
    prior_image=work/"previous.obc"
    call(previous,"build",dest,prior_image)
    assert prior_image.read_bytes()==back.read_bytes()
    assert call(previous,"trace-operands",pkg,"--members","--arg","거짓")==old.read_bytes()
    assert call(previous,"run",back,"--arg","참").decode().strip()=="배열[9, 5]"
    for form in (dest,back):
        assert call(exe,"run",form,"--arg","false").decode().strip()=="배열[9, 0]"
        assert call(exe,"run",form,"--arg","true").decode().strip()=="배열[9, 5]"
        assert call(exe,"run",form,"practice").decode().strip()=="연습"
        assert call(exe,"run",form,"첫경기정정","--arg","6").decode().strip()=="6"
    assert call(exe,"run",base,"--arg","true").decode().strip()=="배열[5, 5]"
    assert report["choices"]["shared"]["operation"][0]=="patch"
    # Bind the SAME requested scoreboards to both proposals. A wrong scope
    # must be unpublishable even if the model or the operator selects it.
    full_cap=work/"two-games.jsonl"
    full_cap.write_bytes(capture(pkg,"--arg","참"))
    goals={}
    sheets=[]
    def scoreboard(values):
        return {"result":{"type":"array<integer,2>","array":[{"type":"integer","value":str(v)} for v in values]}}
    for goal,one,two,want in (("first",[9,0],[9,5],["single"]),("default",[9,0],[9,9],["shared"]),
                               ("conditional",[5,0],[9,5],[])):
        sheet=work/(goal+".cases.json")
        sheet.write_text(json.dumps({"format":"omnis-review-cases/1","cases":[
            {"name":"첫 경기만","args":[{"value":"거짓"}],"expect":scoreboard(one)},
            {"name":"두 경기","args":[{"value":"참"}],"expect":scoreboard(two)},
            {"name":"연습","entry":"practice","args":[],"expect":"unchanged"}]},ensure_ascii=False,indent=2),encoding="utf8")
        sheets.append(sheet)
        goal_args=dict(exe=exe,cases=sheet,arguments=[("value","참")],**at)
        check_goal=review(full_cap,pkg,["0"],9,**goal_args)
        eligible=[k for k,v in check_goal["choices"].items() if v["available"]]
        assert eligible==want
        for scope in ("single","shared"):
            decision=work/f"{goal}-{scope}.ons"
            def save_scope():
                return review(full_cap,pkg,["0"],9,**goal_args,publish=scope,ticket=check_goal["review"],out=decision)
            if scope in eligible:
                save_scope()
                assert [call(exe,"run",decision,"--arg",v).decode().strip() for v in ("거짓","참")]==[
                    "배열"+str(one),"배열"+str(two)]
            else:
                reject(goal+"-"+scope,save_scope)
                assert not decision.exists()
        goals[goal]={"eligible":eligible,"targets":[one,two],"review":check_goal["review"]}
    for label, position, target, apply, error in (
        ("pc-mismatch",pc-1,callee,wrapper,"E_PATCH"),
        ("callee-mismatch",pc,wrapper,wrapper,"E_PATCH"),
        ("wrong-arity",pc,callee,callee,"E_TYPE")):
        bad = work/(label+".ons")
        call(exe,"wrap-call",pkg,report["base"],bad,site,str(position),target,apply,error=error)
        assert not bad.exists()
        blocked.append(label)
    if exe==(ROOT/"build/omnis.exe").resolve():
        cli = [sys.executable,"-X","utf8",ROOT/"experiments/ai_view/review_member_edit.py",cap,pkg,"--member","0",
               "--new","9","--arg","거짓","--cases",cases,"--call-adapter","첫경기정정"]
        assert json.loads(subprocess.check_output(cli,timeout=45))==overview(report)

    # Two identical callee IDs and argument trees inside the SAME statement.
    code = fn(2,"score",[("n","integer")],"integer",["return n+0"])+fn(3,"main",[("n","integer")],
             "list<integer>",["return [score(n),score(n)]"])+adapter
    _, twins, image = forms(exe,work,"twins",code)
    traces = {}
    for p in (twins,image):
        raw = capture(p,"--arg","5")
        sites = [explain(io.BytesIO(raw),member_path=[key]) for key in ("1","2")]
        addr = [next(iter(s["callers"].values())) for s in sites]
        assert addr[0]["site"]==addr[1]["site"] and addr[0]["pc"]!=addr[1]["pc"]
        traces[p.suffix]=addr
    twins_cap = work/"twins.jsonl"
    twins_cap.write_bytes(capture(twins,"--arg","5"))
    unchanged = work/"unchanged.json"
    unchanged.write_text(json.dumps({"format":"omnis-review-cases/1","cases":[
        {"name":"6점 보존","args":[{"value":"6"}],"expect":"unchanged"}]}),encoding="utf8")
    for key,want in (("1","[9, 5]"),("2","[5, 9]")):
        opts = dict(exe=exe,arguments=[("value","5")],cases=unchanged,**at)
        preview = review(twins_cap,twins,[key],9,**opts)
        assert preview["choices"]["single"]["available"] and not preview["choices"]["shared"]["available"]
        product = work/(key+".ons")
        review(twins_cap,twins,[key],9,publish="single",ticket=preview["review"],out=product,**opts)
        assert call(exe,"run",product,"--arg","5").decode().strip()==want
        assert call(exe,"run",product,"--arg","6").decode().strip()=="[6, 6]"
        # A v3 capture still contains the original two score calls after wrapping.
        raw = capture(product,"--arg","5")
        rows = list(map(json.loads,raw.splitlines()))
        assert sum(isinstance(r,dict) and r.get("event")=="caller" for r in rows)==3

    # Direct returns through two functions can correspond to distinct edits.
    code = (adapter+fn(2,"inner",[],"integer",["const a value:5","return a"])
            +fn(3,"outer",[],"integer",["return inner()"])+fn(4,"main",[],"list<integer>",["return [outer()]"]))
    _, nest, _ = forms(exe,work,"nested",code)
    nest_cap = work/"nested.jsonl"
    nest_cap.write_bytes(capture(nest))
    msg = reject("ambiguous-return",lambda:review(nest_cap,nest,["1"],9,exe=exe,**at))
    assert "outer" in msg and "inner" in msg
    packet = explain(io.BytesIO(nest_cap.read_bytes()),member_path=["1"])
    for event in packet["callers"]:
        assert review(nest_cap,nest,["1"],9,exe=exe,call_event=int(event),**at)["choices"]["single"]["available"]

    # An adapter may not cross a module's private visibility boundary even
    # when the client knows its UUID. The package loader checks the binding.
    private = code.replace("함수 첫경기정정","함수 첫경기정정 module:League")
    _, hidden, _ = forms(exe,work,"private",private)
    private_cap = work/"private.jsonl"
    private_cap.write_bytes(capture(hidden))
    event = next(iter(explain(io.BytesIO(private_cap.read_bytes()),member_path=["1"])["callers"]))
    denied = review(private_cap,hidden,["1"],9,exe=exe,call_adapter="League::첫경기정정",call_event=int(event))
    assert not denied["choices"]["single"]["available"] and "E_VISIBILITY" in denied["choices"]["single"]["reason"]
    blocked.append("private-module")

    # Keep the original observable reads, including their relative order.
    read_score = fn(2,"readScore",[("r",READER),("pos","integer")],"integer",[
        "대조 값:file.byte_at(r,pos)\n@-1 경우 패턴:성공(b)\n@-1-1 return 5"
        "\n@-2 경우 패턴:실패(e)\n@-2-1 return 6"])
    body = fn(3,"body",[("inputFile",SOURCE)],"result<list<integer>,file.error>",[
        OPEN,"return ok([readScore(r:r,pos:0),readScore(pos:1,r:r)])"])
    _, with_file, _ = forms(exe,work,"read-game",adapter+read_score+body+entry("list<integer>"))
    grant=work/"two-bytes.bin"
    grant.write_bytes(b"AB")
    selected_file=work/"reads.jsonl"
    selected_file.write_bytes(capture(with_file,"--read-file",grant))
    file_args=dict(exe=exe,inputs=[grant],**at)
    file_review=review(selected_file,with_file,["1"],9,**file_args)
    assert file_review["choices"]["single"]["available"]
    retained=work/"retained.ons"
    review(selected_file,with_file,["1"],9,publish="single",ticket=file_review["review"],out=retained,**file_args)
    reads=[]
    for product in (with_file,retained):
        raw=capture(product,"--read-file",grant)
        events=[r for r in map(json.loads,raw.splitlines()) if isinstance(r,dict) and r.get("event")=="file-read"]
        reads.append([{k:r[k] for k in ("actor","grant","operation","offset","state","bytes")} for r in events])
    assert reads[0]==reads[1] and [(r["offset"],r["state"]) for r in reads[0]]==[(0,"data"),(1,"data")]
    assert "[9, 5]" in call(exe,"run",retained,"--read-file",grant).decode()
    rows = list(map(json.loads,cap.read_bytes().splitlines()))
    def explain_rows(rs):
        return explain(io.BytesIO(b"".join(json.dumps(r).encode()+b"\n" for r in rs)),member_path=["0"])
    reject("missing-caller",lambda:explain_rows([r for r in rows if not isinstance(r,dict) or r.get("event")!="caller"]))
    reject("wrong-return",lambda:explain_rows([{**r,"returnEvent":1} if isinstance(r,dict) and r.get("event")=="caller"
                                                else r for r in rows]))
    if out:
        out.mkdir(parents=True,exist_ok=True)
        for path in (cap,old,pkg,dest,back,fragment,full_cap,*sheets):
            shutil.copyfile(path,out/path.name)
        for name, data in (("review",report),("before",failed),("receipt",receipt)):
            (out/(name+".json")).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    return {"executable":sha(exe.read_bytes()),"receipt":receipt,"rejected":blocked,"sameStatement":traces,
            "nestedTargets":len(packet["callers"]),"fileReadsBeforeAndAfter":reads,"commonExpectations":goals,
            "previousBytecodeIdentical":True,"previousV2TraceIdentical":True,
            "game":{"false":[9,0],"true":[9,5],"practice":"연습"}}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path,nargs="?",default=ROOT/"build/omnis.exe")
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        evidence=suite(args.exe.resolve(),Path(folder),args.out)
    if args.out:
        (args.out/"verification.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS call-site review, identical calls, nested returns, v2/v3 captures and guarded publication")
