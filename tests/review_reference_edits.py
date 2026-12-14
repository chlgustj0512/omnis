"""Verify one-read repairs against independently authored packages and the previous VM."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

from review_record_reader_evidence import SAMPLE, source as branch_source
from review_upgrade_evidence import EXE, ROOT, call, sha
from source_fixture import fixed_id, pin


ARCHIVE = ROOT/"output/reader-records-0.23"
PRICE = """1 함수 청구액
1-1 입력 기본금액 종류:정수
1-2 입력 추가요금 종류:정수
1-3 출력 정수
1-4 반환 기본금액 + 기본금액
2 함수 주함수
2-1 출력 정수
2-2 반환 청구액(기본금액:7,추가요금:5)
"""


def fixtures():
    box = SAMPLE.read_text(encoding="utf8")
    branch = branch_source("replace","keep","primary")
    fresh = '성공(성공("읽음"))'
    expired = '성공(성공("expired"))'
    return {
        "box": {"function":"넘긴뒤확인","task":"인계 후 마지막 바이트를 새 보관함의 주표로 읽게 고쳐 줘. 예비표는 그대로 둬.",
                "broken":box,"correct":box.replace("바이트읽기(이전.주표","바이트읽기(이후.주표"),
                "edit":["1-9",0,"1-6","1-8"],"field":"value","expr":"파일.바이트읽기(이후.주표,0)",
                "before":[expired,expired],"after":[fresh,fresh],"diagnostic":"findings"},
        "branch": {"function":"넘긴뒤확인","task":"마지막 읽기가 두 조건 갈래에서 선택된 보관함의 주표를 쓰게 해 줘. 인계와 보관함 갱신은 그대로 둬.",
                   "broken":branch.replace("file.byte_at(shown.inner.primary,0)","file.byte_at(before.inner.primary,0)"),
                   "correct":branch,"edit":["1-9",0,"1-6","1-7"],"field":"value","expr":"file.byte_at(shown.inner.primary,0)",
                   "before":[expired,fresh],"after":[fresh,fresh],"diagnostic":"conditional"},
        "price": {"function":"청구액","task":"청구액은 기본금액에 추가요금을 더한 값이야. 덧셈의 오른쪽이 추가요금을 읽게 고쳐 줘.",
                  "broken":PRICE,"correct":PRICE.replace(" + 기본금액"," + 추가요금"),
                  "edit":["1-4",1,"1-1","1-2"],"field":"value","expr":"기본금액 + 추가요금",
                  "before":["14"],"after":["12"],"diagnostic":None}}


def packages(folder,name,case):
    src = folder/"program.omni"
    paths = []
    for label in ("broken","correct"):
        src.write_bytes(pin(case[label],"reference-edit/"+name,1,True).encode())
        pkg = folder/(label+".ons")
        call(EXE,"pack",pkg,src)
        paths.append(pkg)
    return paths


def run_cases(exe, target, name, folder):
    inputs = ["A","B"] if name!="price" else [None]
    traces,values = [],[]
    for label in inputs:
        if label:
            data = folder/(label+".bin")
            data.write_bytes(label.encode())
            trace = [json.loads(s) for s in call(exe,"trace-tasks",target,"--read-file",data).stdout.splitlines()]
            values.append(trace[-1]["value"])
            traces.append(trace[:-1])
        else:
            values.append(call(exe,"run",target).stdout.decode().strip())
    return {"outcomes":values,"traces":traces}


def choice_probe(folder, *, multi_hit=False):
    text=SAMPLE.read_text(encoding="utf8")
    text=re.sub(r"^1-9\b","1-10",text,flags=re.MULTILINE)
    extra=("1-9 상수 대안 값:보관함(주표:예비표,예비표:예비표)\n" if not multi_hit else
           "1-9 대조 값:파일.바이트읽기(이전.주표,0)\n1-9-1 경우 패턴:실패(e)\n1-9-1-1 상수 확인 값:1\n"
           "1-9-2 경우 패턴:성공(v)\n1-9-2-1 상수 확인 값:0\n")
    raw=folder/"choices.omni"
    raw.write_bytes(pin(text.replace("1-10 대조",extra+"1-10 대조"),"reader-choices",1,True).encode())
    pkg=folder/"choices.ons"
    call(EXE,"pack",pkg,raw)
    rev=json.loads(pkg.read_bytes())["revision"]
    adapter=ROOT/"experiments/ai_view/repair_reader.py"
    query=subprocess.run([sys.executable,"-X","utf8",adapter,"--choices",pkg,"넘긴뒤확인",rev],capture_output=True,timeout=30)
    if multi_hit:
        assert query.returncode==2 and "진단 한 건" in query.stderr.decode(),query.stderr
        assert not query.stdout
        return
    assert query.returncode==0,query.stderr.decode()
    receipt=json.loads(query.stdout)
    choices=receipt["choices"]
    assert {c["declaration"]["name"] for c in choices}=={"이후","대안"}
    values={}
    for c in choices:
        name=c["declaration"]["name"]
        dest=folder/(name+".ons")
        subprocess.run([sys.executable,"-X","utf8",adapter,pkg,dest,"넘긴뒤확인",c["declaration"]["id"],rev,"--id"],
                       check=True,capture_output=True,timeout=30)
        oracle=folder/(name+"-oracle.omni")
        oracle.write_bytes(raw.read_bytes().replace("바이트읽기(이전.주표".encode(),f"바이트읽기({name}.주표".encode()))
        expected=folder/(name+"-oracle.ons")
        call(EXE,"pack",expected,oracle)
        assert dest.read_bytes()==expected.read_bytes()
        assert json.loads(dest.read_bytes())["revision"]==c["candidateRevision"]
        values[name]=run_cases(EXE,dest,"box",folder)["outcomes"]
    assert values["이후"]==values["대안"]==['성공(성공("읽음"))']*2
    assert choices[0]["candidateRevision"]!=choices[1]["candidateRevision"]
    return {"receipt":receipt,"outcomes":values}


def verify(work):
    old = work/"previous.exe"
    with zipfile.ZipFile(ARCHIVE/"trial-runtime.zip") as archive:
        old.write_bytes(archive.read("build/omnis.exe"))
    assert sha(old.read_bytes())==json.loads((ARCHIVE/"manifest.json").read_bytes())["executable"]
    cases = {}
    for name,case in fixtures().items():
        folder=work/name
        folder.mkdir()
        src,answer=packages(folder,name,case)
        program=json.loads(src.read_bytes())
        rev=program["revision"]
        stmt,index,expect,target=case["edit"]
        # Display paths can change as ONS1 orders roots. Use the identities
        # assigned to the independently authored source nodes for the oracle.
        stmt,expect,target=[fixed_id(f"reference-edit/{name}/1/{p}") for p in (stmt,expect,target)]
        before=run_cases(EXE,src,name,folder)
        assert before["outcomes"]==case["before"]
        diagnostics=json.loads(call(EXE,"review-readers",src,status=int(case["diagnostic"]=="findings")).stdout)
        if case["diagnostic"]:
            hit,=diagnostics[case["diagnostic"]]
            assert hit["use"]["id"]==stmt and hit["binding"]["id"]==expect
        selected=json.loads(call(EXE,"read-refs",src,stmt).stdout)
        edit=folder/"edited.ons"
        call(EXE,"replace-ref",src,rev,edit,stmt,str(index),expect,target)
        # The old broad edit command is a control; it must produce this exact same package.
        patched=folder/"patched.ons"
        call(old,"patch",src,rev,patched,selected["statement"]["id"],case["field"],case["expr"])
        assert answer.read_bytes()==edit.read_bytes()==patched.read_bytes()
        clean=json.loads(call(EXE,"review-readers",edit).stdout)
        assert not clean["findings"] and not clean["conditional"]
        after=run_cases(EXE,edit,name,folder)
        assert after["outcomes"]==case["after"] and before["traces"]==after["traces"]
        images={}
        for generation,compiler in (("old",old),("current",EXE)):
            obc=folder/(generation+".obc")
            call(compiler,"build",edit,obc)
            images[generation]=sha(obc.read_bytes())
            for vm in (old,EXE):
                assert run_cases(vm,obc,name,folder)==after
        assert images["old"]==images["current"]
        cases[name]={"edit":[stmt,index,expect,target],"selected":selected,"before":before,"after":after,
                     "expectedRevision":json.loads(answer.read_bytes())["revision"],"packageSha256":sha(edit.read_bytes()),
                     "bytecodeSha256":images["current"],"diagnosis":case["diagnostic"]}
        if case["diagnostic"]:
            adapter=ROOT/"experiments/ai_view/repair_reader.py"
            named=folder/"named.ons"
            new_name="이후" if name=="box" else "shown"
            def request(label,base):
                return subprocess.run([sys.executable,"-X","utf8",adapter,src,named,case["function"],label,base],
                                      capture_output=True,timeout=30)
            for label,base in ((new_name,"0"*64),("존재하지않음",rev),("원본",rev)):
                assert request(label,base).returncode==2 and not named.exists()
            for attempt in range(2):
                res=request(new_name,rev)
                assert res.returncode==0,res.stderr.decode()
                assert named.read_bytes()==answer.read_bytes()
            cases[name]["namedReceipt"]=json.loads(res.stdout)
        if name=="price":
            other=folder/"other.ons"
            call(EXE,"replace-ref",src,rev,other,stmt,"0",expect,target)
            assert run_cases(EXE,other,name,folder)==after and other.read_bytes()!=answer.read_bytes()
            cases[name]["oppositeOperandAlsoReturns12"]=True
    choices=work/"alternatives"
    choices.mkdir()
    alternatives=choice_probe(choices)
    multi=work/"multiple"
    multi.mkdir()
    choice_probe(multi,multi_hit=True)
    return {"previous":sha(old.read_bytes()),"current":sha(EXE.read_bytes()),"cases":cases,
            "alternativeReaders":alternatives,"multipleDiagnosticsRejected":True}


def regress(out,stress):
    filename="stress.json" if stress else "regressions.json"
    prior=json.loads((ARCHIVE/filename).read_bytes())
    commands={name:row["args"] for name,row in prior["commands"].items()}
    for binary in prior["executables"]:
        commands["replace-ref-"+Path(binary).stem]=["tests/test_replace_reference.py","build/"+binary]
    report={"executables":{n:sha((ROOT/"build"/n).read_bytes()) for n in prior["executables"]},"commands":{}}
    for name,args in commands.items():
        r=subprocess.run([sys.executable,"-X","utf8",*args],cwd=ROOT,capture_output=True,timeout=240)
        report["commands"][name]={"args":args,"exit":r.returncode,"output":(r.stdout+r.stderr).decode("utf8","replace")}
        (out/filename).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        print(name,r.returncode,flush=True)
    if any(x["exit"] for x in report["commands"].values()):
        raise SystemExit(1)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--regress",choices=("normal","stress"))
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    if args.regress:
        regress(args.out,args.regress=="stress")
    else:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            work=Path(tmp)
            result=verify(work)
            for original,exported in (("broken.ons","보관함-이전.ons"),("edited.ons","보관함-수정.ons")):
                (args.out/exported).write_bytes((work/"box"/original).read_bytes())
        (args.out/"verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        print("Verified three single-reference repairs, old patch, both compilers and runtimes.")
