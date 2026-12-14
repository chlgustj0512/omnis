"""Independent boundaries on site count, scope and signed arithmetic, plus diagnostic replay."""
from item_actions import *
from collections import Counter
import trial_actions as trials
def cases(w):
    metadata={}
    for n in (0,1,128,129):
        root=w/str(n);root.mkdir()
        src=root/"books.omni";lib=root/"books.ons"
        app=root/"desk.omni";lock=root/"omnis.lock"
        if n:
            text="\n".join(f"{i} 함수 장부{i} 모듈:자료 범위:공개\n{i}-1 출력 목록<정수>\n{i}-2 반환 [0,{i},-3]"for i in range(1,n+1))
            program=f"1 함수 끝 모듈:화면 범위:공개\n1-1 출력 목록<정수>\n1-2 반환 기록::장부{n}()\n"
        else:
            text="1 함수 고정 모듈:자료 범위:공개\n1-1 출력 목록<정수>\n1-2 반환 [2+3]"
            program="1 함수 끝 모듈:화면 범위:공개\n1-1 출력 목록<정수>\n1-2 반환 기록::고정()\n"
        src.write_bytes(pin(text,f"pages-{n}",1,True).encode())
        app.write_bytes(program.encode())
        checked(BEFORE,"pack",lib,src)
        checked(BEFORE,"lock",lock,lib,"자료","기록")
        args=[app,"--lock",lock,"--library",lib]
        last=n
        if n==129:
            # The package address order can differ from lexical declaration numbers.
            index=call(BEFORE,"items",*args)["rows"][-1]
            last=int(index["function"][2:])
            app.write_bytes(program.replace("기록::장부129()",f"기록::장부{last}()").encode())
        snapshot=files(root)
        pages=[contexts(args)]
        if n>128:pages.append(call(EXE,"items",*args,"--session",pages[0]["session"],"--context",129,128))
        rows=sum([p["rows"]for p in pages],[])
        old=call(BEFORE,"items",*args)
        assert all(p["total"]==n and p["session"]==old["session"]for p in pages)
        assert len(rows)==n and [v["site"]for v in rows]==list(range(1,n+1))
        assert not pages[-1]["moreSites"]and pages[0]["moreSites"]==(n>128)
        for row,ref in zip(rows,old["rows"],strict=True):
            assert all(row[k]==v for k,v in ref.items())
            k=int(row["function"][2:])
            assert row["values"]==["0",str(k),"-3"]
            assert [u["name"]for u in row["consumers"]]==(["끝"]if k==last else [])
        metadata[str(n)]=dict(lengths=[len(p["rows"])for p in pages],pages=key(wire(pages)))
        if n==129:
            target,=[r for r in rows if r["consumers"]]
            assert target["site"]==129
            tail=[*args,"--session",old["session"],"--add",129,-3,3]
            plan=call(EXE,"preview-items",*tail)
            out=w/"checked"
            receipt=call(EXE,"save-items",*tail,"--expect",plan["ticket"],"--out",out)
            assert receipt==plan and plan["changes"][0]["new"]=="0"
            for tool in (BEFORE,EXE):assert call(tool,"run",out/"program.obc","화면::끝")==[0,last,0]
            metadata[str(n)].update(result=digest(out/"program.obc"),selected=last)
        assert files(root)==snapshot
    return metadata
def diagnosis():
    _,tasks=trials.inspect_suite()
    rows=[json.loads(s)for s in trials.LOG.read_bytes().splitlines()]
    results={}
    for arm in trials.ARMS:
        trial=[r for r in rows if r["arm"]==arm and r["group"]=="open"]
        negative=[];counts=Counter();attempts=Counter()
        for r in trial:
            t=tasks[r["index"]];z=r["check"];listed=False
            for turn in r["turns"]:
                a=turn["action"]or{}
                if a.get("tool")=="list"and type(turn["result"])==list:listed=True
                elif a.get("tool")=="edit":
                    if not listed:attempts["beforeList"]+=1
                    elif a["target"]not in (name+"::"+t["func"] for name in t["names"]):attempts["unknownAfterList"]+=1
                    elif "error"in turn["result"]:attempts["refused"]+=1
                    else:attempts["saved"]+=1
            if all(t["values"][t["side"]][p-1]+t["delta"]<0 for p in t["allow"]):
                negative.append(dict(index=r["index"],model=r["model"],status=r["status"],ok=z["complete"]))
            code=("exact"if z["complete"]else"wrongScope"if z["totalOK"]else"wrongValue"if z["scopeOK"]else"both")if z["saved"]else r["status"]
            counts[code]+=1
        assert len(trial)==sum(counts.values())==24 and len(negative)==4
        assert sum(attempts.values())==sum(r["edits"]for r in trial)
        results[arm]=dict(outcomes=dict(counts),attempts=dict(attempts),negative=negative)
    return results
def run(w):return dict(binary=digest(EXE),pages=cases(w),analysis=diagnosis())
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("boundaries",r)
    print("PASS",[(k,v["lengths"])for k,v in r["pages"].items()])
    for k,v in r["analysis"].items():print(k,v["outcomes"],v["attempts"])
