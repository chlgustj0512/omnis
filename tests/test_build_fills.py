"""Verify the argument contracts against the frozen and fresh interpreters.
Exercise the name-based editor against independent source and ordinal replay."""
import json
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
import tempfile
from threading import Barrier
from unicodedata import normalize
from zipfile import ZipFile
from test_build_members import (OUT as PREVIOUS,ROOT,STAGE,FILES,TOOL,EXE,ok,execute,rejected,
                                packed,revision,pin,digest,uid,find,change,POINTS,BONUS,FINAL,CASES,HEAD)

OUT=ROOT/"output/build-fills-0.23"
FRESH=ROOT/"build/omnis-fills-seed.exe"
PRIOR=PREVIOUS/"OMNIS_결승점수와입력찾기_Windows-x64.zip"
EXAMPLE=ROOT/"tests/배송표.omni"
QTY=["주함수","field","주문","수량"]
SHIP=["주함수","input","결제","운송료"]
COPY=["--form","copy"]
FIRST=[*QTY,"추가수량","int","6",*COPY]
SECOND=[*SHIP,"배송비","int","0"]
REQUEST=[*FIRST,"--and",*SECOND]

def previous(root):
    stage=root/"prior";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for n in FILES: (stage/n).write_bytes(z.read(n))
    return stage/FILES[0]

def check(work,old,src,wanted):
    doc=work/(src.name+".obc")
    info=json.loads(ok(TOOL,"build",src,doc,"--stats"))
    ok(TOOL,"check",doc)
    actual=json.loads(ok(TOOL,"run",doc))
    assert actual==wanted,(src,actual,wanted)
    for k,exe in enumerate((EXE,FRESH,old)):
        path=work/(src.name+str(k)+".obc")
        ok(exe,"build",src,path)
        assert path.read_bytes()==doc.read_bytes()
    return {"sha256":digest(src),"obc":digest(doc),"value":actual,"stats":info}

def demo(work,old):
    text=EXAMPLE.read_text(encoding="utf8")
    pkg=packed(work,"shipping",text); base=revision(pkg); before=digest(pkg)
    dest=work/"free.ons"; later=work/"later.ons"
    queries={"all":find(pkg,*QTY,"--list"),"first":find(pkg,*QTY,"--form","record","--list"),
             "copy":find(pkg,*QTY,*COPY,"--list"),"shipping":find(pkg,*SHIP,"--list")}
    assert [v["count"] for v in queries.values()]==[3,2,1,1]
    a,b=queries["copy"],queries["shipping"]
    assert a["index"]==1 and b["index"]==3
    assert [a["from"],b["from"]]==["추가수량","배송비"]
    assert [a["old"],b["old"]]==[uid("1-3","shipping"),uid("1-4","shipping")]
    precise=[*FIRST,"--from-id",a["old"],"--and",*SECOND,"--from-id",b["old"]]
    result=ok(TOOL,"edit-members",pkg,base,dest,*REQUEST).decode().strip()
    assert result==revision(dest) and result!=base
    assert ok(TOOL,"edit-members",pkg,base,dest,*precise).decode().strip()==result
    reverse=[*SECOND,"--and",*FIRST]
    assert ok(TOOL,"edit-members",pkg,base,dest,*(normalize("NFD",s) for s in reverse)).decode().strip()==result
    proof=json.loads(ok(TOOL,"verify-members",pkg,base,dest,*precise,"--stats"))
    assert proof==dict(verified=True,count=2,revision=result,baseWordReads=27,candidateWordReads=2,candidateWordReuses=25)
    # Prior program cannot filter copies. Its full list exposes the same
    # occurrence; use the explicit read ordinals to verify the candidate.
    past=work/"prior.ons"
    edits=[*change(a,6),*change(b,0)]
    ok(old,"edit-reads",pkg,base,past,*edits)
    assert past.read_bytes()==dest.read_bytes()
    assert json.loads(ok(old,"verify-reads",pkg,base,dest,*edits))["revision"]==result
    expected=work/"wanted.omni"; control=work/"wanted.ons"
    authored=text.replace("수량:추가수량","수량:6").replace("운송료:배송비","운송료:0")
    expected.write_bytes(pin(authored,"shipping",0,True).encode())
    ok(FRESH,"pack",control,expected)
    assert control.read_bytes()==dest.read_bytes()
    assert find(dest,*QTY,*COPY)["status"]=="not-direct"
    ok(TOOL,"patch",dest,result,later,uid("1-2","shipping"),"value","3",a["old"],"value","7",b["old"],"value","1000")
    data={"queries":queries,"proof":proof,"source":check(work,old,EXAMPLE,[1500,3500,2000,6500])}
    for key,path,want in [("배송표",pkg,[1500,3500,2000,6500]),("무료배송",dest,[1500,5500,2000,5500]),
                          ("기본변경",later,[2500,5500,3000,5500])]:
        row=check(work,old,path,want)
        stats=row["stats"]
        assert [stats[k] for k in ("arityChecks","fillChecks","fillPlans","fillReuses","requiredVisits")]==[5,12,2,1,4]
        row["revision"]=revision(path);data[key]=row
        (OUT/(key+".ons")).write_bytes(path.read_bytes())
    assert digest(pkg)==before
    return data

def refusals(work):
    pkg=work/"shipping.ons";base=revision(pkg)
    dest=work/"must-not-exist.ons";good=work/"free.ons"
    before={p:digest(p) for p in work.glob("*.ons")}
    bad=[("E_MEMBER",FIRST[:-2]),("E_MEMBER",[*FIRST[:-2],"--form","record"]),
         ("E_MEMBER",[*QTY,"기본수량","int","3"]),("E_MEMBER",[*QTY[:-1],"단가","기본수량","int","3",*COPY]),
         ("E_MEMBER",["주함수","field","주문","할인","기본수량","int","2"]),
         ("E_MEMBER",["없는함수",*FIRST[1:]]),("E_MEMBER",[*FIRST,"--owner-module","다른곳"]),
         ("E_ARGUMENT",[*FIRST,"--choice","0"]),("E_ARGUMENT",[*FIRST,"--list"]),
         ("E_ARGUMENT",[*FIRST,"--form","copy"]),("E_ARGUMENT",[*SECOND,*COPY]),
         ("E_ARGUMENT",[*FIRST,"--and"]),("E_ARGUMENT",[*FIRST,"--and","--and",*SECOND]),
         ("E_ARGUMENT",[*FIRST,"--and",*SECOND[:5]]),("E_ARGUMENT",[*QTY,"추가수량","skip","6",*COPY]),
         ("E_PATCH",[*QTY,"기본수량","int","6",*COPY]),("E_PATCH",[*FIRST,"--and",*FIRST]),
         ("E_ID",[*FIRST,"--from-id",uid("1-4","shipping")]),("E_ID",[*FIRST,"--from-id","1-3"]),
         ("E_PATCH",[*FIRST,"--and",*SECOND[:-1],"1.2"]),
         ("E_ID",[*FIRST,"--and",*SECOND[:5],"ref","1-3"]),
         ("E_TYPE",[*FIRST,"--and",*SECOND[:5],"ref",uid("1-5","shipping")]),
         ("E_PATCH",[*FIRST,"--and",*SECOND[:5],"ref",uid("1-4","shipping")]),
         ("E_ID",[*FIRST,"--and",*SECOND[:5],"ref",uid("4-2","shipping")])]
    failures=[]
    for action,dst in (("edit-members",dest),("verify-members",good)):
        for code,args in bad:
            rejected(code,TOOL,action,pkg,base,dst,*args)
            assert not dest.exists()
            failures.append(code)
        rejected("E_REVISION",TOOL,action,pkg,revision(good),dst,*REQUEST)
        failures.append("E_REVISION")
    for dst in (pkg,good,work/"later.ons"):
        forged=[*FIRST,"--and",*SECOND[:-1],"99"]
        rejected("E_EDIT_MISMATCH",TOOL,"verify-members",pkg,base,dst,*forged)
        rejected("E_CONFLICT",TOOL,"edit-members",pkg,base,dst,*forged)
        failures.extend(("E_EDIT_MISMATCH","E_CONFLICT"))
    for args in [[*SHIP,*COPY],[*QTY,"--form","bogus"],[*QTY,*COPY,*COPY]]:
        rejected("E_ARGUMENT",TOOL,"find-reads",pkg,base,*args)
        failures.append("E_ARGUMENT")
    assert before=={p:digest(p) for p in work.glob("*.ons")} and not list(work.glob("*.omnis-*"))
    return failures

def kernel():
    def run(name,*args):
        flat=[v for a in args for v in ("--arg",json.dumps(a))]
        return ok(TOOL,"run",STAGE/"contracts.obc","호출계약::"+name,*flat).decode().strip()
    rows=[]
    for n,m in [(0,0),(1,0),(0,1),(16,16),(16,15),(16,17)]:
        actual=run("입력수일치",n,m)
        assert actual==("참" if n==m else "거짓"),actual
        rows.append(["arity",n,m,actual])
    for func,label,used in product([True,False],repeat=3):
        actual=run("자리검사",func,label,used)
        assert actual.strip('"')==("label" if not func and not label else "duplicate" if used else "allow")
        rows.append(["position",func,label,used,actual])
    for n in range(5):
        for mask in product([False,True],repeat=n):
            for copy in (False,True):
                answer=json.loads(run("필수칸",copy,mask))
                assert answer==([] if copy else [i for i,opt in enumerate(mask,1) if not opt])
                rows.append(["required",copy,mask,answer])
    return rows

def diagnostics(work,old):
    body=EXAMPLE.read_text(encoding="utf8")
    wrong=[
       ("missing-first","E_ARGUMENT","수량:기본수량,단가:1000,할인:있음(500)","할인:있음(500)","단가"),
       ("missing-last","E_ARGUMENT","수량:기본수량,단가:1000","단가:1000","수량"),
       ("position","E_ARGUMENT","수량:추가수량","추가수량","칸마다"),
       ("copy-duplicate","E_ARGUMENT","수량:추가수량","수량:기본수량,수량:추가수량","두 번"),
       ("record-duplicate","E_ARGUMENT","단가:1000,수량:기본수량","수량:1,수량:거짓","두 번"),
       ("arity-first","E_ARGUMENT","운송료:배송비,대상:사본","알수없음:거짓","인자 2개"),
       ("arity-zero","E_ARGUMENT","운송료:배송비,대상:사본","","인자 2개"),
       ("arity-over","E_ARGUMENT","운송료:배송비,대상:사본",",".join(["운송료:1"]*17),"인자 2개"),
       ("call-duplicate","E_ARGUMENT","운송료:배송비,대상:사본","운송료:배송비,운송료:거짓","두 번"),
       ("type-before-duplicate","E_TYPE","운송료:배송비,대상:사본","운송료:거짓,운송료:배송비","정수"),
       ("type-before-missing","E_TYPE","단가:1000,수량:기본수량","단가:거짓","정수"),
       ("type-before-unknown","E_TYPE","단가:1000,수량:기본수량","단가:거짓,없는칸:1","정수"),
       ("type-before-label","E_TYPE","단가:1000,수량:기본수량","단가:거짓,1","정수"),
       ("copy-base","E_TYPE","원본,수량:추가수량","1,수량:추가수량","첫 인자"),
       ("missing-value","E_TYPE","수량:추가수량","수량:거짓","정수")]
    report={}
    for label,code,pre,post,fragment in wrong:
        assert body.count(pre)==1,pre
        src=work/(label+".omni");src.write_bytes(body.replace(pre,post).encode())
        dest=work/"wrong.obc"
        errors=[rejected(code,exe,"build",src,dest) for exe in (EXE,FRESH,old,TOOL)]
        assert len(set(errors))==1 and fragment in errors[0] and not dest.exists(),errors
        report[label]=errors[0].split(src.name)[-1]
    return report

def mutants(work,old):
    folder=work/"checker";folder.mkdir()
    for n in FILES: (folder/n).write_bytes((STAGE/n).read_bytes())
    exe=folder/FILES[0]; contract=folder/"contracts.obc"
    contract.write_bytes((old.parent/"contracts.obc").read_bytes())
    dest=work/"invalid.obc"
    rejected("E_NAME",exe,"build",EXAMPLE,dest)
    legacy=work/"fallback.obc"
    stats=json.loads(ok(TOOL,"build",EXAMPLE,legacy,"--checker",contract,"--stats"))
    assert stats["memberFields"] and not stats["fillChecks"] and digest(legacy)==digest(work/(EXAMPLE.name+".obc"))
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    cases=[
        ("count","618-4 반환 expected=supplied","618-4 반환 거짓",EXAMPLE),
        ("permit-count","618-4 반환 expected=supplied","618-4 반환 참",work/"arity-first.omni"),
        ("silent","619-6-1-1 반환 \"duplicate\"","619-6-1-1 반환 \"allow\"",work/"call-duplicate.omni"),
        ("bad-label","619-5-1-1 반환 \"label\"","619-5-1-1 반환 \"allow\"",work/"position.omni"),
        ("unknown","619-7 반환 \"allow\"","619-7 반환 \"skip\"",EXAMPLE),
        ("zero","목록.추가(required,index)","목록.추가(required,0)",EXAMPLE),
        ("permuted","목록.추가(required,index)","목록.추가(required,4-index)",EXAMPLE),
        ("missing","620-8 반환 required","620-8 반환 []",EXAMPLE),
        ("copy","620-5-1-1 반환 required","620-5-1-1 반환 [1]",EXAMPLE),
        ("partial","620 함수 필수칸","620 함수 옛필수칸",EXAMPLE)]
    report={}
    for tag,a,b,src in cases:
        assert body.count(a)==1,a
        source=work/(tag+"-checker.omni");source.write_bytes(body.replace(a,b).encode())
        image=source.with_suffix(".obc");ok(FRESH,"build",source,image)
        contract.write_bytes(image.read_bytes())
        code="E_NAME" if tag=="partial" else "E_BIND_PROFILE"
        rejected(code,exe,"build",src,dest)
        if tag=="partial": rejected(code,TOOL,"build",EXAMPLE,dest,"--checker",contract)
        assert not dest.exists()
        report[tag]=code
    return report

def contexts(work):
    report={}
    for label,(kind,line,body,fn,want) in {
        "state":("정수","1-6-1",CASES["state"][3].replace("(_ * 원래)","두배(원래)")+"2 함수 두배\n2-1 입력 n 종류:정수\n2-2 출력 정수\n2-3 반환 n*2\n","두배","36"),
        "failure":("결과<정수,정수>","1-4","1-4 반환 실패(두배(원래))\n2 함수 두배\n2-1 입력 n 종류:정수\n2-2 출력 정수\n2-3 반환 n*2\n","두배","실패(12)"),
        "task":(CASES["task"][0],"1-4",CASES["task"][3].replace("_","원래"),"작업자","성공(성공(6))"),
        "nested":("관측<선택<정수>>","1-4","1-4 반환 확인(있음(두배(원래)))\n2 함수 두배\n2-1 입력 n 종류:정수\n2-2 출력 정수\n2-3 반환 n*2\n","두배","확인(있음(12))")}.items():
        src=packed(work,label,HEAD.format(kind)+body)
        row=find(src,"주함수","input",fn,"n")
        assert row["statement"]==uid(line,label)
        dst=work/(label+"-candidate.ons")
        args=[src,revision(src),dst,"주함수","input",fn,"n","원래","ref",uid("1-3",label)]
        ok(TOOL,"edit-members",*args)
        assert json.loads(ok(TOOL,"verify-members",*args))["verified"]
        image=dst.with_suffix(".obc");ok(TOOL,"build",dst,image)
        assert ok(TOOL,"run",image).decode().strip()==ok(EXE,"run",dst).decode().strip()==want
        report[label]={"value":want,"package":digest(dst)}
    pkg=PREVIOUS/"결승점수.ons"
    target=work/"score.ons"
    req=[pkg,revision(pkg),target,*POINTS,"기본","int","90",*FINAL,"--and",*BONUS,"추가","int","7",*FINAL]
    ok(TOOL,"edit-members",*req)
    assert target.read_bytes()==(PREVIOUS/"결승변경.ons").read_bytes()
    report["modules"]=json.loads(ok(TOOL,"verify-members",*req,"--stats"))
    return report

def destinations(work):
    src=work/"shipping.ons"
    qty=find(src,*QTY,"--list")
    assert [m["into"] for m in qty["matches"]]==["원본","사본","일반"]
    for target,line in (("원본","1-5"),("사본","1-6"),("일반","1-7")):
        result=find(src,*QTY,"--into",normalize("NFD",target))
        assert result["status"]=="unique" and result["statement"]==uid(line,"shipping")
    assert find(src,*QTY,"--into","원본",*COPY)["status"]=="missing"
    # The variable receives f(y) both in its declaration and after a set.
    # A nested call is deliberately not attributed to its outer destination.
    code="""1 function main
1-1 output integer
1-2 const x value:3
1-3 const y value:7
1-4 var a type:integer value:f(x)
1-5 set target:a value:f(y)
1-6 var b type:integer value:0
1-7 set target:b value:f(x)
1-8 const c value:f(y)+2
1-9 return a+b+c
2 function f
2-1 input n type:integer
2-2 output integer
2-3 return n
"""
    pkg=packed(work,"binddest",code)
    sel=["main","input","f","n"]
    rows={key:find(pkg,*sel,"--into",key,"--list") for key in ("a","b","c")}
    assert [r["status"] for r in rows.values()]==["ambiguous","unique","missing"]
    assert rows["a"]["count"]==2 and rows["b"]["statement"]==uid("1-7","binddest")
    dest=work/"into.ons"; base=revision(pkg)
    rejected("E_MEMBER",TOOL,"edit-members",pkg,base,dest,*sel,"x","int","6","--into","a")
    rejected("E_ARGUMENT",TOOL,"edit-members",pkg,base,dest,*sel,"x","int","6","--into","a","--into","b")
    assert not dest.exists()
    args=[pkg,base,dest,*sel,"x","int","6","--into","b"]
    ok(TOOL,"edit-members",*args)
    assert json.loads(ok(TOOL,"verify-members",*args))["verified"]
    assert int(ok(EXE,"run",dest))==22 and int(ok(EXE,"run",pkg))==19
    return rows

def writers(work):
    pkg=work/"shipping.ons";rev=revision(pkg)
    snapshots=digest(pkg);outcomes={}
    for label in ("same","different"):
        gate=Barrier(4)
        dst=work/("race-"+label+".ons")
        def commit(value):
            args=[*REQUEST[:-1],value]
            gate.wait(timeout=30)
            return execute(TOOL,"edit-members",pkg,rev,dst,*args)
        values=["0"]*4 if label=="same" else list("1234")
        with ThreadPoolExecutor(4) as pool: answers=list(pool.map(commit,values))
        wins=[i for i,a in enumerate(answers) if a.returncode==0]
        assert len(wins)==(4 if label=="same" else 1)
        for i,reply in enumerate(answers):
            if i in wins: assert reply.stdout.decode().strip()==revision(dst)
            else: assert not reply.stdout and b"E_CONFLICT" in reply.stderr
        proof=json.loads(ok(TOOL,"verify-members",pkg,rev,dst,*REQUEST[:-1],values[wins[0]]))
        assert proof["revision"]==revision(dst) and digest(pkg)==snapshots and not list(work.glob("*.omnis-*"))
        outcomes[label]={"accepted":len(wins),"rejected":4-len(wins),"proof":proof}
    return outcomes

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder);old=previous(work)
        report={"toolSha256":{n:digest(STAGE/n) for n in FILES},"prior":digest(PRIOR),"fresh":digest(FRESH),"seed":digest(EXE)}
        for key,fn,args in [("demo",demo,(work,old)),("diagnostics",diagnostics,(work,old)),("contracts",kernel,()),
                            ("mutants",mutants,(work,old)),("refusals",refusals,(work,)),("contexts",contexts,(work,)),
                            ("destinations",destinations,(work,)),("writers",writers,(work,))]:
            report[key]=fn(*args)
            print("PASS",key,len(report[key]),flush=True)
        (OUT/"fills.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
