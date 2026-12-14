"""Contrasting direct reads and unchanged-value traversal, with hand-labelled expected edges."""
import json,sys,tempfile
from pathlib import Path
from copy import deepcopy
from test_build_record_results import (ROOT,STAGE,FILES,TOOL,OUT,SAFE,EXPECTED,PRIOR,previous,
                                      uid,packed,revision,digest,ok,rejected,compare)
sys.path.insert(0,str(ROOT/"experiments/ai_view"))
from copy_table import table,expand

def cases():
    head="1 함수 주함수\n1-1 출력 정수\n1-2 변수 x 종류:정수 값:7\n"
    options={}
    def add(name,body,want,tail="1-9 반환 y\n",roots=("1-2",),dead=()):
        options[name]=(head+body+tail,roots,want,dead)
    y="1-3 변수 y 종류:정수 값:x\n"
    end={"1-9":[0]}
    chain={"1-2":{"1-3":[0]},"1-3":{"1-4":[0]},"1-4":end}
    add("chain",y+"1-4 상수 z 값:y\n",chain,"1-9 반환 z\n")
    add("twoRoots",y+"1-4 상수 z 값:y\n",chain,"1-9 반환 z\n",("1-3","1-2"))
    add("inputKilled",y+"1-4 바꾸기 대상:x 값:0\n",{"1-2":{"1-3":[0]},"1-3":end})
    add("copyKilled",y+"1-4 바꾸기 대상:y 값:0\n",{"1-2":{"1-3":[0]},"1-3":{}})
    add("self",y+"1-4 바꾸기 대상:y 값:y\n",chain)
    add("fork",y+"1-4 상수 z 값:x\n",{"1-2":{"1-3":[0],"1-4":[0]},"1-3":{"1-9":[0,2]},"1-4":{"1-9":[1]}},
        "1-9 반환 y+z+y\n")
    add("calc","1-3 상수 y 값:x+0\n",{"1-2":{"1-3":[0]}})
    add("call","1-3 상수 y 값:복제(x)\n",{"1-2":{"1-3":[0]}},"1-9 반환 y\n2 함수 복제\n2-1 입력 a 종류:정수\n2-2 출력 정수\n2-3 반환 a\n")
    add("short",y+"1-4 상수 z 값:(거짓 그리고 y=7) 또는 y=2\n",{"1-2":{"1-3":[0]},"1-3":{"1-4":[1],**end}})
    loop="1-4 반복 방식:정해진횟수 횟수:"
    body="\n1-4-1 바꾸기 대상:x 값:y\n1-4-2 바꾸기 대상:y 값:x\n"
    small={"1-2":{"1-3":[0]},"1-3":{"1-4-1":[0]},"1-4-1":{"1-4-2":[0]}}
    add("cycle",y+loop+"3"+body,{**small,"1-4-2":{"1-4-1":[0],**end}})
    add("once",y+loop+"1"+body,{**small,"1-4-2":end})
    add("zero",y+loop+"0"+body,{"1-2":{"1-3":[0]},"1-3":end,"1-4-1":{}},roots=("1-2","1-4-1"),dead=("1-4-1",))
    branch="1-4 조건 값:x=1\n1-4-1 참일때\n1-4-1-1 상수 z 값:y\n1-4-1-2 반환 z\n1-4-2 거짓일때\n1-4-2-1 상수 z 값:3\n1-4-2-2 반환 z\n"
    add("shadow",y+branch,{"1-2":{"1-3":[0],"1-4":[0]},"1-3":{"1-4-1-1":[0]},"1-4-1-1":{"1-4-1-2":[0]}},"")
    pair="1 함수 주함수\n1-1 출력 정수\n1-2 상수 p 값:R(x:7,y:8)\n1-3 상수 q 값:"
    tail="\n1-4 상수 z 값:q.y\n1-5 반환 z\n2 묶음 R\n2-1 칸 x 종류:정수\n2-2 칸 y 종류:정수\n"
    for name,value,unchanged in (("plain","p",True),("wrapped","묶음.복사(묶음.복사(p))",True),("changed","묶음.복사(p,x:7)",False)):
        options[name]=(pair+value+tail,("1-2",),{"1-2":{"1-3":[0]},**({"1-3":{"1-4":[0]}} if unchanged else {})},())
    options["booking"]=(SAFE.read_text(encoding="utf8"),("1-2",),
                        {"1-2":{"1-3":[0]},"1-3":{"1-4":[0]},"1-4":{"1-6":[0],"1-7":[0]}},())
    return options

def guards(p,view):
    rev=revision(p);sid=uid("1-2","booking")
    before=digest(p);denied=[]
    for code,args in (("E_ARGUMENT",[rev,"--copies"]),("E_ID",[rev,"--copies","1-2"]),
                      ("E_ID",[rev,"--copies",sid,"--copies"]),("E_REVISION",["0"*64,"--copies",sid]),
                      ("E_ARGUMENT",[rev,"--copies",sid,uid("1-6","booking")])):
        rejected(code,TOOL,"uses-of",p,*args)
        denied.append(code)
    assert before==digest(p)
    invalid=0
    for key,v in [("index",-1),("index",True),("index",len(view["ids"])),("index",0.0),
                  ("revision","0"*64),("ids",view["ids"][:1]),("ids",view["ids"]+view["ids"][:1]),
                  ("format","copy-uses-2"),("zeroBasedIdsIn",[])]:
        sample=deepcopy(view)
        if key=="index":sample["writes"][0]["statement"]=v
        else:sample[key]=v
        try:expand(sample,rev)
        except ValueError:invalid+=1
        else:raise AssertionError((key,v))
    return dict(queries=denied,malformedTables=invalid)

def audit(w,old):
    data=dict(toolSha256={k:digest(STAGE/k) for k in FILES},prior=digest(PRIOR),paths={})
    for name,(src,roots,want,dead) in cases().items():
        p=packed(w,name,src);before=digest(p)
        rev=revision(p);ids=[uid(k,name) for k in roots]
        direct=ok(TOOL,"uses-of",p,rev,*ids)
        assert direct==ok(old,"uses-of",p,rev,*ids)
        report=json.loads(ok(TOOL,"uses-of",p,rev,"--copies",*ids))
        assert [r["statement"] for r in report["writes"]]==ids
        rows=report["writes"]+report["copies"]
        assert len(rows)==len(want) and set(r["statement"] for r in rows)=={uid(k,name) for k in want},name
        reference=json.loads(ok(old,"uses-of",p,rev,*[r["statement"] for r in rows]))["writes"]
        stripped=deepcopy(rows)
        for row in stripped:
            for use in row["uses"]:
                if use.pop("unchangedCopy",False): assert name in ("booking","wrapped")
        assert stripped==reference
        for k,expected in want.items():
            row,=[r for r in rows if r["statement"]==uid(k,name)]
            assert row["onPath"]==(k not in dead)
            actual={use["statement"]:use["indices"] for use in row["uses"]}
            assert actual=={uid(s,name):v for s,v in expected.items()},(k,name,actual)
            for sid,indices in actual.items():
                refs=json.loads(ok(TOOL,"read-refs",p,sid))["reads"]
                assert all(refs[i]["target"]["id"]==row["binding"] for i in indices)
        view=table(report,rev)
        assert expand(json.loads(json.dumps(view)),rev)==report and before==digest(p)
        data["paths"][name]=dict(source=src,package=before,report=report,expected=want)
        if name=="booking":
            data["guards"]=guards(p,view)
            (OUT/"예약확인.ons").write_bytes(p.read_bytes())
            data["booking"]=compare(w,old,OUT/"예약확인.ons",EXPECTED)
            (OUT/"예약조회.json").write_text(json.dumps(view,ensure_ascii=False,indent=2),encoding="utf8")
    return data

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);data=audit(w,previous(w))
        (OUT/"copies.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",len(data["paths"]),data["guards"])
if __name__=="__main__":main()
