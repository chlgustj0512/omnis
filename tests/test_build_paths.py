"""Control-flow contracts, diagnostic order and writes to the same destination."""
import json
from itertools import product
from pathlib import Path
import tempfile
from zipfile import ZipFile
from test_build_fills import (OUT as PAST, ROOT, STAGE, FILES, TOOL, EXE, ok, rejected, digest, uid,
                              packed, pin, revision, find, change)
OUT=ROOT/"output/build-paths-0.23"
FRESH=ROOT/"build/omnis-paths-seed.exe"
PRIOR=PAST/"OMNIS_주문복사와필수입력_Windows-x64.zip"
EXAMPLE=ROOT/"tests/게임체력.omni"
QUERY=("한판","input","설정","수치")
DEST=("--into","체력")
POSITIONS=("2-7","2-9-1-1","2-9-2-1","2-11-1")
NAMES=("출발값","피격값","통과값","회복값")
START=[[100,40,80,80],[100,60,80,80]]

def previous(work):
    stage=work/"prior";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for n in FILES: (stage/n).write_bytes(z.read(n))
    return stage/FILES[0]

def ident(path,tag="health"):
    return uid(path,tag)

def edit(position,value,tag="health",pin_site=True):
    args=[*QUERY,NAMES[position],"int",str(value),*DEST,"--write","set" if position else "init"]
    if pin_site: args.extend(["--site-id",ident(POSITIONS[position],tag)])
    return args

def compile_case(work,src,old,want):
    obc=work/(src.name+".obc")
    info=json.loads(ok(TOOL,"build",src,obc,"--stats"))
    total=sum(info[k] for k in ("pathStatements","pathConditions","pathLoops"))
    assert info["pathCalls"]+info["pathReuses"]==total and info["pathCalls"]>0
    ok(TOOL,"check",obc)
    if want is not None:
        assert json.loads(ok(TOOL,"run",obc))==want
        assert json.loads(ok(EXE,"run",src))==want
    for label,exe in (("seed",EXE),("fresh",FRESH),("prior",old)):
        out=work/(src.name+"."+label+".obc")
        ok(exe,"build",src,out)
        assert obc.read_bytes()==out.read_bytes()
    return dict(sha256=digest(src),image=digest(obc),value=want,stats=info)

def demo(work,old):
    text=EXAMPLE.read_text(encoding="utf8")
    src=packed(work,"health",text)
    before=digest(src);base=revision(src)
    views={k:find(src,*QUERY,*DEST,*flags,"--writes") for k,flags in
           (("all",()),("start",("--write","init")),("later",("--write","set")))}
    assert [x["count"] for x in views.values()]==[4,1,3]
    old_menu=json.loads(ok(old,"find-reads",src,base,*QUERY,*DEST,"--list"))
    assert old_menu==find(src,*QUERY,*DEST,"--list")
    for i,row in enumerate(views["all"]["matches"]):
        expected={**old_menu["matches"][i],"write":"set" if i else "init",
                  "statement":ident(POSITIONS[i]),"inLoop":i==3}
        assert row==expected and row["from"]==NAMES[i]
        slot=find(src,*QUERY,*DEST,"--site-id",row["statement"])
        assert slot["status"]=="unique" and slot["statement"]==row["statement"]
    assert views["later"]["matches"][0]["choice"]==0
    report={"revision":base,"queries":views,"source":compile_case(work,EXAMPLE,old,START)}
    hit=work/"hit.ons";both=work/"both.ons";rest=work/"rest.ons"
    for name,target,choices,want in [
            ("피격조정",hit,[(1,25)],[[100,25,80,80],[100,60,80,80]]),
            ("출발과피격",both,[(0,120),(1,25)],[[120,25,80,80],[120,60,80,80]]),
            ("회복조정",rest,[(3,90)],[[100,40,90,90],[100,60,90,90]])]:
        request=[];legacy=[];reference=text
        for i,new in choices:
            if request: request.append("--and")
            request.extend(edit(i,new,pin_site=bool(i)))
            q=json.loads(ok(old,"find-reads",src,base,*QUERY,*DEST,"--choice",str(i)))
            assert q["statement"]==ident(POSITIONS[i])
            legacy.extend([q["statement"],str(q["index"]),q["old"],"int",str(new)])
            reference=reference.replace("설정("+NAMES[i]+")",f"설정({new})")
        args=[src,base,target,*request]
        stamp=ok(TOOL,"edit-members",*args).decode().strip()
        proof=json.loads(ok(TOOL,"verify-members",*args,"--stats"))
        assert proof["revision"]==stamp==revision(target) and proof["verified"] and proof["count"]==len(choices)
        assert proof["candidateWordReads"]==len(choices)
        replay=work/(name+"-prior.ons")
        ok(old,"edit-reads",src,base,replay,*legacy)
        fixed=work/(name+".omni")
        fixed.write_bytes(pin(reference,"health",0,True).encode())
        manual=work/(name+"-manual.ons")
        ok(FRESH,"pack",manual,fixed)
        assert target.read_bytes()==manual.read_bytes()==replay.read_bytes()
        assert json.loads(ok(old,"verify-reads",src,base,target,*legacy))["verified"]
        report[name]={**compile_case(work,target,old,want),"proof":proof,"request":request}
        (OUT/(name+".ons")).write_bytes(target.read_bytes())
    assert before==digest(src)
    report["게임체력"]=compile_case(work,src,old,START)
    (OUT/"게임체력.ons").write_bytes(src.read_bytes())
    return report

def refusals(work):
    src=work/"health.ons";base=revision(src);good=work/"hit.ons";dest=work/"none.ons"
    before=digest(src),digest(good)
    wrong_tag=ident("2-9-1-1","another")
    unbound=[*QUERY,"피격값","int","25"]
    hit=edit(1,25)
    failures=[]
    invalid=[("E_MEMBER",edit(1,25,pin_site=False)),("E_MEMBER",[*unbound,*DEST]),
             ("E_ARGUMENT",[*unbound,"--write","set"]),("E_ARGUMENT",[*unbound,"--site-id",hit[-1]]),
             ("E_ARGUMENT",[*unbound,*DEST,"--write","second"]),("E_ARGUMENT",[*hit,"--write","set"]),
             ("E_ARGUMENT",[*hit,"--site-id",hit[-1]]),("E_ARGUMENT",[*hit,"--writes"]),
             ("E_ARGUMENT",[*hit,"--choice","0"]),("E_ID",[*hit[:-1],"2-9-1-1"]),
             ("E_ID",[*hit[:-1],wrong_tag]),("E_MEMBER",[*hit[:-1],ident("2-7")]),
             ("E_MEMBER",[*hit[:-1],ident("2-9")]),("E_MEMBER",[*hit[:-1],ident("3-3")]),
             ("E_PATCH",[*hit[:-1],ident("2-9-2-1")]),("E_PATCH",[*hit,"--and",*hit]),
             ("E_MEMBER",[*edit(0,115),"--and",*edit(1,25,pin_site=False)])]
    for cmd,path in (("edit-members",dest),("verify-members",good)):
        for code,args in invalid:
            rejected(code,TOOL,cmd,src,base,path,*args)
            assert not dest.exists()
            failures.append(code)
        rejected("E_REVISION",TOOL,cmd,src,revision(good),path,*hit)
        failures.append("E_REVISION")
    for suffix in (["--writes"],[*DEST,"--list","--writes"],[*DEST,"--writes","--writes"],
                   [*DEST,"--write","1"],[*DEST,"--writes","--and",*QUERY,"--write","init"]):
        rejected("E_ARGUMENT",TOOL,"find-reads",src,base,*QUERY,*suffix)
        failures.append("E_ARGUMENT")
    rejected("E_EDIT_MISMATCH",TOOL,"verify-members",src,base,good,*edit(3,25))
    rejected("E_CONFLICT",TOOL,"edit-members",src,base,good,*edit(3,25))
    assert before==(digest(src),digest(good)) and not dest.exists()
    return failures+["E_EDIT_MISMATCH","E_CONFLICT"]

def kernels(work):
    # Call the actual source in batches, including all ordered 0..4-arm
    # tables and all combinations of non-local control flags and evidence.
    seq=[]
    for three in (False,True):
        allowed={"then","else"}|({"unknown"} if three else set())
        for n in range(5):
            for arms in product(("then","else","unknown","invalid"),repeat=n):
                bad=next((i+1 for i,x in enumerate(arms) if x not in allowed or x in arms[:i]),0)
                expected=bad or (5 if not {"then","else"}.issubset(arms) else 6 if three and "unknown" not in arms else 0)
                seq.append(("조건갈래",[three,arms],expected))
    for mode in ("each","times","while","forever"):
        for evidence in ("none","positive","nonempty","true"):
            for closed,leave,skip in product((False,True),repeat=3):
                entered=mode=="forever" or evidence==dict(each="nonempty",times="positive",**{"while":"true"}).get(mode)
                closed_here=not leave and (mode in ("while","forever") or (closed and not skip))
                seq.append(("반복흐름",[mode,evidence,closed,leave,skip],0 if not entered else 2 if closed_here else 1))
    actions=[]
    for act in ("const","var","set","call","return","break","continue","if","loop","match","case","invalid"):
        for prior,count in product((False,True),(0,1,3)):
            reply=("unreachable" if prior else "invalid" if act in ("case","invalid") else
                   "stop" if act in ("return","break","continue") or (not count and act in ("if","loop","match")) else "next")
            actions.append(("문장흐름",[prior,act,count],reply))
    body=(ROOT/"src/bootstrap/bind/흐름검사.omni").read_text(encoding="utf8")
    params={"조건갈래":["three","arms"],"반복흐름":["modeName","evidence","bodyEnds","leaves","skips"],
            "문장흐름":["ended","actionName","openPaths"]}
    results={}
    for i,(rows,kind) in enumerate(((seq,"정수"),(actions,"글자")),24):
        fn=f"시험{i}"
        body+=f"\n{i} 함수 {fn} 모듈:흐름검사 범위:공개\n{i}-1 출력 목록<{kind}>\n{i}-2 변수 replies 종류:목록<{kind}> 값:[]\n"
        for j,(name,args,v) in enumerate(rows,3):
            expr=",".join(k+":"+json.dumps(a) for k,a in zip(params[name],args,strict=True))
            body+=f"{i}-{j} 바꾸기 대상:replies 값:목록.추가(replies,{name}({expr}))\n"
        body+=f"{i}-{len(rows)+3} 반환 replies\n"
        results[fn]=[r[-1] for r in rows]
    src=work/"matrix.omni";src.write_bytes(body.encode())
    img=work/"matrix.obc";ref=work/"control.obc"
    ok(EXE,"build",src,ref)
    stats=json.loads(ok(TOOL,"build",src,img,"--stats"))
    assert img.read_bytes()==ref.read_bytes()
    for fn,want in results.items():
        assert json.loads(ok(TOOL,"run",img,"흐름검사::"+fn))==want
    return {"matrices":[len(seq)-128,128,len(actions)],"image":digest(img),"source":digest(src),"stats":stats}


def examples():
    yes="1-2 if value:true\n1-2-1 then\n1-2-1-1 return 1\n1-2-2 else\n"
    logic="1-2 조건 값:논리.모름\n1-2-1 참일때\n1-2-1-1 반환 1\n1-2-2 거짓일때\n1-2-2-1 반환 2\n"
    match="1-2 대조 값:선택<정수>.없음()\n1-2-1 경우 패턴:있음(x)\n1-2-1-1 반환 x\n"
    each='1-2 상수 이름:결과들 종류:목록<결과<정수,글자>> 값:[성공(1),실패("x")]\n1-3 반복 방식:각각 이름:r 모음:결과들\n'
    consume="1-3-1 대조 값:r\n1-3-1-1 경우 패턴:성공(a)\n1-3-1-2 경우 패턴:실패(e)\n"
    jump='1-2 loop mode:times count:2\n1-2-1 loop mode:forever\n1-2-1-1 '
    cases=[
        ("fallthrough","", "E_RETURN"),
        ("after-return","1-2 return 1\n1-3 return bad","E_UNREACHABLE"),
        ("half",yes,"E_RETURN"),
        ("partial-next",yes+"1-3 return 2",1),
        ("both",yes+"1-2-2-1 return 2",1),
        ("dead",yes+"1-2-2-1 return 2\n1-3 return 3","E_UNREACHABLE"),
        ("duplicate-before-type",yes.replace("return 1","return bad")+"1-2-3 then","E_STRUCTURE"),
        ("unknown-not-needed",yes+"1-2-3 모름일때","E_STRUCTURE"),
        ("unknown-needed",logic,"E_STRUCTURE"),
        ("unknown-open",logic+"1-2-3 모름일때","E_RETURN"),
        ("three",logic+"1-2-3 모름일때\n1-2-3-1 반환 3",3),
        ("late-duplicate",logic+"1-2-3 모름일때\n1-2-4 참일때\n1-2-5 거짓일때","E_STRUCTURE"),
        ("bad-arm","1-2 조건 값:참\n1-2-1 반환 2","E_STRUCTURE"),
        ("missing-arm","1-2 조건 값:논리.모름\n1-2-1 거짓일때","E_STRUCTURE"),
        ("bad-condition","1-2 조건 값:2\n1-2-1 거짓일때","E_TYPE"),
        ("match-missing",match,"E_PATTERN"),
        ("match-open",match+"1-2-2 경우 패턴:없음","E_RETURN"),
        ("match-fallback",match+"1-2-2 경우 패턴:없음\n1-3 반환 4",4),
        ("match-full",match+"1-2-2 경우 패턴:없음\n1-2-2-1 반환 5",5),
        ("match-after",match+"1-2-2 경우 패턴:없음\n1-2-2-1 반환 5\n1-3 반환 4","E_UNREACHABLE"),
        ("jump-outside","1-2 break","E_LOOP"),
        ("bad-jump",jump+'break target:"1-3"\n1-3 return 9',"E_LOOP"),
        ("outer-break",jump+'break target:"1-2"\n1-3 return 9',9),
        ("outer-skip",jump+'continue target:"1-2"\n1-3 return 10',10),
        ("inner-break",jump+"break\n1-2-2 return 11",11),
        ("after-jump",jump+"break\n1-2-1-2 return 7\n1-3 return 8","E_UNREACHABLE"),
        ("pending",each+"1-3-1 건너뜀\n1-4 반환 7","E_UNHANDLED"),
        ("pending-tail",each+consume+"1-3-2 중단\n1-4 반환 7","E_UNHANDLED"),
        ("consumed",each+consume+"1-3-2 건너뜀\n1-4 반환 7",7),
        ("returned-results","1-2 대조 값:결과<정수,글자>.성공(7)\n1-2-1 경우 패턴:성공(x)\n1-2-1-1 반환 x\n1-2-2 경우 패턴:실패(e)\n1-2-2-1 반환 0",7),
        ("variable-count","1-2 const n value:1\n1-3 loop mode:times count:n\n1-3-1 return 4","E_RETURN"),
        ("variable-test","1-2 var flag type:boolean value:true\n1-3 loop mode:while test:flag\n1-3-1 set target:flag value:false\n1-4 return 7",7),
        ("conditional-exit","1-2 loop mode:forever\n1-2-1 if value:true\n1-2-1-1 then\n1-2-1-1-1 break\n1-2-1-2 else\n1-2-1-2-1 return 9\n1-3 return 8",8)]
    for tag,header,enters,continuous in (
        ("one","times count:1",True,False),("zero","times count:0",False,False),
        ("each","each name:i items:[3,4]",True,False),("empty","each name:i items:list<integer>.of()",False,False),
        ("true","while test:true",True,True),("false","while test:false",False,False),
        ("always","forever",True,True)):
        lead="1-2 loop mode:"+header+"\n1-2-1 "
        cases.extend([(tag+"-return",lead+"return 6",6 if enters else "E_RETURN"),
                      (tag+"-next",lead+"return 6\n1-3 return 8","E_UNREACHABLE" if enters else 8),
                      (tag+"-leave",lead+"break\n1-3 return 8",8),
                      (tag+"-no-next",lead+"break","E_RETURN"),
                      (tag+"-skip",lead+"continue\n1-3 return 8","E_UNREACHABLE" if continuous else 8),
                      (tag+"-skip-only",lead+"continue",None if continuous else "E_RETURN")])
    return {k:("1 function main\n1-1 output integer\n"+s+"\n",want) for k,s,want in cases}

def diagnostics(work,old):
    report={}
    for key,(text,want) in examples().items():
        src=work/(key+".omni");src.write_bytes(text.encode())
        if isinstance(want,str):
            dest=work/"never.obc"
            errors=[rejected(want,exe,"build",src,dest) for exe in (EXE,FRESH,old,TOOL)]
            assert len(set(errors))==1 and not dest.exists(),(key,errors)
            report[key]={"code":want,"error":errors[0].split(src.name)[-1],"sha256":digest(src)}
        else:
            report[key]=compile_case(work,src,old,want)
    return report

def mutants(work,old):
    d=work/"fault";d.mkdir()
    for name in FILES: (d/name).write_bytes((STAGE/name).read_bytes())
    tool=d/FILES[0]; bad=d/"contracts.obc"; dest=work/"refused.obc"
    bad.write_bytes((old.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",tool,"build",EXAMPLE,dest)
    legacy=work/"override.obc"
    stats=json.loads(ok(TOOL,"build",EXAMPLE,legacy,"--stats","--checker",bad))
    assert stats["fillChecks"] and not stats["pathCalls"] and digest(legacy)==digest(work/(EXAMPLE.name+".obc"))
    text=(STAGE/"contracts.omni").read_text(encoding="utf8")
    tests=[
       ("valid-arms","621-11 반환 0","621-11 반환 4",EXAMPLE),
       ("ignored-error","621-8-2-2-1-2-1-2-1 반환 index","621-8-2-2-1-2-1-2-1 반환 0",work/"late-duplicate.omni"),
       ("bad-index","621-9-1-1 반환 5","621-9-1-1 반환 7",work/"missing-arm.omni"),
       ("missing-unknown","621-10-1-1 반환 6","621-10-1-1 반환 0",work/"unknown-needed.omni"),
       ("skipped","622-9-1-1 반환 0","622-9-1-1 반환 2",work/"zero-return.omni"),
       ("ignored-break","622-10-1-1 반환 1","622-10-1-1 반환 2",work/"outer-break.omni"),
       ("stop","622-11-1-1 반환 2","622-11-1-1 반환 1",work/"one-return.omni"),
       ("too-big","622-12 반환 1","622-12 반환 3",EXAMPLE),
       ("ignores-return",'623-6-1-1 반환 "stop"','623-6-1-1 반환 "next"',EXAMPLE),
       ("unreachable",'623-5-1-1 반환 "unreachable"','623-5-1-1 반환 "next"',work/"after-return.omni"),
       ("unknown-answer",'623-8 반환 "next"','623-8 반환 "maybe"',EXAMPLE),
       ("partial","623 함수 문장흐름","623 함수 문장누락",EXAMPLE),
       ("signature","623-1 입력 ended 종류:판정","623-1 입력 ended 종류:논리",EXAMPLE)]
    errors={}
    for name,before,after,src in tests:
        assert text.count(before)==1
        code="E_NAME" if name=="partial" else "E_BIND_PROFILE"
        mod=text.replace(before,after)
        if name=="signature":
            mod=mod.replace("623-5 조건 값:ended","623-5 조건 값:거짓")
        file=work/(name+"-fault.omni"); file.write_bytes(mod.encode())
        image=file.with_suffix(".obc")
        ok(FRESH,"build",file,image)
        bad.write_bytes(image.read_bytes())
        rejected(code,tool,"build",src,dest)
        rejected(code,TOOL,"build",src,dest,"--checker",bad)
        assert not dest.exists()
        errors[name]=code
    return {"legacyOverride":stats,"faults":errors}

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w)
        report={"toolSha256":{n:digest(STAGE/n) for n in FILES},"fresh":digest(FRESH),"seed":digest(EXE),"prior":digest(PRIOR)}
        for key,fn,args in [("demo",demo,(w,old)),("refusals",refusals,(w,)),("kernels",kernels,(w,)),
                            ("programs",diagnostics,(w,old)),("mutants",mutants,(w,old))]:
            report[key]=fn(*args)
            print("PASS",key,len(report[key]),flush=True)
        (OUT/"paths.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
