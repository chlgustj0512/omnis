
"""Independent use-edge labels and read ordinals, including replacement on a second path."""
from test_build_stages import (ROOT,OUT,TOOL,EXE,STAGE,FILES,EXAMPLE,previous,tools,uid,pin,packed,revision,
                              compare,ok,digest,rejected,execute)
from review_field_copies import fixture,queries,QUERY,review_field,LABELS,SIZES
from test_write_history import refuse
import json,tempfile
from pathlib import Path
from unicodedata import normalize

def graphs(w,old):
    tail="""2 묶음 R
2-1 칸 x 종류:정수
2-2 칸 y 종류:정수
3 묶음 S
3-1 칸 x 종류:정수
4 함수 echo
4-1 입력 arg 종류:R
4-2 출력 R
4-3 반환 arg
"""
    src="1 함수 주함수\n1-1 출력 정수\n1-2 변수 p 종류:R 값:R(x:1,y:2)\n"
    cases={}
    for name,expr,roles,answer in [
        ("plain","p",["carry"],"q.x"),("same","묶음.복사(p)",["carry"],"q.x"),
        ("keep","묶음.복사(p,y:2)",["carry"],"q.x"),("drop","묶음.복사(p,x:2)",["replaced"],"q.x"),
        ("again","묶음.복사(p,x:p.x)",["replaced","carry"],"q.x"),
        ("calc","묶음.복사(p,x:p.x+1)",["replaced","read"],"q.x"),
        ("other","묶음.복사(p,x:p.y)",["replaced","other"],"q.x"),
        ("extra","묶음.복사(p,y:p.x)",["carry","read"],"q.x"),
        ("build","R(y:p.y,x:p.x)",["other","carry"],"q.x"),
        ("alien","S(x:p.x)",["read"],"q.x"),("call","echo(p)",["read"],"q.x"),
        ("nested","묶음.복사(묶음.복사(p,x:2),y:3)",["replaced"],"q.x"),
        ("calc2","p.x+p.y",["read","other"],"q"),("project","p.x",["carry"],"q"),
        ("ignore","p.y",["other"],"q")]:
        expected={"1-2":{"1-3":roles}}
        if "carry" in roles:expected["1-3"]={"1-9":["read"]}
        cases[name]=(f"1-3 상수 q 값:{expr}\n1-9 반환 {answer}\n",expected)
    cases["back"]=("1-3 상수 q 값:p.x\n1-4 상수 s 값:q\n1-5 상수 t 값:R(x:s,y:9)\n1-9 반환 t.x\n",
                   {"1-2":{"1-3":["carry"]},"1-3":{"1-4":["carry"]},"1-4":{"1-5":["carry"]},"1-5":{"1-9":["read"]}})
    cases["overwrite"]=("1-3 바꾸기 대상:p 값:R(x:2,y:1)\n1-9 반환 p.x\n",{"1-2":{}})
    cases["skip"]=("1-3 상수 b 값:거짓 그리고 p.x=3\n1-9 반환 p.y\n",{"1-2":{"1-9":["other"]}})
    cases["branch"]=("1-3 조건 값:p.x=1\n1-3-1 참일때\n1-3-1-1 바꾸기 대상:p 값:묶음.복사(p,x:9)\n1-3-2 거짓일때\n1-9 반환 p.x\n",
                     {"1-2":{"1-3":["read"],"1-3-1-1":["replaced"],"1-9":["read"]}})
    for i in range(3):
        update={"1-3-1":["carry"]};end={"1-9":["read"]}
        expect={"1-2":update if i else end}
        if i:expect["1-3-1"]={**end,**(update if i==2 else {})}
        cases[f"repeat{i}"]=(f"1-3 반복 방식:정해진횟수 횟수:{i}\n1-3-1 바꾸기 대상:p 값:묶음.복사(p,y:4)\n1-9 반환 p.x\n",expect)
    results={}
    for key,(body,want) in cases.items():
        p=packed(w,key,src+body+tail);rev=revision(p)
        root=uid("1-2",key);field=uid("2-1",key)
        for flags in ([],["--copies"]):
            a=["uses-of",p,rev,*flags,root]
            assert ok(old,*a)==ok(TOOL,*a)
        report=json.loads(ok(TOOL,"uses-of",p,rev,"--field",field,root))
        assert (report["revision"],report["owner"],report["field"],report["name"])==(rev,uid("2",key),field,"x")
        rows=report["writes"]+report["copies"]
        assert len(rows)==len(want) and len({r["statement"] for r in rows})==len(want)
        for path,expected in want.items():
            row,=[r for r in rows if r["statement"]==uid(path,key)]
            actual={u["statement"]:u["routes"] for u in row["uses"]}
            assert row["onPath"] and len(actual)==len(row["uses"]) and actual=={uid(k,key):v for k,v in expected.items()},(key,path,actual,expected)
            for edge in row["uses"]:
                reads=json.loads(ok(TOOL,"read-refs",p,edge["statement"]))["reads"]
                assert [i for i,r in enumerate(reads) if r["target"]["id"]==row["binding"]]==edge["indices"]
                assert len(edge["indices"])==len(edge["routes"])
        results[key]=report
    for args in [(uid("3-1",key),root),(root,root),(field,uid("1",key)),(field,)]:
        rejected("E_ARGUMENT",TOOL,"uses-of",p,rev,"--field",*args)
    bad=execute(TOOL,"uses-of",p,"0"*64,"--field",field,root)
    assert bad.returncode and not bad.stdout and b"E_" in bad.stderr
    return results

def demo(w,old):
    src=EXAMPLE.read_text(encoding="utf8")
    p=w/"배송비사본.ons";p.write_bytes(packed(w,"parcel",src).read_bytes())
    base=revision(p);before=digest(p);sid=uid("1-3","parcel")
    found=json.loads(ok(TOOL,"find-reads",p,base,*QUERY,"--form","record","--list"))
    assert found["count"]==1 and found["statement"]==sid and found["index"]==0
    assert found["formal"]==uid("2-2","parcel") and found["old"]==uid("1-2","parcel")
    records=[]
    for k in ("2-2","2-1"):
        r=json.loads(ok(TOOL,"uses-of",p,base,"--field",uid(k,"parcel"),sid))
        records.append(r)
    assert [e["routes"] for e in records[1]["writes"][0]["uses"]]==[["replaced"]]
    dest=w/"일반요금변경.ons"
    args=[p,base,dest,sid,"0",found["old"],"int","3500"]
    stamp=ok(TOOL,"edit-reads",*args).decode().strip()
    for t in (old,TOOL):
        proof=json.loads(ok(t,"verify-reads",*args))
        assert proof["verified"] and proof["revision"]==stamp==revision(dest)!=base
    standalone=w/"manual.omni";standalone.write_bytes(pin(src.replace("배송비:기본비","배송비:3500"),"parcel",0,True).encode())
    independent=w/"manual.ons";ok(TOOL,"pack",independent,standalone)
    assert independent.read_bytes()==dest.read_bytes() and digest(p)==before
    for t in (p,dest):(OUT/t.name).write_bytes(t.read_bytes())
    return dict(before=compare(w,old,p,[3,3000,6000]),after=compare(w,old,dest,[3,3500,6000]),
                query=found,graphs=records,proof=proof)
def gates(w):
    cases={}
    for n in SIZES:
        p,src,tag,order,roots=fixture(w,n)
        rev=revision(p)
        def ask(dest=None,scope="statement",value=3500,callback=None):
            return review_field(TOOL,p,rev,"주함수","주문",normalize("NFD","배송비"),into="접수",value=value,scope=scope,destination_id=dest,ask=callback)
        for name,(sid,dest) in roots.items():
            assert ask(dest,"iteration") is None and ask() is None
            refuse(ask,sid);refuse(ask,dest,value=True)
            r=ask(dest)
            assert r.confirmed(statement=sid,scope="statement",revision=rev).previous=="기본비"
            refuse(r.confirmed,statement=dest,scope="statement",revision=rev)
            refuse(r.confirmed,statement=sid,scope="iteration",revision=rev)
            refuse(r.confirmed,statement=sid,scope="statement",revision="0"*64)
        sid,dest=next(iter(roots.values()))
        assert ask(dest,callback=lambda *_:'{"move":"보류"}') is None
        assert ask(dest,callback=lambda *_:'{"move":"0"}').selected.identity==sid
        for bad in ('{"move":"1"}','{"move":"3"}','{"move":0}','{"move":"0","move":"0"}','{"move":"0","id":"x"}'):
            refuse(ask,dest,callback=lambda *_:bad)
        before=p.read_bytes()
        def swapped(*_):
            p.write_bytes(b"changed")
            return '{"move":"0"}'
        refuse(ask,dest,callback=swapped)
        p.write_bytes(before)
        cases[str(n)]=roots
    for i,line in enumerate(["상수 추가 값:접수.배송비","상수 추가 값:접수.배송비+1","상수 추가 값:묶음.복사(접수,배송비:접수.배송비)",
                            "조건 값:참\n1-4-1-1 참일때\n1-4-1-2 거짓일때"]):
        text=src.replace("1-5 상수",f"1-4-1 {line}\n1-5 상수")
        # Keep siblings at function level, with distinct paths.
        import re
        text=re.sub(r"(?m)^1-(\d+)",lambda m:"1-"+str(int(m[1])*10),text).replace("1-40-1","1-41")
        p=packed(w,f"ambiguous{i}",text)
        refuse(queries,lambda *a:ok(TOOL,*a).decode(),p,tag,"field")
    for i,expr in enumerate(("일반+1","일반+일반","별도1.배송비")):
        p=packed(w,f"computed{i}",src.replace("반환 [일반,",f"반환 [{expr},"))
        refuse(queries,lambda *a:ok(TOOL,*a).decode(),p,tag,"field")
    return cases

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w)
        data=dict(toolSha256=tools(),demo=demo(w,old),graphs=graphs(w,old),gates=gates(w))
        (OUT/"field.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",len(data["graphs"]),len(data["gates"]))
if __name__=="__main__":main()
