"""Cross-check native before/after results against the prior runtime and independent ONS mutations."""
import json,sys,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
from unittest.mock import patch
import trial_compare as t
import test_scalar,regress_scalar
from test_package import canonical,revision
from trial_compare import ROOT,OUT,EXE,read,digest,seal,cli

OLD=t.prev.OUT/"omnis.exe"
EXAMPLES=[ROOT/p for p in ["src/tools/묶음검산.omni","examples/records/두팀점수.omni","examples/tasks/저녁준비.omni",
                            "examples/05-오류-위치.omni"]]
def request(before,after):
    return ["compare-revisions",before,read(before)["revision"],after,read(after)["revision"]]

def run(*args,error=None,rc=0):
    p=subprocess.run([EXE,*map(str,args)],capture_output=True,timeout=40)
    if error:
        assert p.returncode==2 and not p.stdout and (" "+error+":") in p.stderr.decode(),(
            args[:7],error,p.returncode,p.stderr.decode()[:350],p.stdout[:120])
        return
    assert p.returncode==rc and not p.stderr,(args[:7],rc,p.returncode,p.stderr.decode()[:350])
    return json.loads(p.stdout)

def rows_args(rows):
    return [s for fn,args in rows for s in ["--case",fn,*[i for a in args for i in ("--arg",a)]]]

def cross(w,before,after,rows):
    args=rows_args(rows)
    doc=run(*request(before,after),*args)
    assert doc["format"]=="omnis-compare-revisions/1" and doc["packageId"]==read(before)["packageId"]==read(after)["packageId"]
    assert len(doc["results"])==len(rows)
    assert doc["checks"]==doc["failed"]==0
    assert doc["changed"]==sum(r["changed"] for r in doc["results"])
    for key,src in [("before",before),("after",after)]:
        pkg=read(src)
        assert doc[key+"Revision"]==pkg["revision"]
        img=w/(str(len(list(w.iterdir())))+".obc")
        receipt=json.loads(test_scalar.cli("build-revision",src,pkg["revision"],img,exe=OLD))
        assert digest(img)==receipt["imageSha256"]==doc[key+"ImageSha256"]
        control=json.loads(test_scalar.cli("run-many",img,"--expect",digest(img),*args,exe=OLD))
        ids={n["id"] for n in pkg["nodes"] if n["kind"]=="function"}
        for row,rec,(fn,values) in zip(doc["results"],control["results"],rows,strict=True):
            assert row["entry"]==rec["entry"]==fn and row["args"]==rec["args"]==list(values)
            assert row[key]==rec["value"] and row[key+"State"]==rec["state"]
            assert row["id"] in ids and row["type"]==rec["type"]
            assert row["changed"]==(row["beforeState"]!=row["afterState"])
            assert row["rule"]=="observe" and row["pass"] is None
    return doc

def check():
    assert "compare-revisions" in cli("--help")
    assert json.loads(cli("doctor","--json"))["ok"]
    failures=Counter()
    def reject(code,*args):
        run(*args,error=code)
        failures[code]+=1
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="비교 시험 ") as temp:
        w=Path(temp)
        def pack(src):
            dest=w/(src.stem+".ons")
            cli("pack",dest,src)
            assert canonical(read(dest))==dest.read_bytes()
            return dest
        def store(data,name):
            data["revision"]=revision(data)
            dest=w/(name+".ons")
            with dest.open("xb") as f:f.write(canonical(data))
            return dest
        def text(title,body):
            p=w/(title+".omni")
            p.write_bytes(body.encode())
            return pack(p)
        def change(src,edits):
            data=read(src)
            for (owner,number,kind,old,new) in edits:
                scope=json.loads(cli("value-sites",src,data["revision"]))["sites"]
                record,=[s for s in scope if s["owner"]["name"]==owner and s["at"]==number and s["before"]==[kind,old]]
                yield from [record["statement"]["id"],number,kind,old,new]
        program,board,task,zero=map(pack,EXAMPLES)
        base=read(program)
        # Two observed strings inside distinct variants, plus a divisor.
        sites=json.loads(cli("value-sites",program,base["revision"]))["sites"]
        edits=[]
        for before,after in [("대기","재확인"),("범위 밖","입력 오류"),("3","7")]:
            r,=[s for s in sites if s["before"][1]==before]
            edits.extend([r["statement"]["id"],r["at"],r["kind"],before,after])
        ticket=json.loads(cli("plan-value",program,base["revision"],*edits))
        target=w/"다른 이름.ons"
        edit=program,base["revision"],target,ticket["ticket"],*edits
        cli("edit-value",*edit);cli("verify-value",*edit)
        cases=[("검산::판독",[x,y]) for x,y in (("참","0"),("거짓","0"),("논리.모름","0"),("참","-1"))]
        cases += [("검산::삼등분",["2/7"]),("검산::복사",[json.dumps('눈 "높이"🍐\n',ensure_ascii=False)]),
                  ("검산::누적",["[4,8,9]"]),("검산::누적",["[]"]),("검산::삼등분",[str(10**127+3)])]
        before_files={p:digest(p) for p in w.iterdir()}
        diff=cross(w,program,target,cases)
        assert [r["changed"] for r in diff["results"]]==[False,False,True,True,True,False,False,False,True]
        assert len({r["beforeState"] for r in diff["results"][:4]})==4
        assert diff["results"][4]["before"]=="2/21" and diff["results"][4]["after"]=="2/49"
        assert diff["results"][2]["after"]=='성공(미확인("재확인"))'
        assert diff["results"][3]["after"]=='실패("입력 오류")'
        reverse=cross(w,target,program,list(reversed(cases)))
        for r,s in zip(diff["results"],reversed(reverse["results"]),strict=True):
            assert r["beforeState"]==s["afterState"] and r["afterState"]==s["beforeState"]
        req=request(program,target)
        keep=rows_args(cases[:1]);change_only=rows_args(cases[2:3])
        passed=run(*req,*keep,"--keep",*change_only,"--change")
        assert [x["pass"] for x in passed["results"]]==[True,True] and passed["failed"]==0
        failed=run(*req,*keep,"--change",*change_only,"--keep",rc=3)
        assert failed["failed"]==failed["checks"]==2 and not any(x["pass"] for x in failed["results"])
        assert run(*req,*keep,"--keep",*change_only,"--keep",rc=3)["failed"]==1
        repeat=cross(w,program,program,[cases[0]]*128)
        assert repeat["changed"]==0 and repeat["results"]==[repeat["results"][0]]*128
        reject("E_COUNT",*req,*(keep*129))
        for invalid in [[],["--case"],["--case",""],[*keep,"--keep","--change"],[*keep,"--want","참"],
                        [*keep,"--read-file","x"],["--case","--arg"],[*keep,"--change","--change"]]:
            reject("E_ARGUMENT",*req,*invalid)
        for code,rest in [("E_ENTRY",["--case","검산::판독","--arg","거짓"]),
                          ("E_TYPE",["--case","검산::삼등분","--arg","참"]),
                          ("E_ENTRY_DATA",["--case","검산::삼등분","--arg","2+2"]),
                          ("E_NAME",["--case","검산::없다"])]:
            reject(code,*req,*keep,*rest)
        for idx in [2,4]:
            wrong=req.copy();wrong[idx]="0"*64
            reject("E_REVISION",*wrong,*keep)
        reject("E_PACKAGE","compare-revisions",EXAMPLES[0],"0"*64,*req[3:],*keep)
        reject("E_IDENTITY",*request(program,board),*keep)
        reject("E_PROBE_EFFECT",*request(task,task),"--case","주함수")
        reject("E_ZERO_DIVIDE",*request(zero,zero),"--case","주함수")
        corrupt=w/"bad.ons"
        corrupt.write_bytes(program.read_bytes().replace("대기".encode(),"변경".encode(),1))
        reject("E_PACKAGE",*req[:3],corrupt,base["revision"],*keep)
        # Legal, canonical revisions with the same results but a different declaration or input shape.
        simple=text("identity","1 function main\n1-1 input x type:integer\n1-2 output integer\n1-3 return 8\n")
        for kind in ("function","input","output"):
            doc=read(simple)
            subject,=[n for n in doc["nodes"] if n["kind"]==kind]
            current=subject["id"]
            new="bc38c3fe-aa9e-45e9-95b9-7795a8794ffc"
            doc=json.loads(canonical(doc).replace(current.encode(),new.encode()))
            doc["nodes"].sort(key=lambda r:r["id"])
            other=store(doc,kind)
            assert cli("run",other,"main","--arg","1")=="8"
            reject("E_CONTRACT",*request(simple,other),"--case","main","--arg","1")
        doc=read(simple)
        next(n for n in doc["nodes"] if n["kind"]=="input")["attributes"]["type"]="rational"
        other=store(doc,"input-type")
        assert cli("run",other,"main","--arg","1")=="8"
        reject("E_CONTRACT",*request(simple,other),"--case","main","--arg","1")
        # Different canonical record member identity, no change to the display.
        data=read(board)
        fld=next(n for n in data["nodes"] if n["kind"]=="field" and n["attributes"]["name"]=="메모")
        swapped=json.loads(canonical(data).replace(fld["id"].encode(),b"259def82-f219-43a5-9121-a3276f589a48"))
        swapped["nodes"].sort(key=lambda n:n["id"])
        wrong=store(swapped,"different-member")
        assert cli("run",board)==cli("run",wrong)
        reject("E_CONTRACT",*request(board,wrong),"--case","주함수")
        edits=list(change(board,[("주함수",1,"integer","2","3")]))
        rcpt=json.loads(cli("plan-value",board,data["revision"],*edits))
        updated=w/"board2.ons"
        cli("edit-value",board,data["revision"],updated,rcpt["ticket"],*edits)
        board_check=cross(w,board,updated,[("주함수",[])])
        assert board_check["changed"]==1 and "원정: 8" in board_check["results"][0]["after"]
        # Go beyond scanning either source. A constant on a path that was not taken has no observed delta.
        routed=text("byinput","1 함수 경로\n1-1 입력 허용 종류:판정\n1-2 출력 정수\n1-3 조건 값:허용\n"
                    "1-3-1 참일때\n1-3-1-1 반환 42\n1-3-2 거짓일때\n1-3-2-1 반환 7\n")
        rev=read(routed)["revision"]
        edits=list(change(routed,[("경로",1,"integer","42",str(2**201+31))]))
        alt=w/"changed.ons"
        receipt=json.loads(cli("plan-value",routed,rev,*edits))
        cli("edit-value",routed,rev,alt,receipt["ticket"],*edits)
        branch=cross(w,routed,alt,[("경로",["거짓"]),("경로",["true"]),("경로",["참"])])
        assert [r["changed"] for r in branch["results"]]==[False,True,True]
        assert branch["results"][1]["after"]==branch["results"][2]["after"]==str(2**201+31)
        assert all(digest(p)==h for p,h in before_files.items())
        return dict(rules=[passed["checks"],failed["failed"]],cap=128,errors=dict(failures),
                    originalUnchanged=True,cases=len(cases),reverse=True,recordChange=board_check["changed"],
                    states=[[r["before"],r["after"],r["changed"]] for r in diff["results"]],
                    byInput=[r["changed"] for r in branch["results"]],crossChecks=2*len(cases)+128+1+3)

def legacy():
    with patch.object(test_scalar,"EXE",EXE),patch.object(regress_scalar,"EXE",EXE):
        reg=regress_scalar.execute_regressions()
    assert reg==read(t.prev.OUT/"regression.json")
    return reg

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    for name,fn in [("native",check),("regression",legacy)]:
        data=fn()
        path=OUT/(name+".json")
        if record and not path.exists():seal(path,data)
        assert read(path)==data
        print("PASS",name,flush=True)
