"""Collection ownership, partial reads, overwritten results and ABI refusal tests."""
import json
from itertools import product
from pathlib import Path
import tempfile
from zipfile import ZipFile
from test_build_results import (ROOT,OUT as LAST,TOOL,EXE,STAGE,FILES,uid,packed,pin,revision,
                                ok,digest,rejected,wire)
from test_standalone_build import execute

OUT=ROOT/"output/build-collections-0.23"
FRESH=ROOT/"build/omnis-collections-seed.exe"
PRIOR=LAST/"OMNIS_공연조명과결과검사_Windows-x64.zip"
EXAMPLE=ROOT/"tests/주문시간.omni"
SAFE=ROOT/"tests/접수처리.omni"
LOSS=ROOT/"tests/접수누락.omni"
RULES=ROOT/"src/bootstrap/bind/모음검사.omni"
def previous(work):
    stage=work/"prior";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for n in FILES: (stage/n).write_bytes(z.read(n))
    return stage/FILES[0]

def compare(w,old,src,expected):
    images=[]
    for k,exe in enumerate((EXE,FRESH,old,TOOL)):
        out=w/(src.name+str(k)+".obc")
        raw=ok(exe,"build",src,out,*(["--stats"] if exe==TOOL else []))
        if exe==TOOL:
            stats=json.loads(raw)
            assert stats["collectionCalls"]+stats["collectionReuses"]==stats["collectionPlans"]+stats["collectionResults"]
        images.append(digest(out))
    assert len(set(images))==1,(src,images)
    ok(TOOL,"check",out)
    for exe,path in ((EXE,src),(FRESH,src),(TOOL,out)):
        value=ok(exe,"run",path).decode().strip()
        assert value==expected if isinstance(expected,str) else json.loads(value)==expected,(src,value,expected)
    return {"sha256":digest(src),"image":images[0],"stats":stats,"value":expected}

def matrix(w,old):
    b=lambda x:"참" if x else "거짓"
    extents=[];positions=[];decisions=[]
    for op,size,fixed,num in product(("array-get","array-at","length","from-list","to-list","list-at","invalid"),
                                     (0,1,2,7,1048576),(True,False),(0,1,2,7,1048576,1048577)):
        expect={"array-get":2 if size==1 else 1,"array-at":2 if size==1 and fixed and num==0 else 1,
                "length":0,"from-list":1 if not fixed else 2 if num==size else 0,
                "to-list":2,"list-at":2 if size==1 and fixed and num==1 else 1,"invalid":3}[op]
        extents.append((f'전달범위(operation:"{op}",size:{size},fixed:{b(fixed)},number:{num})',expect))
    for size,fixed,pos in product((0,1,2,3,4,7,1048576),(True,False),(-3,0,1,2,3,4,7,8,1048576,1048577,10**50)):
        positions.append((f"교체계획(size:{size},fixed:{b(fixed)},position:{pos})",0 if not fixed else 1+pos if 1<=pos<=size else 1))
    for mode,pending,stored in product(range(3),(True,False),(True,False)):
        expect=0 if not pending else 1 if mode==2 else mode if stored else 2
        decisions.append((f"남는결과(extent:{mode},pending:{b(pending)},stored:{b(stored)})",expect))
    text=RULES.read_text(encoding="utf8")
    # Split long list literals to stay inside the seed's per-expression bounds.
    rows=extents+positions+decisions
    text+="\n33 함수 주함수 모듈:모음검사 범위:공개\n33-1 출력 목록<정수>\n33-2 변수 답 종류:목록<정수> 값:[]\n"
    for j,(expr,_) in enumerate(rows,3):
        text+=f"33-{j} 바꾸기 대상:답 값:목록.추가(답,{expr})\n"
    text+=f"33-{len(rows)+3} 반환 답\n"
    src=w/"matrix.omni";src.write_bytes(text.encode())
    hashes=[]
    for k,exe in enumerate([EXE,FRESH,old,TOOL]):
        out=w/f"matrix{k}.obc";ok(exe,"build",src,out)
        hashes.append(digest(out))
    assert len(set(hashes))==1
    for exe,path in ((EXE,src),(TOOL,out)):
        answers=json.loads(ok(exe,"run",path,"모음검사::주함수"))
        assert answers==[v for _,v in rows]
    return dict(extents=len(extents),positions=len(positions),outcomes=len(decisions),source=digest(src),image=hashes[0])

def programs():
    r="result<integer,text>";lst=f"list<{r}>";opt=f"option<{lst}>"
    one=f'array<{r},1>.of(err("x"))'
    two=f'array<{r},2>.of(ok(1),err("x"))'
    text='실패("x")'
    row=f'const r type:{r} value:err("x")'
    items=f'const xs type:{lst} value:[err("x")]'
    take="match value:r\n@-1 case pattern:ok(v)\n@-2 case pattern:err(e)"
    def add(key,typ,expr,expect,*setup,detail=""):
        body=f"1 함수 주함수\n1-1 output {typ}\n"
        for j,line in enumerate((*setup,"return "+expr),2):
            body+=f"1-{j} "+line.replace("@",f"1-{j}")+"\n"
        assert (expect is None)==bool(detail)
        cases[key]=(body,expect,detail)
    cases={}
    for name,i in (("zero","0"),("one","1"),("past","2"),("negative","-1"),("huge","9"*100),("dynamic","k")):
        setup=["const k value:1"] if name=="dynamic" else []
        add("list"+name,"option<"+r+">",f'list<{r}>.of(err("x"))[{i}]',
            "있음("+text+")" if i=="1" else None,*setup,detail="" if i=="1" else "일부만")
        add("array"+name,"option<"+r+">",f'array.at({one},{i})',
            "있음("+text+")" if i=="0" else None,*setup,detail="" if i=="0" else "배열에서")
        add("new"+name,opt,f'list.replace([{r}.ok(1)],{i},err("new"))',None,*setup,
            detail="교체할 목록" if setup or i=="-1" else "교체로")
        add("newOwned"+name,opt,f'list.replace([r],{i},err("new"))',
            '있음([실패("new")])' if i=="1" else None,row,take,*setup,detail="" if i=="1" else "새 값")
        add("numbers"+name,"option<list<integer>>",f"list.replace([1,2],{i},7)",
            {"1":"있음([7, 2])","2":"있음([1, 7])","k":"있음([7, 2])"}.get(i,"없음"),*setup)
    add("arrget",r,"array.get("+one+",0)",text)
    add("arrloss",r,"array.get("+two+",1)",None,detail="배열에서")
    add("arrlen","integer","array.length("+one+")",None,detail="배열에서")
    add("arrtolist",lst,"array.to_list("+two+")",'[성공(1), 실패("x")]')
    add("arrfrom",f"option<array<{r},1>>",f'array<{r},1>.from_list([err("x")])','있음(배열[실패("x")])')
    add("arrmiss",f"option<array<{r},2>>",f'array<{r},2>.from_list([err("x")])',None,detail="배열에서")
    add("arrheld",f"option<array<{r},1>>",f'array<{r},1>.from_list(xs)',None,items,detail="'xs'")
    add("listlen","integer",f'list.length({lst}.of(err("x")))',None,detail="일부만")
    add("heldlen","integer","list.length(xs)",None,items,detail="'xs'")
    add("held","option<"+r+">","xs[1]",None,items,detail="'xs'")
    add("heldagain",lst,"xs",'[실패("x")]',items,"const n value:list.length(xs)")
    add("oldNamed",opt,'list.replace([r],1,ok(2))',None,row,detail="'r'")
    add("leaveNew",opt,"list.replace([],2,r)",None,row,detail="'r'")
    add("addNew",opt,'list.replace([r],1,ok(2))','있음([성공(2)])',row,take)
    add("kept",opt,'list.replace([err("x"),r],2,ok(2))','있음([실패("x"), 성공(2)])',row,take)
    add("stored-miss",opt,"list.replace([r],2,r)","없음",row,take)
    add("named-dynamic",opt,"list.replace(xs,i,r)",None,items,row,"const i value:1",detail="'xs'")
    add("mixed",f"option<{r}>","array.at(a,0)",'있음(실패("x"))',"const a value:"+one)
    add("reuse",f"list<option<integer>>","[list.at([1],1),list.at([2],1)]","[있음(1), 있음(2)]")
    add("empty","integer","array.length(array<integer,0>.of())","0")
    return cases

def check(w,old):
    result={}
    data=programs()
    data["order"]=(SAFE.read_bytes().decode("utf8"),["재료 부족","접수","접수","접수"],"")
    data["loss"]=(LOSS.read_bytes().decode("utf8"),None,"교체로")
    for name,(text,want,why) in data.items():
        p=w/(name+".omni");p.write_bytes(text.encode())
        if why:
            dest=w/"never.obc"
            msgs=[rejected("E_UNHANDLED",exe,"build",p,dest) for exe in (EXE,FRESH,old,TOOL)]
            assert len(set(msgs))==1 and why in msgs[0] and not dest.exists(),(name,msgs)
            result[name]={"sha256":digest(p),"error":msgs[0].split(p.name)[-1]}
        else:
            result[name]=compare(w,old,p,want)
    return result


def mutants(w,old):
    stage=w/"fault";stage.mkdir()
    for name in FILES: (stage/name).write_bytes((STAGE/name).read_bytes())
    tool=stage/FILES[0];bad=stage/"contracts.obc";dest=w/"never.obc"
    bad.write_bytes((old.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",tool,"build",SAFE,dest)
    legacy=w/"legacy.obc"
    stats=json.loads(ok(TOOL,"build",SAFE,legacy,"--stats","--checker",bad))
    assert stats["resultCalls"] and not stats["collectionCalls"]
    assert json.loads(ok(TOOL,"run",legacy))==["재료 부족","접수","접수","접수"]
    rejected("E_UNHANDLED",TOOL,"build",LOSS,dest,"--checker",bad)
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    changes=[
        ("skip-array","630-9-1-1-1-1 반환 2","630-9-1-1-1-1 반환 1","arrayzero"),
        ("claim-all","630-9-1-1-2-1 반환 1","630-9-1-1-2-1 반환 2","listzero"),
        ("miss-size","630-8-1-1-1-1-2-1 반환 0","630-8-1-1-1-1-2-1 반환 2","arrmiss"),
        ("invalid","630-7-1-1 반환 0","630-7-1-1 반환 3","arrlen"),
        ("index","631-5-1-1-1-1 반환 position+1","631-5-1-1-1-1 반환 position","order"),
        ("range","631-5-1-1-2-1 반환 1","631-5-1-1-2-1 반환 0","numberszero"),
        ("dynamic","631-5-2-1 반환 0","631-5-2-1 반환 1","numbersdynamic"),
        ("ignore","632-5-1-2-2-1 반환 2","632-5-1-2-2-1 반환 0","loss"),
        ("invent","632-5-2-1 반환 0","632-5-2-1 반환 1","numbersone"),
        ("borrow","632-5-1-2-1-1 반환 extent","632-5-1-2-1-1 반환 0","held"),
        ("leak","632-5-1-1-1-1 반환 1","632-5-1-1-1-1 반환 0","arrget"),
        ("missing-range","630 함수 전달범위","630 함수 누락","order"),
        ("missing-position","631 함수 교체계획","631 함수 누락","order"),
        ("missing-policy","632 함수 남는결과","632 함수 누락","order"),
        ("missing-parent","629 함수 떠나는칸","629 함수 누락","order")]
    faults={}
    for name,original,broken,key in changes:
        assert body.count(original)==1,original
        src=w/(name+"-fault.omni")
        src.write_bytes(body.replace(original,broken).encode())
        image=src.with_suffix(".obc")
        ok(FRESH,"build",src,image)
        bad.write_bytes(image.read_bytes())
        sample=w/(key+".omni")
        code="E_NAME" if name.startswith("missing") else "E_BIND_PROFILE"
        rejected(code,tool,"build",sample,dest)
        rejected(code,TOOL,"build",sample,dest,"--checker",bad)
        assert not dest.exists()
        faults[name]=code
    return dict(legacy=stats,faults=faults)

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d);old=previous(work)
        data=dict(toolSha256={k:digest(STAGE/k) for k in FILES},fresh=digest(FRESH),seed=digest(EXE),
                  prior=digest(PRIOR),matrix=matrix(work,old),programs=check(work,old))
        print("PASS",data["matrix"],len(data["programs"]),flush=True)
        data["mutants"]=mutants(work,old)
        (OUT/"collections.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",len(data["mutants"]["faults"]),"bad checkers")
if __name__=="__main__":main()
