"""Verify conditional call edits, lexical bindings, inactive observations and old bytecode."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from test_file_sites import ROOT, call, forms, sha
from test_files import fn
from review_member_edit import overview, review
from review_binding_options import display, inspect_bindings


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")


def node(package, kind, name):
    return next(n for n in read(package)["nodes"] if n["kind"]==kind and n["attributes"].get("name")==name)


def suite(exe, work, out=None):
    prior = ROOT/"output/call-sites-0.23"
    base, cases = prior/"prepared.ons", prior/"conditional.cases.json"
    original = read(base)
    pkg = work/"prepared.ons"
    correction = node(base,"function","첫경기정정")["id"]
    # An already prepared example must support the same idempotent native retry.
    if out and (ROOT/"output/guarded-calls-0.23/prepared.ons").is_file():
        shutil.copyfile(ROOT/"output/guarded-calls-0.23/prepared.ons",pkg)
    def prepare():
        return call(exe,"guard-function",base,original["revision"],pkg,correction,"조건부첫경기정정").decode().strip()
    rev = prepare()
    prepared = pkg.read_bytes()
    assert prepare()==rev and pkg.read_bytes()==prepared
    current = read(pkg)
    existing = {n["id"]:n for n in original["nodes"]}
    assert current["revision"]==rev and current["packageId"]==original["packageId"]
    assert current["extensions"]==original["extensions"] and len(current["nodes"])==len(existing)+9
    assert {n["id"]:n for n in current["nodes"] if n["id"] in existing}==existing
    assert [i for i in current["roots"] if i in existing]==original["roots"]
    blocked=[]
    def rejected(name, operation):
        try:
            operation()
        except ValueError:
            blocked.append(name)
            return
        raise AssertionError(name)
    def trace(package, name, *args):
        path=work/name
        path.write_bytes(call(exe,"trace-operands",package,"--members","--call-sites",*args))
        return path
    active=trace(pkg,"two-games.jsonl","--arg","참")
    inactive=trace(pkg,"one-game.jsonl","--arg","거짓")
    connection=[("적용여부","추가경기")]
    def inspect(on, **overrides):
        opts=dict(exe=exe,arguments=[("value","참" if on else "거짓")],cases=cases,
                  call_adapter="조건부첫경기정정",call_args=connection,
                  primary_expect="selected" if on else "unchanged")
        return review(active if on else inactive,pkg,["0"],9,**{**opts,**overrides})
    full, preserved = inspect(True), inspect(False)
    assert full["format"]==preserved["format"]=="omnis-member-edit-review/4"
    assert full["review"]!=preserved["review"]
    assert all(r["choices"]["single"]["available"] and not r["choices"]["shared"]["available"] for r in (full,preserved))
    assert preserved["choices"]["single"]["appliedIn"]=="두 경기" and preserved["choices"]["single"]["changedCount"]==0
    assert inspect(False,limit=0)["review"]==preserved["review"]
    assert not inspect(False,primary_expect="selected")["choices"]["single"]["available"]
    old_choice=inspect(True,call_adapter="첫경기정정",call_args=[])
    assert not any(s["available"] for s in old_choice["choices"].values())
    target=work/"conditional.ons"
    rejected("wrong-observation-ticket",lambda:inspect(False,publish="single",ticket=full["review"],out=target))
    rejected("shared-contract",lambda:inspect(False,publish="shared",ticket=preserved["review"],out=target))
    rejected("missing-case-sheet",lambda:inspect(False,cases=None))
    for name, mapping in (("missing",[]),("duplicate",connection*2),("unknown-input",[("unused","추가경기")]),
                          ("wrong-type",[("적용여부","둘째점수")]),("out-of-scope",[("적용여부","원래값")])):
        rejected(name,lambda:inspect(True,call_args=mapping))
    assert not target.exists()
    sheet=work/"cases.json"
    single_case=read(cases)
    single_case["cases"]=single_case["cases"][:1]
    write(sheet,single_case)
    no_witness=inspect(False,cases=sheet)
    assert not no_witness["choices"]["single"]["available"] and "같은 시작 함수" in no_witness["choices"]["single"]["reason"]
    rejected("no-positive-witness",lambda:inspect(False,cases=sheet,publish="single",ticket=no_witness["review"],out=target))
    explicit_entry=read(cases)
    explicit_entry["cases"][1]["entry"]="주함수"
    write(sheet,explicit_entry)
    assert inspect(False,cases=sheet)["choices"]["single"]["appliedIn"]=="두 경기"
    receipt=overview(inspect(False,publish="single",ticket=preserved["review"],out=target))
    assert receipt["appliedIn"]=="두 경기" and receipt["additionalCasesPassed"]==3
    second=work/"from-active.ons"
    inspect(True,publish="single",ticket=full["review"],out=second)
    assert second.read_bytes()==target.read_bytes()
    edit=full["choices"]["single"]["operation"]
    _,site,pc,callee,adapter,source=edit
    def at(label):
        return json.loads(call(exe,"call-at-pc",pkg,label,str(pc),"--bindings"))["bindings"]
    visible=at(site)
    assert visible==at(site.upper())==at(full["caller"]["statement"]["path"])
    assert {b["name"] for b in visible}=={"추가경기","둘째점수"}
    assert full["caller"]["bindings"][0]["source"]["id"]==source
    own_parameter=node(pkg,"input","적용여부")["id"]
    invalid=work/"invalid.ons"
    failed=subprocess.run([exe,"wrap-call",pkg,rev,invalid,site,str(pc),callee,adapter,own_parameter],capture_output=True)
    assert failed.returncode and not invalid.exists() and b"E_" in failed.stderr
    blocked.append("native-out-of-scope")
    prior_exe=work/"previous.exe"
    with ZipFile(prior/"trial-runtime.zip") as archive:
        prior_exe.write_bytes(archive.read("build/omnis.exe"))
    image=work/"candidate.obc"
    old_image=work/"previous.obc"
    call(exe,"build",target,image)
    call(prior_exe,"build",target,old_image)
    assert image.read_bytes()==old_image.read_bytes()
    scores={}
    for engine in (exe,prior_exe):
        for artifact in (target,image):
            for flag,want in (("false","배열[5, 0]"),("true","배열[9, 5]")):
                scores[flag]=call(engine,"run",artifact,"--arg",flag).decode().strip()
                assert scores[flag]==want
            scores["practice"]=call(engine,"run",artifact,"practice").decode().strip()
            assert scores["practice"]=="연습"
            assert call(engine,"run",artifact,"조건부첫경기정정","--arg","6","--arg","true").decode().strip()=="6"
    # A second entry delegates to main with the flag enabled. Its changed score
    # must never stand as the sole positive witness for edits reviewed in main.
    program=(fn(1,"score",[],"integer",["const base value:5","return base"])
             +fn(2,"main",[("extra","boolean")],"array<integer,1>",["return array<integer,1>.of(score())"])
             +fn(3,"other",[],"array<integer,1>",["return main(true)"])
             +fn(4,"adapt",[("n","integer"),("enable","boolean"),("amount","integer")],"integer",[
                 "if value:enable\n@-1 then\n@-1-1 return n+amount\n@-2 else\n@-2-1 return n"]))
    program=program.replace("2-3 return","2-3 const addend value:4\n2-4 return")
    _, custom, _=forms(exe,work,"two-bindings",program)
    cap=trace(custom,"custom.jsonl","--arg","false")
    def custom_review():
        return review(cap,custom,["0"],9,exe=exe,arguments=[("value","false")],cases=sheet,
                      call_adapter="adapt",call_args=[("amount","addend"),("enable","extra")],primary_expect="unchanged")
    rows={"format":"omnis-review-cases/1","cases":[{"name":"다른 함수","entry":"other","args":[],"expect":"selected"}]}
    write(sheet,rows)
    r=custom_review()
    assert r["choices"]["single"]["cases"][0]["available"] and not r["choices"]["single"]["available"]
    assert "같은 시작 함수" in r["choices"]["single"]["reason"]
    rows["cases"].append({"name":"같은 함수","entry":"main","args":[{"value":"true"}],"expect":"selected"})
    write(sheet,rows)
    r=custom_review()
    assert r["choices"]["single"]["available"] and r["choices"]["single"]["appliedIn"]=="같은 함수"
    assert [b["parameter"] for b in r["caller"]["bindings"]]==["enable","amount"]
    # Even a failing calculation is skipped when the caller supplies false.
    _, fault, _=forms(exe,work,"fault",fn(1,"risk",[("n","integer")],"integer",["const q value:1/n","return n"]))
    guarded=work/"lazy.ons"
    call(exe,"guard-function",fault,read(fault)["revision"],guarded,node(fault,"function","risk")["id"],"whenReady")
    assert call(exe,"run",guarded,"whenReady","--arg","0","--arg","false").strip()==b"0"
    call(exe,"run",guarded,"whenReady","--arg","0","--arg","true",error="E_ZERO_DIVIDE")
    preserved_values={}
    for index,(typ,value,want) in enumerate((
            ("option<integer>","none","없음"),("관측<정수>",'관측.미확인("경기 전")','미확인("경기 전")'),
            ("result<integer,text>",'err("종료")','실패("종료")'),("logic","논리.모름","모름"),
            ("integer","9"*80,"9"*80))):
        _,values_pkg,_=forms(exe,work,f"state-{index}",fn(1,"identity",[("v",typ)],typ,["return v"]))
        gated=work/f"state-guard-{index}.ons"
        call(exe,"guard-function",values_pkg,read(values_pkg)["revision"],gated,node(values_pkg,"function","identity")["id"],"when")
        for flag in ("false","true"):
            assert call(exe,"run",gated,"when","--arg",value,"--arg",flag).decode().strip()==want
        preserved_values[typ]=want
    # Two modules may each own the same record and function spellings. Keep
    # nominal type IDs and visibility, including when retrying publication.
    modules=""
    for offset,mod in ((0,"league"),(2,"studio")):
        modules+=(f"{offset+1} record Score module:{mod} visibility:package\n"
                  f"{offset+1}-1 field points type:integer\n"
                  f"{offset+2} function fix module:{mod} visibility:package\n"
                  f"{offset+2}-1 input n type:Score\n{offset+2}-2 output Score\n{offset+2}-3 return n\n")
    _,modpkg,_=forms(exe,work,"module-guards",modules+fn(5,"main",[],"integer",["return 0"]))
    modguard=work/"league.ons"
    modfix=next(n for n in read(modpkg)["nodes"] if n["kind"]=="function" and n["attributes"].get("module")=="league")
    op=("guard-function",modpkg,read(modpkg)["revision"],modguard,modfix["id"],"ifReady")
    assert call(exe,*op)==call(exe,*op)
    generated=node(modguard,"function","ifReady")
    assert generated["attributes"]=={"name":"ifReady","module":"league","visibility":"package"}
    by_id={n["id"]:n for n in read(modguard)["nodes"]}
    def first_type(f):
        return by_id[f["children"][0]["id"]]["attributes"]["type"]
    assert first_type(generated)==first_type(modfix)
    call(exe,"guard-function",base,original["revision"],invalid,correction,"main",error="E_ENTRY")
    assert not invalid.exists()
    view_work=work/"view"
    view_work.mkdir()
    table,reports,_,_=inspect_bindings(view_work,pkg,None,0,9,"조건부첫경기정정","적용여부",exe=exe)
    assert table["inputs"]==[[False],[True]] and table["original"]==[[5,0],[5,5]]
    assert table["options"]=={"추가경기":[[5,0],[9,5]]}
    sentence=display(table,reports,"effects","ko")
    assert sentence["review"]==table["review"] and "결과[0]의 5가 9" in sentence["verifiedOptions"]["추가경기"]
    for malformed in ({**table,"inputs":[[False]]},{**table,"options":{"추가경기":[[5,0],[9,9]]}},
                      {**table,"options":{"추가경기":[[9,0],[9,5]]}}):
        shown=display(malformed,reports,"effects","ko")
        assert "tableReason" in shown and shown["options"]==malformed["options"] and "verifiedOptions" not in shown
    if exe==(ROOT/"build/omnis.exe").resolve():
        cli=[sys.executable,"-X","utf8",ROOT/"experiments/ai_view/review_binding_options.py",pkg,"--member","0",
             "--new","9","--adapter","조건부첫경기정정","--parameter","적용여부"]
        assert json.loads(subprocess.check_output(cli,timeout=45))==sentence
    if out:
        out.mkdir(parents=True,exist_ok=True)
        for path in (pkg,active,inactive,target,image):
            shutil.copyfile(path,out/path.name)
        for name,value in (("review",full),("inactive-review",preserved),("receipt",receipt),("before",old_choice),
                           ("truth-table",table),("effects",sentence)):
            write(out/(name+".json"),value)
    return {"executable":sha(exe.read_bytes()),"game":scores,"receipt":receipt,"rejected":blocked,
            "package":rev,"previousBytecodeIdentical":True,"twoBindings":r["caller"]["bindings"],
            "inactiveAdapterSkipped":True,"otherEntryWitnessRejected":True,"moduleTypePreserved":True,
            "retainedNodes":len(existing),"preservedValues":preserved_values}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path,nargs="?",default=ROOT/"build/omnis.exe")
    parser.add_argument("--out",type=Path)
    params=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        proof=suite(params.exe.resolve(),Path(tmp),params.out)
    if params.out:
        write(params.out/"verification.json",proof)
    print("PASS conditional calls, witnesses, bindings and previous runtime")
