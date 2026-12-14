"""Compare a blind menu and a menu disclosing peer patterns. Only the host
has edit authority. Rotate the order of equal assignments across fixtures."""
from pathlib import Path
import json
import tempfile
from statistics import median
from test_build_paths import (ROOT,OUT as LAST,TOOL,EXE,FILES,STAGE,ok,digest,revision,packed,uid,ZipFile)
from review_build_paths import SIZES,Counts,wire,sample,compare_builds
from write_selection import review,pattern_menu,_rows,menu

OUT=ROOT/"output/build-cases-0.23"
PRIOR=LAST/"OMNIS_게임체력과실행경로_Windows-x64.zip"
EXAMPLE=ROOT/"tests/센서재조회.omni"
FRESH=ROOT/"build/omnis-cases-seed.exe"
QUERY=("판독","input","설정","초")
DEST=("--into","간격")
START=[[1,0,0],[2,10],[3,10],[4,10]]
TAGS=("성공 / 확인 / 없음","성공 / 미확인","실패")
MODES=("writes","branches")
def previous(work):
    stage=work/"prior";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for n in FILES: (stage/n).write_bytes(z.read(n))
    return stage/FILES[0]

def fixture(work,n):
    order=[(SIZES.index(n)+j)%3 for j in range(3)]
    tag=f"sensor{n}"
    lines=EXAMPLE.read_text(encoding="utf8").splitlines()
    start=next(i for i,x in enumerate(lines) if x.startswith("2-5-2 "))
    rotated=[line.replace(f"2-5-{k+2}",f"2-5-{j+2}",1) for j,k in enumerate(order)
             for line in lines[start+k*3:start+k*3+3]]
    src="\n".join(lines[:start]+rotated+lines[start+9:])+"\n"
    src+="".join(f"\n{i} 함수 예비{i}\n{i}-1 출력 정수\n{i}-2 반환 {i}\n" for i in range(4,n+1))
    p=packed(work,tag,src)
    assert sum(x["kind"]=="function" for x in json.loads(p.read_bytes())["nodes"])==n
    return p,tag,order,src

def expected(pos):
    result=[r.copy() for r in START]
    result[pos+1][1]=25
    return result

def one(folder,src,tag,order,mode,old,pos,counts):
    folder.mkdir()
    rev=revision(src)
    exe=old if mode=="writes" else TOOL
    events=[];calls=[]
    def invoke(*args):
        rc,raw,err,stats=sample([exe,*args])
        assert not rc and not err,(args,err)
        answer=raw.decode().strip()
        events.append({"args":[exe.name,*[s.name if isinstance(s,Path) else s for s in args]],"reply":answer})
        calls.append(stats)
        return answer
    info=json.loads(invoke("find-reads",src,rev,*QUERY,*DEST,"--"+mode))
    rows=_rows(info,rev,"간격")
    assert len(rows)==3 and all(r.source=="기본간격" for r in rows)
    if mode=="branches":
        assert [r["경우"] for r in pattern_menu(info,rows)]==[TAGS[i] for i in order]
    idx=order.index(pos)
    sid=uid(f"2-5-{idx+2}-1",tag)
    assert rows[idx].identity==sid
    fields=[*QUERY,"기본간격","int","25","--write","set","--site-id",sid,*DEST]
    dest=folder/"change.ons";image=folder/"change.obc"
    args=[src,rev,dest,*fields]
    stamp=invoke("edit-members",*args)
    proof=json.loads(invoke("verify-members",*args))
    assert proof=={"verified":True,"revision":stamp,"count":1}
    invoke("build",dest,image);invoke("check",image)
    assert json.loads(invoke("run",image))==expected(pos)
    events.insert(1,{"reviewed":sid,"revision":rev,"scope":"statement","value":25})
    return {"events":events,"images":[digest(dest),digest(image)],"choice":idx,"calls":calls,
            "tokens":counts(wire(events)),"query":counts(wire(events[0])),"edit":counts(wire(events[2]["args"])),
            "ms":round(sum(x["ms"] for x in calls),3),"peak":max(x["peakWorkingSet"] for x in calls)}

def main():
    counts=Counts()
    report={"toolSha256":{k:digest(STAGE/k) for k in FILES},"prior":digest(PRIOR),"cases":{},"modelCalls":0}
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d);old=previous(work)
        for n in SIZES:
            sub=work/str(n);sub.mkdir()
            src,tag,order,text=fixture(sub,n)
            data={"sha256":digest(src),"revision":revision(src),"raw":counts(src.read_text(encoding="utf8")),
                  "explicit":counts(text),"order":order}
            for j in range(6):
                rows={mode:one(sub/(mode+str(j)),src,tag,order,mode,old,j%3,counts)
                      for mode in (MODES if j%2==0 else MODES[::-1])}
                assert rows["writes"]["images"]==rows["branches"]["images"]
                if j>=3:
                    for mode,row in rows.items():
                        assert row["events"]==data[str(j-3)][mode]["events"]
                data[str(j)]=rows
            data["medians"]={m:{k:median(data[str(i)][m][k] for i in range(6)) for k in ("ms","peak")} for m in MODES}
            assert data["sha256"]==digest(src)
            report["cases"][str(n)]=data
            print(n,data["medians"],flush=True)
        repeat=work/"대조97.omni"
        repeat.write_bytes("".join(f"{i} function f{i}\n{i}-1 input a type:option<integer>\n{i}-2 output integer\n"
            f"{i}-3 대조 값:a\n{i}-3-1 경우 패턴:있음(x)\n{i}-3-1-1 반환 x\n{i}-3-2 경우 패턴:없음\n{i}-3-2-1 반환 0\n"
            for i in range(1,98)).encode())
        report["builds"]=compare_builds(work,old,EXAMPLE,[repeat])
    (OUT/"cost.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
