"""Check cross-module selection and revision-bound multi-read transactions."""
import json
from pathlib import Path
import random
import tempfile
import unicodedata
from zipfile import ZipFile
from test_build_names import (ROOT,STAGE,FILES,EXE,TOOL,ok,execute,rejected,digest,packed,pin,fixed_id,
                              revision,OUT as PREVIOUS)

OUT=ROOT/"output/build-space-0.23"
FRESH=ROOT/"build/omnis-space-seed.exe"
PRIOR=PREVIOUS/"OMNIS_세조명과이름연결_Windows-x64.zip"
EXAMPLE=ROOT/"tests/세경기.omni"
FIRST=ROOT/"build/space-first"
def key(p,case="matches"): return fixed_id(case+"/0/"+p)
def request(case="matches",short=True):
    site,old,new=[key(p,case) for p in ("1-4","1-2","1-3")]
    return [site,"0",old,"int","70","=" if short else site,"1","=" if short else old,"ref",new]
def previous(folder):
    old=folder/"previous"; old.mkdir()
    with ZipFile(PRIOR) as z:
        for name in FILES: (old/name).write_bytes(z.read(name))
    return old/FILES[0]
def check_build(work,old,source,wanted):
    image=work/(source.name+".obc")
    info=json.loads(ok(TOOL,"build",source,image,"--stats"))
    ok(TOOL,"check",image)
    actual=json.loads(ok(TOOL,"run",image))
    assert actual==wanted,(source,actual,wanted)
    for i,exe in enumerate((old,EXE,FRESH)):
        copy=work/(source.name+str(i)+".obc")
        ok(exe,"build",source,copy)
        assert copy.read_bytes()==image.read_bytes()
    return {"value":actual,"sha256":digest(source),"obc":digest(image),"stats":info}

def demo(work,old):
    text=EXAMPLE.read_text(encoding="utf8")
    original=packed(work,"matches",text)
    data={"source":check_build(work,old,EXAMPLE,[100,100,105])}
    base=revision(original); snapshot=original.read_bytes()
    target=work/"연습변경.ons"
    changed=request()
    args=[original,base,target,*changed]
    new=ok(TOOL,"edit-reads",*args).decode().strip()
    assert revision(target)==new and new!=base
    expected=request(short=False)
    assert ok(TOOL,"edit-reads",original,base,target,*expected[5:],*expected[:5]).decode().strip()==new
    proof=json.loads(ok(TOOL,"verify-reads",*args,"--stats"))
    assert proof=={"verified":True,"count":2,"baseWordReads":17,"candidateWordReads":1,
                   "candidateWordReuses":16,"revision":new}
    data["proof"]=proof
    source=work/"reference.omni"
    t=text.replace("점수:기본","점수:70",1).replace("점수:기본","점수:연습점수",1)
    source.write_bytes(pin(t,"matches",0,True).encode())
    control=work/"control.ons"
    ok(FRESH,"pack",control,source)
    assert control.read_bytes()==target.read_bytes()
    # On the legacy tool change the higher ordinal first to avoid renumbering.
    middle=work/"first.ons"
    r=ok(old,"replace-ref",original,base,middle,expected[5],expected[6],expected[7],expected[9]).decode().strip()
    result=work/"sequential.ons"
    ok(old,"replace-read-int",middle,r,result,expected[0],expected[1],expected[2],expected[4])
    assert target.read_bytes()==result.read_bytes()
    newer=work/"연습조정.ons"
    ok(TOOL,"patch",target,new,newer,key("1-3"),"value","50")
    for file,name,answer in ((original,"세경기",[100,100,105]),(target,"연습변경",[70,70,105]),(newer,"연습조정",[70,50,105])):
        row=check_build(work,old,file,answer)
        row["revision"]=revision(file)
        assert row["stats"]["rootPins"]==8
        data[name]=row
        (OUT/(name+".ons")).write_bytes(file.read_bytes())
    assert snapshot==original.read_bytes()
    assert [s["target"]["id"] for s in json.loads(ok(TOOL,"read-refs",target,key("1-4")))["reads"]]==[key("1-3"),key("1-2")]
    return data

def failures(work):
    original=work/"matches.ons"; target=work/"연습변경.ons"; later=work/"연습조정.ons"
    base=revision(original)
    req=request()
    def change(i,v):
        a=req.copy();a[i]=v
        return a
    # A valid first change must never publish on failure of a later change.
    broken=[("E_ARGUMENT",req[:-1]),("E_ARGUMENT",change(0,"=")),("E_ARGUMENT",change(2,"=")),
            ("E_ARGUMENT",change(8,"skip")),("E_PATCH",change(6,"00")),("E_PATCH",change(6,"-1")),
            ("E_PATCH",change(6,"3")),("E_PATCH",change(7,key("1-3"))),("E_PATCH",change(9,key("1-2"))),
            ("E_ID",change(5,"1-4")),("E_ID",change(9,"=")),("E_ID",change(9,key("none"))),
            ("E_TYPE",change(9,key("3-1"))),("E_PATCH",change(4,"7.0"))]
    dst=work/"never.ons"
    before={f:digest(f) for f in work.glob("*.ons")}
    errors=[]
    for cmd,out in (("edit-reads",dst),("verify-reads",target)):
        for code,args in broken:
            rejected(code,TOOL,cmd,original,base,out,*args)
            assert not dst.exists()
            errors.append(code)
        rejected("E_REVISION",TOOL,cmd,original,revision(target),out,*req)
        errors.append("E_REVISION")
    for alt in (later,original,work/"first.ons"):
        rejected("E_EDIT_MISMATCH",TOOL,"verify-reads",original,base,alt,*req)
        errors.append("E_EDIT_MISMATCH")
    rejected("E_EDIT_MISMATCH",TOOL,"verify-reads",original,base,target,*change(4,"71"))
    errors.append("E_EDIT_MISMATCH")
    for conflict in (original,later):
        rejected("E_CONFLICT",TOOL,"edit-reads",original,base,conflict,*req)
        errors.append("E_CONFLICT")
    assert before=={f:digest(f) for f in work.glob("*.ons")}
    assert not list(work.glob("*.omnis-*"))
    return errors

def transaction_cases(work,old):
    generator=random.Random(350)
    outcomes=[]
    for trial in range(10):
        size=(3,4,7,9,12,16,24,32,48,64)[trial]
        tag="splice"+str(size)
        def source(a,b):
            return ("1 function main\n1-1 output list<integer>\n1-2 const x value:4\n1-3 const y value:8\n"
                    +"1-4 const t value:"+a+"\n1-5 return ["+",".join(b)+",t]\n")
        original=packed(work,tag,source("x",["x"]*size))
        stmt,other,x,y=[key(p,tag) for p in ("1-5","1-4","1-2","1-3")]
        groups=[[other,"0",x,"ref",y]]
        values=["x"]*size
        answers=[4]*size
        for i in generator.sample(range(size),size//2+1):
            if generator.randrange(2):
                mode,val="ref",y
                values[i],answers[i]="y",8
            else:
                n=generator.choice([-43,0,10**55+5,-10**45-1,7])
                mode,val="int",str(n)
                values[i],answers[i]=val,n
            groups.append([stmt,str(i),x,mode,val])
        generator.shuffle(groups)
        args=[p for g in groups for p in g]
        out=work/(tag+"-out.ons")
        rev=revision(original)
        ok(TOOL,"edit-reads",original,rev,out,*args)
        proof=json.loads(ok(TOOL,"verify-reads",original,rev,out,*(p for g in reversed(groups) for p in g),"--stats"))
        assert proof["revision"]==revision(out) and proof["count"]==len(groups)
        assert (proof["candidateWordReads"],proof["candidateWordReuses"])==(2,4)
        expected=work/(tag+"-authored.omni")
        expected.write_bytes(pin(source("y",values),tag,0,True).encode())
        control=expected.with_suffix(".ons")
        ok(FRESH,"pack",control,expected)
        assert control.read_bytes()==out.read_bytes()
        outcomes.append({"changes":len(groups),"proof":proof,**check_build(work,old,out,answers+[8])})
    return outcomes

def collision(text):
    h=2166136261
    for b in text: h=((h^b)*16777619)&0xffffffff
    return h%4096
def pair(prefix):
    seen={}
    for i in range(4097):
        name=prefix+str(i)
        k=collision(b"f\0"+name.encode())
        if k in seen: return seen[k],name
        seen[k]=name
def spaces(work,old):
    a,b=pair("Scope")
    base=EXAMPLE.read_text(encoding="utf8")
    qualified=pin(base,"matches",0,True)
    incorrect=qualified.replace("연습::계산(",f'옛이름@"{key("3")}"(').replace("본편::계산(",f'계산@"{key("5")}"(')
    incorrect=incorrect.replace("연습::기록(",f'이전기록@"{key("2")}"(').replace("본편::기록(",f'기록@"{key("4")}"(')
    collision_case=(f"1 function f module:{a} visibility:public\n1-1 output integer\n1-2 return 11\n"
                    f"2 function f module:{b} visibility:public\n2-1 output integer\n2-2 return 22\n"
                    f"3 function main\n3-1 output list<integer>\n3-2 return [{b}::f(),{a}::f()]\n")
    cases={"collision":(collision_case,[22,11]),"spelling":(incorrect,[100,100,105]),
           "nfd":(unicodedata.normalize("NFD",base),[100,100,105]),
           "builtin":("1 function ok\n1-1 output integer\n1-2 return 31\n2 function main\n2-1 output integer\n2-2 return ok()\n",31)}
    valid={}
    for label,(text,want) in cases.items():
        p=work/(label+".omni"); p.write_bytes(text.encode())
        valid[label]=check_build(work,old,p,want)
    assert valid["collision"]["stats"]["rootOverlaps"]>=2
    errors={}
    for label,code,body in [
        ("private","E_VISIBILITY",base.replace("3 함수 계산 모듈:연습 범위:공개","3 함수 계산 모듈:연습")),
        ("privateRecord","E_VISIBILITY",base.replace("2 묶음 기록 모듈:연습 범위:공개","2 묶음 기록 모듈:연습")),
        ("privatePin","E_VISIBILITY",incorrect.replace("3 함수 계산 모듈:연습 범위:공개","3 함수 계산 모듈:연습")),
        ("nominal","E_TYPE",base.replace("연습::기록(","본편::기록(",1)),
        ("wrongModule","E_NAME",base.replace("본편::계산(","없음모듈::계산(")),
        ("missingId","E_ID",incorrect.replace('계산@"'+key("5")+'"','계산@"'+key("9")+'"')),
        ("duplicate","E_NAME",base.replace("5 함수 계산 모듈:본편","5 함수 계산 모듈:연습")),
        ("duplicateRecord","E_NAME",base.replace("4 묶음 기록 모듈:본편","4 묶음 기록 모듈:연습")),
        ("kindConflict","E_NAME",base.replace("3 함수 계산 모듈:연습","3 함수 기록 모듈:연습"))]:
        p=work/(label+".omni"); p.write_bytes(body.encode())
        dest=work/"wrong.obc"
        answers=[rejected(code,bin,"build",p,dest) for bin in (EXE,old,TOOL,FRESH)]
        assert len(set(answers))==1 and not dest.exists(),answers
        errors[label]=code
    return {"valid":valid,"errors":errors,"hashCollision":[a,b]}

def kernel():
    # Access permission is checked separately after identity selection.
    choices=[("f","a",1,"M","A"),("f","b",2,"M","B"),("f","c",0,"M",""),("g","d",0,"M","")]
    data="["+",".join(f'호출계약::공간선언(word:"{word}",identity:"{uid}",unit:{unit},moduleName:"{mod}",aliasName:"{alias}")'
                      for word,uid,unit,mod,alias in choices)+"]"
    results=[]
    for word,uid,unit,scope,own,answer in [
        ("f","",0,"M",0,3),("f","",0,"A",0,1),("f","",0,"B",0,2),("f","",1,"M",0,1),
        ("f","",2,"M",0,2),("f","",2,"A",0,None),("f","",0,"A",1,None),("f","",0,"M",1,3),
        ("g","",0,"M",0,4),("none","",0,"M",0,None),("stale","b",0,"A",0,2),("f","none",0,"A",0,None)]:
        query=f'호출계약::공간질문(word:"{word}",identity:"{uid}",unit:{unit},scope:"{scope}",localOnly:'+("참" if own else "거짓")+")"
        result=ok(TOOL,"run",STAGE/"contracts.obc","호출계약::공간선택","--arg",query,"--arg",data).decode().strip()
        assert result==("없음" if not answer else f"있음({answer})"),(query,result)
        results.append([query,result])
    return results

def mutants(work,old):
    stage=work/"checker";stage.mkdir()
    for f in FILES: (stage/f).write_bytes((STAGE/f).read_bytes())
    exe=stage/FILES[0]
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    draft=work/"checker.omni"; image=stage/"contracts.obc"
    bad=work/"should-not-exist.obc"
    image.write_bytes((old.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",exe,"build",EXAMPLE,bad)
    assert not bad.exists()
    info=json.loads(ok(TOOL,"build",EXAMPLE,work/"previous-checker.obc","--checker",image,"--stats"))
    assert not info["rootFunctions"] and info["nameReads"]>0
    cases={}
    for label,before,after,src in [
        ("index","616-6-4-1-1 반환 있음(index)","616-6-4-1-1 반환 있음(0)",EXAMPLE),
        ("missing","616-6-4-1-1 반환 있음(index)","616-6-4-1-1 반환 없음",EXAMPLE),
        ("wrong-scope","616-6-4-1-1 반환 있음(index)","616-6-4-1-1 반환 있음(1)",work/"collision.omni"),
        ("signature","614-5 칸 localOnly 종류:판정","614-5 칸 onlyHere 종류:판정",EXAMPLE),
        ("permit",'105-8-2-1-1-1 반환 "module"','105-8-2-1-1-1 반환 "allowed"',work/"privatePin.omni")]:
        assert body.count(before)==1,before
        code=body.replace(before,after)
        if label=="signature": code=code.replace("query.localOnly","query.onlyHere")
        draft.write_bytes(code.encode())
        binary=work/(label+"-checker.obc")
        ok(FRESH,"build",draft,binary)
        image.write_bytes(binary.read_bytes())
        rejected("E_BIND_PROFILE",exe,"build",src,bad)
        assert not bad.exists()
        cases[label]="E_BIND_PROFILE"
    return cases
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d); old=previous(work)
        report={"toolSha256":{n:digest(STAGE/n) for n in FILES},"prior":digest(PRIOR),"seed":digest(EXE),"fresh":digest(FRESH)}
        report["demo"]=demo(work,old)
        report["rejected"]=failures(work)
        print("PASS demo and",len(report["rejected"]),"invalid transactions",flush=True)
        report["spaces"]=spaces(work,old)
        report["kernel"]=kernel()
        report["mutants"]=mutants(work,old)
        print("PASS scopes, aliases, private pins, hash collisions, mutants",flush=True)
        report["transactions"]=transaction_cases(work,old)
        print("PASS",sum(t["changes"] for t in report["transactions"]),"changes across ten packages")
        (OUT/"space.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
