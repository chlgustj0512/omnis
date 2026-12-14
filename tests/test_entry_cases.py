"""Typed entry data and execution of one structural edit across multiple inputs."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata
import zipfile

from test_file_sites import ROOT, call, forms, sha
from test_files import BYTE, ERROR, OPEN, SOURCE, entry, fn
from review_member_edit import case_view, overview, review


def suite(exe, work, out):
    native, rejections = {}, []

    def check(name, source, args, want):
        files = forms(exe, work, name, source)
        for f in files:
            for mode in (("run",) if f.suffix == ".obc" else ("run", "run-ir")):
                assert call(exe, mode, f, *args).decode().strip() == want, (name, f, mode)
            tree = json.loads(call(exe, "result-tree", f, *args))
            assert tree["artifactSha256"] == sha(f.read_bytes())
            trace = call(exe, "trace-operands", f, "--members", *args)
            assert json.loads(trace.splitlines()[-1])["value"] == want
        native[name] = want
        return files

    def reject(name, callback):
        try:
            callback()
        except ValueError:
            rejections.append(name)
            return
        raise AssertionError(name)

    for name, typ, value, want in (
            ("integer","integer","-"+"9"*80,"-"+"9"*80),
            ("rational","rational","-3 / 10","-3/10"),
            ("fixed","signed<8>","-128","-128"),
            ("bits","bits<4>","0b00_11","0b0011"),
            ("logic","logic","논리.모름","모름"),
            ("truth","boolean","참(true)","참"),
            ("text","text",'"--read-file, 한글"',"--read-file, 한글"),
            ("lists","list<list<integer>>","[[1,2],[]]","[[1, 2], []]"),
            ("options","option<integer>","none","없음"),
            ("unknown","관측<정수>",'관측.미확인("경기 전")','미확인("경기 전")'),
            ("failure","result<integer,text>",'err("종료")','실패("종료")'),
            ("arrays","array<integer,2>","배열<정수,2>.만들기(1,2)","배열[1, 2]")):
        src = fn(1,"main",[("v",typ)],typ,["return v"])
        check(name,src,["--arg",value],want)
    record = "1 record Card\n1-1 field nums type:list<rational>\n1-2 field note type:option<text>\n"
    src = record + fn(2,"main",[("a","list<Card>"),("b","integer")],"list<Card>",["return a"])
    saved = check("records",src,["--arg","[Card(nums:[2,1/4]),Card(nums:[])]","--arg","2"],
                  "[Card(nums: [2, 1/4], note: 없음), Card(nums: [], note: 없음)]")
    for path in saved:
        v = json.loads(call(exe,"result-at",path,"--member","1","--arg","[Card(nums:[3])]","--arg","4","--member","nums","--member","1"))
        assert v["value"]=="3" and v["type"]=="rational"
        unused = [call(exe,"trace-operands",path,"--members","--arg","[Card(nums:[3])]","--arg",n).splitlines()
                  for n in ("4","5")]
        assert unused[0][1:]==unused[1][1:] and json.loads(unused[0][0])["entryDataSha256"]!=json.loads(unused[1][0])["entryDataSha256"]
        equivalent = call(exe,"trace-operands",path,"--members","--arg","[Card(note:없음,nums:[6/2])]","--arg","+4")
        assert equivalent.splitlines()==unused[0]
    shadow = fn(1,"some",[("n","integer")],"integer",["return n"])+fn(2,"main",[("v","option<integer>")],"option<integer>",["return v"])
    check("constructor-name",shadow,["--arg","some(3)"],"있음(3)")
    cards = ("1 record Score module:Game visibility:public\n1-1 field value type:integer\n"
             "2 record Secret module:Game\n2-1 field value type:integer\n"
             +fn(3,"main",[("item","Game::Score")],"integer",["return item.value"]))
    for product in check("module-record",cards,["--arg","Game::Score(value:12)"],"12"):
        call(exe,"run",product,"--arg","Game::Secret(value:12)",error="E_VISIBILITY")

    data = work/"input.bin"
    data.write_bytes(b"abc")
    for i, pairs in enumerate(([("inputFile",SOURCE),("offset","integer")],[("offset","integer"),("inputFile",SOURCE)])):
        code = fn(2,"body",pairs,f"result<{BYTE},{ERROR}>",[OPEN,"return file.byte_at(r,offset)"])+entry(BYTE,ERROR,pairs)
        check("mixed"+str(i),code,(["--arg","1","--read-file",data] if i else ["--read-file",data,"--arg","1"]),
              "성공(성공(있음(98)))")
    bad = fn(1,"callme",[],"integer",["return 1"])+fn(2,"main",[("n","integer")],"integer",["return n"])
    for product in forms(exe,work,"bad",bad):
        for arg, code in (("callme()","E_ENTRY_DATA"),("1+2","E_ENTRY_DATA"),("1.1","E_TYPE"),
                          ("1 2","E_ENTRY_DATA"),("x","E_ENTRY_DATA"),('file.open_read(x)',"E_ENTRY_DATA")):
            call(exe,"run",product,"--arg",arg,error=code)
    for name,typ,arg,code in (("width","signed<8>","128","E_RANGE"),("bits-width","bits<4>","0b01","E_TYPE"),
                              ("capability",SOURCE,'"input.bin"',"E_TYPE"),("zero","rational","1/0","E_ZERO_DIVIDE")):
        for product in forms(exe,work,name,fn(1,"main",[("v",typ)],"integer",["return 2"])):
            call(exe,"run",product,"--arg",arg,error=code)
    korean = (ROOT/"examples/collections/추가경기.omni").read_text(encoding="utf8")
    # Include an independent entry whose returned text has no selected member.
    source = korean+"\n"+fn(3,"practice",[],"text",['return "연습"'])
    raw, pkg, image = check("extra",source,["--arg","false"],"배열[5, 0]")
    assert call(exe,"run",raw,"--arg","true").decode().strip()=="배열[5, 5]"
    cap = work/"extra.jsonl"
    cap.write_bytes(call(exe,"trace-operands",pkg,"--members","--arg","거짓"))
    assert cap.read_bytes()==call(exe,"trace-operands",pkg,"--members","--arg","false")
    cases = work/"extra.cases.json"
    template = json.loads((ROOT/"examples/collections/추가경기.cases.json").read_bytes())
    template["cases"].append({"name":"연습 점수 보존","entry":"practice","args":[],"expect":"unchanged"})
    def write(config):
        cases.write_text(json.dumps(config,ensure_ascii=False),encoding="utf8")
    write(template)
    args = {"exe":exe,"arguments":[("value","거짓")]}
    def check_cases(**kwargs):
        return review(cap,pkg,["0"],9,cases=cases,**args,**kwargs)
    single_run = review(cap,pkg,["0"],9,**args)
    assert all(d["available"] for d in single_run["choices"].values())
    report = check_cases()
    one, shared = [report["choices"][k] for k in ("single","shared")]
    assert not one["available"] and shared["available"]
    assert one["changedCount"]==1 and one["cases"][0]["changedCount"]==2
    assert [d["path"] for d in one["cases"][0]["differences"]]==[["0"],["1"]]
    assert all(r["cases"][1]["available"] and r["cases"][1]["changedCount"]==0 for r in (one,shared))
    assert overview(report)["choices"]["single"]["cases"]["failed"]==["추가 경기 있음"]
    first = overview(report)["choices"]["single"]["cases"]["firstFailure"]
    assert first["witness"]["path"]==["1"] and first["witness"]["after"]["value"]=="9"
    assert case_view(report,unicodedata.normalize("NFD","연습 점수 보존"))["choices"]["shared"]["changedCount"] == 0
    ticket = report["review"]
    original = pkg.read_bytes()
    blocked = work/"blocked.ons"
    reject("cross-input-spill",lambda:check_cases(publish="single",ticket=ticket,out=blocked))
    reject("missing-cases",lambda:review(cap,pkg,["0"],9,publish="shared",ticket=ticket,out=blocked,**args))
    reject("old-single-run-ticket",lambda:check_cases(publish="shared",ticket=single_run["review"],out=blocked))
    assert check_cases(limit=0)["review"]==ticket
    dest = work/"shared.ons"
    receipt = overview(check_cases(publish="shared",ticket=ticket,out=dest,limit=0))
    assert receipt["additionalCasesPassed"]==2 and receipt["changedCount"]==1
    for arg, want in (("참","배열[9, 9]"),("거짓","배열[9, 0]")):
        assert call(exe,"run",dest,"--arg",arg).decode().strip()==want
    assert call(exe,"run",dest,"practice").decode().strip()=="연습"
    if exe == (ROOT/"build/omnis.exe").resolve():
        cli = [sys.executable,"-X","utf8",ROOT/"experiments/ai_view/review_member_edit.py",cap,pkg,
               "--member","0","--new","9","--arg","거짓","--cases",cases]
        assert json.loads(subprocess.check_output(cli,timeout=45))==overview(report)
        assert json.loads(subprocess.check_output([*cli,"--case","추가 경기 있음"],timeout=45))==case_view(report,"추가 경기 있음")
        rejected = subprocess.run([*cli,"--publish","single","--review",ticket,"--out",blocked],capture_output=True,timeout=45)
        assert rejected.returncode==1 and not blocked.exists()
    changed = json.loads(cases.read_bytes())
    changed["cases"][0]["expect"]={"single":"selected","shared":"unchanged"}
    write(changed)
    wrong = check_cases()
    assert not wrong["choices"]["shared"]["available"] and wrong["review"]!=ticket
    reject("changed-expectation",lambda:check_cases(publish="shared",ticket=ticket,out=blocked))
    for name, scenario in (("unknown-rule",{"expect":"ignore"}),("missing-grant",{"args":[{"file":0}]}),
                           ("wrong-source-type",{"args":[{"value":"1"}]}),("extra-key",{"skipped":True})):
        write({"format":template["format"],"cases":[{**template["cases"][0],**scenario}]})
        reject(name,check_cases)
    cases.write_text('{"format":"omnis-review-cases/1","cases":[],"cases":[]}',encoding="utf8")
    reject("duplicate-field",check_cases)
    assert not blocked.exists() and pkg.read_bytes()==original
    write(template)
    # Additional file inputs are explicit grants. Different bytes with the
    # same observed output still invalidate a review.
    file_source = source+"\n"+fn(4,"audit",[("f",SOURCE),("label","text")],"text",["return label"])
    _, file_pkg, _ = forms(exe,work,"audit-file",file_source)
    file_cap = work/"file-cap.jsonl"
    file_cap.write_bytes(call(exe,"trace-operands",file_pkg,"--members","--arg","거짓"))
    file_cases = work/"file-cases.json"
    file_cases.write_text(json.dumps({"format":template["format"],"cases":[{"name":"파일 보존","entry":"audit",
                    "args":[{"file":0},{"value":'"ok"'}],"expect":"unchanged"}]}),encoding="utf8")
    def check_file(**kw):
        return review(file_cap,file_pkg,["0"],9,cases=file_cases,case_files=[data],**args,**kw)
    file_review = check_file()
    assert all(v["available"] for v in file_review["choices"].values())
    data.write_bytes(b"abd")
    reject("changed-file",lambda:check_file(publish="single",ticket=file_review["review"],out=blocked))
    assert not blocked.exists()

    # The primary input works for both edits. One extra execution fails on
    # division, but the remaining independent case must still be checked.
    code = fn(1,"score",[],"integer",["const x value:5","return x"])+fn(2,"main",[("divide","boolean")],"list<integer>",[
        "if value:divide\n@-1 then\n@-1-1 const y value:1/score()\n@-1-2 return [score()]\n@-2 else\n@-2-1 return [score()]"])
    _, bad_pkg, _ = forms(exe,work,"candidate-failure",code)
    bad_cap = work/"division.jsonl"
    bad_cap.write_bytes(call(exe,"trace-operands",bad_pkg,"--members","--arg","false"))
    other = work/"division-cases.json"
    other.write_text(json.dumps({"format":template["format"],"cases":[
        {"name":"division","args":[{"value":"true"}],"expect":"selected"},
        {"name":"without","args":[{"value":"false"}],"expect":"selected"}]}),encoding="utf8")
    refused = review(bad_cap,bad_pkg,["1"],0,cases=other,exe=exe,arguments=[("value","false")])
    for ch in refused["choices"].values():
        assert not ch["available"] and "E_ZERO_DIVIDE" in ch["cases"][0]["reason"] and ch["cases"][1]["available"]

    old = work/"old.exe"
    with zipfile.ZipFile(ROOT/"output/member-scope-0.23/trial-runtime.zip") as z:
        old.write_bytes(z.read("build/omnis.exe"))
    old_image = work/"old.obc"
    call(old,"build",pkg,old_image)
    assert old_image.read_bytes()==image.read_bytes()
    if out:
        out.mkdir(parents=True,exist_ok=True)
        for name,path in (("sample.ons",pkg),("sample.jsonl",cap),("cases.json",cases),("shared.ons",dest)):
            (out/name).write_bytes(path.read_bytes())
        (out/"review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    return {"exe":sha(exe.read_bytes()),"native":native,"rejected":rejections,"oldImageIdentical":True,
            "singleRun":overview(single_run),"multiple":overview(report),"receipt":receipt}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        report=suite(args.exe.resolve(),Path(temp),args.out)
    if args.out:
        (args.out/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(report["native"]),"data entry programs,",len(report["rejected"]),"review rejections")
