"""Prove identity, member lookup and revision-scoped argument discovery together."""
import json
from pathlib import Path
import tempfile
from unicodedata import normalize
from zipfile import ZipFile
from test_build_space import (OUT as PREVIOUS,ROOT,STAGE,FILES,TOOL,EXE,ok,execute,rejected,
                              packed,revision,pin,fixed_id,digest,collision)
from test_read_contracts import CASES, HEAD

OUT=ROOT/"output/build-members-0.23"
PRIOR=PREVIOUS/"OMNIS_세경기와동시수정_Windows-x64.zip"
FRESH=ROOT/"build/omnis-members-seed.exe"
EXAMPLE=ROOT/"tests/결승점수.omni"
POINTS=("주함수","field","기록","점수")
BONUS=("주함수","input","집계","가산")
FINAL=("--owner-module","결승")
def uid(p,tag="final"): return fixed_id(f"{tag}/0/{p}")
def previous(root):
    stage=root/"prior"; stage.mkdir()
    with ZipFile(PRIOR) as z:
        for name in FILES: (stage/name).write_bytes(z.read(name))
    return stage/FILES[0]
def find(pkg,*args):
    row=json.loads(ok(TOOL,"find-reads",pkg,revision(pkg),*args))
    assert row["revision"]==revision(pkg)
    if row["status"] in ("unique","selected"):
        assert row["status"]=="selected" or row["count"]==1
        ref=json.loads(ok(TOOL,"read-refs",pkg,row["statement"]))["reads"][row["index"]]
        assert row["old"]==ref["target"]["id"] and row["type"]==ref["type"] and row["from"]==ref["target"]["name"]
    else: assert not {"statement","old","index","formal"}.intersection(row)
    return row

def build(work,old,source,want):
    dest=work/(source.name+".obc")
    info=json.loads(ok(TOOL,"build",source,dest,"--stats"))
    ok(TOOL,"check",dest)
    value=json.loads(ok(TOOL,"run",dest))
    assert value==want
    for i,exe in enumerate((EXE,FRESH,old)):
        image=work/(source.name+str(i)+".obc")
        ok(exe,"build",source,image)
        assert digest(image)==digest(dest)
    return {"sha256":digest(source),"obc":digest(dest),"value":value,"stats":info}

def change(row,value):
    assert row["status"]=="unique"
    return [row["statement"],str(row["index"]),row["old"],"int",str(value)]

def demo(work,old):
    text=EXAMPLE.read_text(encoding="utf8")
    original=packed(work,"final",text)
    before=digest(original); rev=revision(original)
    data={"source":build(work,old,EXAMPLE,[100,100,105])}
    cases={
        "all":("ambiguous",POINTS,3),
        "preliminary":("ambiguous",(*POINTS,"--owner-module","예선"),2),
        "final":("unique",(*POINTS,*FINAL),1),
        "add":("unique",(*BONUS,*FINAL),1),
        "second":("selected",(*POINTS,"--owner-module","예선","--choice","1"),2),
        "missing-index":("missing-choice",(*POINTS,"--choice","3"),3),
        "computed":("not-direct",("주함수","input","집계","경기",*FINAL),1),
        "field-access":("missing",("집계","field","기록","점수","--module","결승"),0),
        "optional":("missing",("주함수","field","기록","비고",*FINAL),0),
        "wrong":("missing",(*BONUS,"--owner-module","예선"),0),
        "ambiguous-root":("ambiguous-caller",("집계","field","기록","점수"),None),
        "missing-root":("missing-caller",("못찾음","input","집계","가산"),None)}
    answers={}
    for key,(status,args,count) in cases.items():
        row=find(original,*args,"--list")
        assert row["status"]==status and row.get("count")==count,row
        if count is not None: assert len(row["matches"])==count
        answers[key]=row
    assert sorted(answers["ambiguous-root"]["modules"])==sorted(["결승","예선"])
    for name,formal,source,index in [("final","4-1","1-2",3),("add","5-2","1-3",2),("second","2-1","1-2",1)]:
        x=answers[name]
        assert [x["statement"],x["formal"],x["old"],x["index"]]==[uid("1-4"),uid(formal),uid(source),index]
    assert find(original,*(normalize("NFD",a) for a in (*POINTS,*FINAL)),"--list")==answers["final"]
    data["queries"]=answers
    combined=[]
    for _,args,_ in cases.values():
        if combined: combined.append("--and")
        combined.extend([*args,"--list"])
    batch=json.loads(ok(TOOL,"find-reads",original,rev,*combined))
    assert batch["revision"]==rev and [dict(revision=rev,**q) for q in batch["queries"]]==list(answers.values())
    data["combinedQueries"]=len(batch["queries"])
    changes=change(answers["final"],90)+change(answers["add"],7)
    candidate=work/"fixed.ons"; later=work/"settings.ons"
    args=[original,rev,candidate,*changes]
    result=ok(TOOL,"edit-reads",*args).decode().strip()
    proof=json.loads(ok(TOOL,"verify-reads",*args))
    assert result==revision(candidate)==proof["revision"] and proof["count"]==2 and proof["verified"]
    data["proof"]=proof
    # Independently authored source, different packer, identical canonical bytes.
    control=work/"control.omni"
    code=text.replace("결승::기록(점수:기본)","결승::기록(점수:90)").replace("가산:추가","가산:7")
    control.write_bytes(pin(code,"final",0,True).encode())
    expected=work/"control.ons"
    ok(FRESH,"pack",expected,control)
    assert candidate.read_bytes()==expected.read_bytes()
    assert find(candidate,*POINTS,*FINAL)["status"]==find(candidate,*BONUS,*FINAL)["status"]=="not-direct"
    assert find(candidate,*POINTS)["count"]==3
    rejected("E_REVISION",TOOL,"find-reads",candidate,rev,*POINTS)
    ok(TOOL,"patch",candidate,result,later,uid("1-2"),"value","80",uid("1-3"),"value","3")
    for name,path,answer in (("결승점수",original,[100,100,105]),("결승변경",candidate,[100,100,97]),("설정변경",later,[80,80,97])):
        data[name]=build(work,old,path,answer)
        data[name]["revision"]=revision(path)
        (OUT/(name+".ons")).write_bytes(path.read_bytes())
    assert data["source"]["stats"]["memberUnnamed"]==2 and data["결승점수"]["stats"]["memberPins"]==9
    assert before==digest(original)
    bad=[[],[*POINTS,*FINAL,"--and"],[*POINTS,"--and","--and",*BONUS],[*BONUS,"--and",*POINTS,"--choice","-1"],
         [*POINTS,"--choice"],[*POINTS,"--choice","01"],[*POINTS,"--choice","-1"],[*POINTS,"--choice","4294967296"],
         [*POINTS,"--list","--list"],[*POINTS,*FINAL,*FINAL],[*POINTS,"--module","--list"],["주함수","read","기록","점수"]]
    for opts in bad: rejected("E_ARGUMENT",TOOL,"find-reads",original,rev,*opts)
    rejected("E_PATCH",TOOL,"find-reads",EXAMPLE,rev,*POINTS)
    data["invalidQueries"]=len(bad)+2
    return data

def kernel():
    results=[]
    for words,ids,word,identity,is_input,answer in [
        (["a","b"],["A","B"],"a","",True,1),(["a","b"],["A","B"],"a","B",True,2),
        (["a","b"],["A","B"],"a","X",False,None),(["a","b"],["A","B"],"","",True,None),
        (["a"],[""],"","",True,1),(["a"],[""],"","",False,None),
        (["a"],[],"a","",True,None),(["a"],["A"],"old","A",False,1),
        (["a","a"],["A","B"],"a","",True,2),(["a","b"],["A","B"],"unknown","",False,None)]:
        args=[words,ids,word,identity,is_input]
        values=[json.dumps(x) for x in args]
        result=ok(TOOL,"run",STAGE/"contracts.obc","호출계약::칸선택",*[j for x in values for j in ("--arg",x)]).decode().strip()
        assert result==("없음" if answer is None else f"있음({answer})"),(args,result)
        results.append([args,result])
    return results

def pair(owner):
    seen={}
    for i in range(4097):
        key=owner+"slot"+str(i)
        index=collision((key+"\0"+owner).encode())
        if index in seen: return seen[index],key
        seen[index]=key
def labels(work,old):
    a,b=pair("R"); c,d=pair("f")
    text=f"""1 function main
1-1 output list<integer>
1-2 const x value:4
1-3 const y value:6
1-4 const r value:R({b}:y,{a}:x)
1-5 return [r.{a},record.copy(r,{b}:x).{b},f({d}:y,{c}:x)]
2 record R
2-1 field {a} type:integer
2-2 field {b} type:integer
3 function f
3-1 input {c} type:integer
3-2 input {d} type:integer
3-3 output integer
3-4 return {c}*10+{d}
"""
    p=work/"collision.omni"; p.write_bytes(text.encode())
    pins=pin(text,"labels",0,True)
    def tag(path): return '@"'+uid(path,"labels")+'"'
    stale=pins.replace(f"{b}:y",a+tag("2-2")+":y").replace(f"{d}:y",c+tag("3-2")+":y")
    stale=stale.replace(f"r.{a},","r."+b+tag("2-1")+",").replace(f"r,{b}:x","r,"+a+tag("2-2")+":x")
    q=work/"pins.omni";q.write_bytes(stale.encode())
    builds=[build(work,old,s,[4,4,46]) for s in (p,q)]
    assert builds[0]["stats"]["memberOverlaps"]==7 and builds[1]["stats"]["memberPins"]==4
    pkg=work/"labels.ons";ok(TOOL,"pack",pkg,q)
    both=find(pkg,"main","field","R",b,"--list")
    assert both["status"]=="ambiguous" and [m["form"] for m in both["matches"]]==["record","copy"]
    sel=find(pkg,"main","field","R",b,"--list","--choice","1")
    arg=find(pkg,"main","input","f",d,"--list")
    assert sel["old"]==uid("1-2","labels") and arg["old"]==uid("1-3","labels")
    assert sel["index"]==2 and arg["index"]==3
    errors={}
    for label,code,body in [
        ("foreign-field","E_ID",stale.replace(tag("2-2")+":y",tag("3-2")+":y")),
        ("foreign-input","E_ID",stale.replace(tag("3-2")+":y",tag("2-2")+":y")),
        ("invalid-read","E_ID",stale.replace(tag("2-1")+",",tag("3-1")+",")),
        ("field","E_FIELD",text.replace(f"{b}:y","other:y")),
        ("argument","E_ARGUMENT",text.replace(f"{d}:y","other:y")),
        ("missing","E_ARGUMENT",text.replace(f"{b}:y,","")),
        ("dupe","E_ARGUMENT",text.replace(f"{d}:y",f"{c}:y")),
        ("twice","E_ARGUMENT",text.replace(f"{b}:y",f"{a}:y")),
        ("missing-name","E_ARGUMENT",text.replace(f"{c}:x","x")),
        ("anonymous-field","E_ARGUMENT",text.replace(f"{b}:y","y")),
        ("wrong-type","E_TYPE",text.replace(f"{b}:y",f"{b}:true")),
        ("first-error","E_TYPE",text.replace(f"{b}:y,{a}:x",f"{b}:true,invalid:x"))]:
        src=work/(label+".omni"); src.write_bytes(body.encode())
        out=work/"bad.obc"
        replies=[rejected(code,exe,"build",src,out) for exe in (EXE,FRESH,old,TOOL)]
        assert len(set(replies))==1 and not out.exists(),replies
        errors[label]=code
    return {"collisions":[a,b,c,d],"valid":builds,"copy":sel,"argument":arg,"errors":errors}

def contexts(work):
    rows={}
    for label,(kind,path,body,spec,want) in {
        "state":("정수","1-6-1",CASES["state"][3].replace("(_ * 원래)","두배(원래)")+"2 함수 두배\n2-1 입력 n 종류:정수\n2-2 출력 정수\n2-3 반환 n*2\n",("두배","n"),"36"),
        "failure":("결과<정수,정수>","1-4","1-4 반환 실패(두배(원래))\n2 함수 두배\n2-1 입력 n 종류:정수\n2-2 출력 정수\n2-3 반환 n*2\n",("두배","n"),"실패(12)"),
        "task":(CASES["task"][0],"1-4",CASES["task"][3].replace("_","원래"),("작업자","n"),"성공(성공(6))"),
        "nested":("관측<선택<정수>>","1-4","1-4 반환 확인(있음(두배(원래)))\n2 함수 두배\n2-1 입력 n 종류:정수\n2-2 출력 정수\n2-3 반환 n*2\n",("두배","n"),"확인(있음(12))")}.items():
        text=HEAD.format(kind)+body
        src=packed(work,label,text)
        info=find(src,"주함수","input",*spec)
        assert info["status"]=="unique" and info["statement"]==uid(path,label) and info["old"]==uid("1-2",label)
        dst=work/(label+"-alt.ons")
        args=[src,revision(src),dst,info["statement"],str(info["index"]),info["old"],"ref",uid("1-3",label)]
        ok(TOOL,"edit-reads",*args)
        assert json.loads(ok(TOOL,"verify-reads",*args))["verified"]
        image=dst.with_suffix(".obc");ok(TOOL,"build",dst,image)
        assert ok(TOOL,"run",image).decode().strip()==ok(EXE,"run",dst).decode().strip()==want
        rows[label]={"result":want,"query":info,"package":digest(dst)}
    return rows

def mutants(work,old):
    stage=work/"checker";stage.mkdir()
    for n in FILES: (stage/n).write_bytes((STAGE/n).read_bytes())
    exe=stage/FILES[0]; checker=stage/"contracts.obc"; out=work/"wrong.obc"
    checker.write_bytes((old.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",exe,"build",EXAMPLE,out)
    stats=json.loads(ok(TOOL,"build",EXAMPLE,work/"legacy.obc","--checker",checker,"--stats"))
    assert stats["rootFunctions"] and not stats["memberFields"]
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    ref="617-10 반환 자리(keys:words,key:word)"
    results={}
    for label,before,after in [("missing",ref,"617-10 반환 없음"),("zero",ref,"617-10 반환 있음(0)"),
        ("mismatch",ref,"617-10 반환 있음(1)"),("pin","617-8-1-1 반환 자리(keys:identities,key:identity)","617-8-1-1 반환 없음")]:
        assert body.count(before)==1
        src=work/(label+"-checker.omni");src.write_bytes(body.replace(before,after).encode())
        image=src.with_suffix(".obc")
        ok(FRESH,"build",src,image)
        checker.write_bytes(image.read_bytes())
        rejected("E_BIND_PROFILE",exe,"build",work/("pins.omni" if label=="pin" else "collision.omni"),out)
        assert not out.exists()
        results[label]="E_BIND_PROFILE"
    return results

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as td:
        work=Path(td);old=previous(work)
        report={"toolSha256":{n:digest(STAGE/n) for n in FILES},"seed":digest(EXE),"fresh":digest(FRESH),"prior":digest(PRIOR)}
        for name,fn in [("demo",demo),("kernel",lambda *_:kernel()),("labels",labels),("contexts",lambda w,_:contexts(w)),("mutants",mutants)]:
            report[name]=fn(work,old)
            print("PASS",name,flush=True)
        (OUT/"members.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
