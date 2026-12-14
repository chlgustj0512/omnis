"""Real scope selection, exact one-read replay, and subsequent behaviour."""
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile
from test_build_impact import (ROOT, STAGE, FILES, EXE, TOOL, ok, execute, rejected, digest,
                               pin, fixed_id, packed, OUT as PREVIOUS)

OUT=ROOT/"output/build-names-0.23"
FRESH=ROOT/"build/omnis-names-seed.exe"
PRIOR=PREVIOUS/"OMNIS_입장권과변경범위_Windows-x64.zip"
EXAMPLE=ROOT/"tests/세조명.omni"
def uid(p,size=2): return fixed_id(f"lights{size}/0/"+p)
def ids(size=2,branch=2):
    return [uid(f"2-3-{branch}-{j}",size) for j in (1,2,3)]
def lights(work,size=2):
    text=EXAMPLE.read_text(encoding="utf8")
    text+="".join(f"\n{i} 함수 조명{i}\n{i}-1 출력 목록<정수>\n{i}-2 반환 조명(야간:거짓)\n" for i in range(3,size+1))
    return packed(work,"lights"+str(size),text)
def revision(path): return json.loads(path.read_bytes())["revision"]
def previous(work):
    stage=work/"prior"; stage.mkdir()
    with ZipFile(PRIOR) as z:
        for k in FILES: (stage/k).write_bytes(z.read(k))
    return stage/FILES[0]
def expected(day=80,night=40): return [[80,day,80],[40,night,40]]

def run(work,pkg,value,old):
    outputs={}
    for exe,label in ((TOOL,"omnis"),(old,"previous"),(EXE,"frozen"),(FRESH,"fresh")):
        obc=work/(pkg.stem+label+".obc")
        reply=ok(exe,"build",pkg,obc,*(["--stats"] if exe==TOOL else []))
        if exe==TOOL: stats=json.loads(reply)
        outputs[label]=digest(obc)
    assert len(set(outputs.values()))==1,outputs
    image=work/(pkg.stem+"omnis.obc")
    ok(TOOL,"check",image)
    assert json.loads(ok(TOOL,"run",image))==value==json.loads(ok(EXE,"run",pkg))
    return {"stats":stats,"value":value,"sha256":digest(pkg),"obc":outputs["omnis"]}

def demo(work,old):
    pkg=lights(work)
    base=revision(pkg)
    original=pkg.read_bytes()
    answers={}
    for source in (EXAMPLE,pkg):
        row=run(work,source,expected(),old)
        assert [row["stats"][k] for k in ("nameReads","nameWrites","nameCandidates","nameOverlaps")]==[7,0,8,1]
        answers[source.suffix]=row
    # OBC retains the input filename, source locations and any stable IDs.
    assert answers[".omni"]["value"]==answers[".ons"]["value"]
    for branch in (1,2):
        orig,new,stmt=ids(branch=branch)
        value=20 if branch==1 else 60
        probe=15 if branch==1 else 55
        def answer(n): return expected(night=n) if branch==1 else expected(day=n)
        reads=json.loads(ok(TOOL,"read-refs",pkg,stmt))["reads"]
        assert [v["target"]["id"] for v in reads]==[orig]*3
        for mode,target in (("ref",new),("int",str(value)),("int","-237"),("int",str(10**50+7))):
            label=f"{branch}-{mode}"+("-"+target if mode=="int" else "")
            dest=work/(label+".ons")
            cmd="replace-ref" if mode=="ref" else "replace-read-int"
            rev=ok(TOOL,cmd,pkg,base,dest,stmt,"1",orig,target).decode().strip()
            assert rev==revision(dest)
            initial=digest(dest)
            verify=["verify-read",pkg,base,dest,stmt,"1",orig,mode,target]
            assert json.loads(ok(TOOL,*verify))=={"verified":mode,"revision":rev}
            amount=value if mode=="ref" else int(target)
            row=run(work,dest,answer(amount),old)
            # Author the intended source independently with the same identities.
            code=EXAMPLE.read_text(encoding="utf8")
            wanted=code.replace(f"2-3-{branch}-3 반환 [기본, 기본,",f"2-3-{branch}-3 반환 [기본, "+("권장" if mode=="ref" else target)+",")
            check=work/"copy.omni"; check.write_bytes(pin(wanted,"lights2",0,True).encode())
            control=work/(label+"-control.ons")
            ok(FRESH,"pack",control,check)
            assert control.read_bytes()==dest.read_bytes()
            later=work/(label+"-later.ons")
            ok(TOOL,"patch",dest,rev,later,new,"value",str(probe))
            row["later"]=run(work,later,answer(probe if mode=="ref" else amount),old)
            assert digest(dest)==initial and original==pkg.read_bytes()
            answers[label]=row
    (OUT/"세조명.ons").write_bytes(original)
    return answers

def invalid(work):
    pkg=work/"lights2.ons"
    original=pkg.read_bytes()
    base=revision(pkg)
    old,new,site=ids()
    linked=work/"2-ref.ons"; fixed=work/"2-int-60.ons"
    extra=work/"other-change.ons"
    ok(TOOL,"patch",linked,revision(linked),extra,ids(branch=1)[1],"value","99")
    assert ok(EXE,"run",extra)==ok(EXE,"run",linked)==ok(EXE,"run",fixed)
    tail=work/"suffix.ons"; tail.write_bytes(linked.read_bytes()+b"\x00junk")
    other=work/"other.ons"; other.write_bytes(linked.read_bytes().replace(b'"revision":"',b'"revision":"0',1))
    def check(dest=linked,rev=base,stmt=site,index="1",before=old,mode="ref",after=new):
        return ["verify-read",pkg,rev,dest,stmt,index,before,mode,after]
    errors=[
        ("E_EDIT_MISMATCH",check(dest=fixed)),("E_EDIT_MISMATCH",check(mode="int",after="60")),
        ("E_EDIT_MISMATCH",check(dest=extra)),("E_EDIT_MISMATCH",check(dest=tail)),
        ("E_EDIT_MISMATCH",check(dest=other)),("E_EDIT_MISMATCH",check(dest=pkg)),
        ("E_REVISION",check(rev=revision(linked))),("E_ID",check(stmt="2-3-2-3")),
        ("E_PATCH",check(before=new)),("E_PATCH",check(index="3")),("E_PATCH",check(index="-1")),
        ("E_EDIT_MISMATCH",check(index="0")),("E_PATCH",check(after=old)),("E_TYPE",check(after=uid("2-1"))),
        ("E_ID",check(after=ids(branch=1)[1])),("E_PATCH",check(mode="int",after="60.0")),
        ("E_ARGUMENT",check(mode="guess")),("E_ID",check(after=fixed_id("missing")))]
    saved={f:digest(f) for f in work.glob("*.ons")}
    for code,args in errors: rejected(code,TOOL,*args)
    assert saved=={f:digest(f) for f in work.glob("*.ons")} and original==pkg.read_bytes()
    return [code for code,_ in errors]

def repeats(n):
    return ("1 function main\n1-1 output integer\n1-2 var total type:integer value:0\n"+
            "".join(f"1-{i} 반복 방식:각각 모음:[1] 이름:점수\n1-{i}-1 바꾸기 대상:total 값:total+점수\n"
                    for i in range(3,n+3))+f"1-{n+3} return total\n")

def scopes(work,prior):
    text=pin(EXAMPLE.read_text(encoding="utf8"),"lights2",0,True)
    def tagged(index): return '권장@"'+index+'"'
    def redirect(index): return text.replace("[기본, 기본, 기본]","[기본, "+tagged(index)+", 기본]")
    write="""1 function main
1-1 output integer
1-2 var x type:integer value:0
1-3 조건 값:거짓
1-3-1 참일때
1-3-1-1 변수 y 종류:정수 값:2
1-3-1-2 바꾸기 대상:y 값:y+10
1-3-1-3 바꾸기 대상:x 값:y
1-3-2 거짓일때
1-3-2-1 변수 y 종류:정수 값:3
1-3-2-2 바꾸기 대상:y 값:y+20
1-3-2-3 바꾸기 대상:x 값:y
1-4 return x
"""
    match="""1 함수 주함수
1-1 출력 정수
1-2 상수 a 종류:결과<정수,정수> 값:실패(8)
1-3 대조 값:a
1-3-1 경우 패턴:성공(v)
1-3-1-1 반환 v
1-3-2 경우 패턴:실패(v)
1-3-2-1 반환 v
"""
    rows={}
    for label,body,value in (
        ("write",write,23),("match",match,8),("bound",repeats(255),255),
        ("stale-label",text.replace("[기본, 기본, 기본]",'[기본, 이전@"'+ids(branch=1)[1]+'", 기본]',1),expected(night=20)),
        ("id-over-name",text.replace("[기본, 기본, 기본]",'[기본, 기본@"'+ids(branch=1)[1]+'", 기본]',1),expected(night=20)),
        ("physical-order","\n".join(reversed(write.splitlines()))+"\n",23)):
        src=work/(label+".omni"); src.write_bytes(body.encode())
        rows[label]=run(work,src,value,prior)
    assert rows["write"]["stats"]["nameWrites"]==4 and rows["match"]["stats"]["nameOverlaps"]==1
    assert rows["bound"]["stats"]["nameOverlaps"]==254
    assert rows["bound"]["stats"]["nameCandidates"]==1020
    expired=pin(write,"expired",0,True).replace("1-3-2-3 바꾸기 대상:x 값:y",
        '1-3-2-3 바꾸기 대상:x 값:y@"'+fixed_id("expired/0/1-3-1-1")+'"')
    failures={}
    for label,code,body in (
        ("wrong-branch","E_ID",redirect(ids(branch=1)[1])),
        ("unbound-id","E_ID",redirect(fixed_id("nowhere"))),
        ("expired-name","E_NAME",write.replace("1-4 return x","1-4 return y")),
        ("explicit-expired-after-hit","E_ID",expired),
        ("early","E_NAME",write.replace("1-2 var x type:integer value:0","1-2 var x type:integer value:x")),
        ("immutable","E_IMMUTABLE",write.replace("변수 y","상수 y")),
        ("shadow","E_NAME",write.replace("변수 y","변수 x")),
        ("overflow","E_RESOURCE",repeats(256)),
        ("expired-loop","E_NAME",repeats(2).replace("return total","return 점수")),
        ("immutable-loop","E_IMMUTABLE",repeats(2).replace("대상:total","대상:점수"))):
        src=work/(label+".omni"); src.write_bytes(body.encode())
        out=work/(label+".obc")
        answers=[rejected(code,exe,"build",src,out) for exe in (TOOL,EXE,FRESH,prior)]
        assert len(set(answers))==1 and not out.exists(),answers
        failures[label]=code
    return rows,failures

def mutants(work,prior):
    stage=work/"broken"; stage.mkdir()
    for k in FILES:
        if k!="contracts.obc": (stage/k).write_bytes((STAGE/k).read_bytes())
    tool=stage/FILES[0]; image=stage/"contracts.obc"
    src=STAGE/"contracts.omni"; text=src.read_text(encoding="utf8")
    test=work/"wrong.obc"
    image.write_bytes((prior.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",tool,"build",EXAMPLE,test)
    assert not test.exists()
    ok(TOOL,"build",EXAMPLE,work/"explicit.obc","--checker",image)
    checks={}
    for label,code,marker,change in (
        ("scope","E_NAME","605-6 조건 값:",'605-6 조건 값:참 또는 '),
        ("expired","E_BIND_PROFILE","613-6 반환 마무리(use:use,owner:empty,answer:answer)",
         '613-6 조건 값:목록.길이(candidates)>1\n613-6-1 참일때\n613-6-1-1 반환 연결답(state:"found",node:2)\n613-6-2 거짓일때\n613-7 반환 마무리(use:use,owner:empty,answer:answer)'),
        ("wrong","E_BIND_PROFILE","613-6 반환 마무리(use:use,owner:empty,answer:answer)",'613-6 반환 연결답(state:"found",node:256)'),
        ("failure","E_BIND_PROFILE","613-6 반환 마무리(use:use,owner:empty,answer:answer)",'613-6 반환 연결답(state:"other",node:0)'),
        ("layout","E_BIND_PROFILE","613-3 출력 연결답","613-3 출력 정수")):
        if label=="layout":
            body=text.replace(marker,change).replace("613-6 반환 마무리(use:use,owner:empty,answer:answer)","613-6 반환 3")
        else:
            assert text.count(marker)==1
            body=text.replace(marker,change)
        broken=work/(label+"-checker.omni"); broken.write_bytes(body.encode())
        draft=broken.with_suffix(".obc")
        ok(FRESH,"build",broken,draft)
        image.write_bytes(draft.read_bytes())
        rejected(code,tool,"build",EXAMPLE,test)
        assert not test.exists()
        checks[label]=code
    return checks

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d); old=previous(work)
        data={"toolSha256":{n:digest(STAGE/n) for n in FILES},"source":digest(EXAMPLE),
              "previous":digest(PRIOR),"fresh":digest(FRESH),"seed":digest(EXE)}
        data["demo"]=demo(work,old)
        data["invalid"]=invalid(work)
        print("PASS one-read replay and subsequent changes",flush=True)
        data["scopes"],data["diagnostics"]=scopes(work,old)
        data["mutants"]=mutants(work,old)
        (OUT/"names.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",data["diagnostics"],data["mutants"])
if __name__=="__main__": main()
