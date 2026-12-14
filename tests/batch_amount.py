"""Off-score cross-check. Re-run identical submitted plans, without resampling."""
import sys,json
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
from cost_approval import OLD,cmd
from test_row_stream import table
from source_fixture import pin
import trial_amount as t
from test_amount import probe,PACKAGE

SOURCE=t.ROOT/"src/tools/제안대조표.omni"
FILES=[*t.MODULES,SOURCE]
PKG=t.OUT/"제안대조표.ons"
IMAGE=t.OUT/"제안대조표.obc"
HEADER=["순번","원문","현재","제안"]

def build(home):
    inputs=[]
    for i,file in enumerate(FILES):
        p=home/file.name
        p.write_bytes(pin(file.read_text("utf8"),"omnis-amount-read",i,not i).encode())
        inputs.append(p)
    before,after=home/"old",home/"new"
    for folder,exe in [(before,OLD),(after,t.BIN)]:
        folder.mkdir()
        cmd(exe,"pack",folder/PKG.name,*inputs)
        cmd(exe,"build",folder/PKG.name,folder/IMAGE.name)
    for artifact in PKG,IMAGE:
        assert t.digest(before/artifact.name)==t.digest(after/artifact.name)
    original=t.read(PACKAGE)
    extended=t.read(after/PKG.name)
    assert original["packageId"]==extended["packageId"] and original["revision"]!=extended["revision"]
    nodes={x["id"]:x for x in extended["nodes"]}
    assert len(nodes)==len(extended["nodes"])
    assert all(nodes[x["id"]]==x for x in original["nodes"])
    return after,dict(previous=len(original["nodes"]),current=len(nodes),image=t.digest(after/IMAGE.name),
                      package=t.digest(after/PKG.name),host=t.digest(t.BIN),other=t.digest(OLD))

def audit(file,image,expected,tool=t.BIN,error=None):
    raw=cmd(tool,"fold-rows",image,"대조시작","대조누적","대조완료","--read-file",file,
        "--arg",str(expected),"--require-ok",fail=error is not None)
    result=json.loads(raw)
    root=result["root"]
    assert result["format"]=="omnis-fold-rows/1" and root["type"]=="result<검사중,표오류>"
    fields=root["payload"]["fields"]
    if error:
        assert root["tag"]=="err"
        why,number,col=error
        assert fields["이유"]["value"]==why and fields["행번호"]["value"]==str(number) and fields["열번호"]["value"]==str(col)
        return list(error)
    assert result["phase"]=="finish" and root["tag"]=="ok"
    assert result["rows"]==expected and result["bytesConsumed"]==file.stat().st_size
    def scalar(f):
        if f.get("tag")=="none":return None
        return int(f.get("payload",f)["value"])
    return {k:scalar(f) for k,f in fields.items()}

def controls(home,image):
    file=home/"특수 사례.csv"
    n=10**56
    originals=[
        [1,"운임을 9,850원에서 9,490원으로 내려 줘.",9850,9490],
        [2,'참고 "배송비",\n9,850원일 때만 9,490원으로 내려 줘.',9870,9490],
        [3,"얼마면 될까?",11,12],
        [4,"0원으로 낮춰 줘.",9,0],
        [5,"금액을 9,850원에서 9,490원으로 내려 줘.",9850,9491],
        [6,"12원으로 내려 줘.",9,12],
        [7,f"물품 하나당 {n}원에서 {n+1}원으로 올려 줘.",n,n+1]]
    file.write_bytes(table([HEADER,*originals]))
    result=audit(file,image,len(originals))
    assert result==dict(예정=7,읽은수=7,일치수=3,불일치수=3,해석보류수=1,첫불일치=2,첫보류=3)
    assert audit(file,image,7,OLD)==result
    raw=cmd(t.BIN,"run",image,"금액검토","--arg",json.dumps(originals[1][1],ensure_ascii=False),
            "--arg","9870","--arg","9490")
    assert "기존값다름: 참" in raw and "목표값다름: 거짓" in raw
    cases=[
        (HEADER[::-1],originals,7,("E_HEADER",0,0)),
        (HEADER,originals[1:],7,("E_SEQUENCE",1,1)),
        (HEADER,originals[:2]+originals[1:],8,("E_SEQUENCE",3,1)),
        (HEADER,originals[:-1],7,("E_MISSING",7,0)),
        (HEADER,originals,6,("E_SEQUENCE",7,1)),
        (HEADER,[[1,"",0,1]],1,("E_EMPTY",1,2)),
        (HEADER,[[1,"단가",0,""]],1,("E_INTEGER",1,4)),
        (HEADER,[[1,"단가","2.1",9]],1,("E_INTEGER",1,3))]
    checks=[]
    for header,rows,count,error in cases:
        file.write_bytes(table([header,*rows]))
        checks.append(audit(file,image,count,error=error))
    return dict(example=result,rejected=checks,typed=raw)

def compare(home,image,trial,number,record):
    # Save receipts from the baseline alone. The treatment arm cannot
    # return a proposal here that was blocked by the new filter.
    rows=trial.lines(trial.LOG)
    assert len(rows)==128
    cases=trial.read(trial.SUITE)["cases"]
    data=[]
    csv=[HEADER]
    for row in rows:
        if row["arm"]!="focus" or not row["verdict"]["saved"]:continue
        j=len(data)+1
        final=row["turns"][-1]
        change=final["result"]["change"]
        i=row["project"]
        q=cases[i]["steps"][0]["request"]
        old,new=int(change["old"]),int(change["new"])
        assert final["action"]["old"]==old and final["action"]["new"]==new
        info=probe(q,old,new)
        status="pass" if not info["code"] else "unreadable" if info["code"]==8 else "mismatch"
        csv.append([j,q,old,new])
        data.append(dict(row=j,case=i+1,seed=row["seed"],group=row["group"],prior=old,proposal=new,
                    originallyCorrect=row["verdict"]["complete"],status=status,details=info))
    path=home/f"기존제안{number}.csv"
    path.write_bytes(table(csv))
    destination=t.OUT/path.name
    if record and not destination.exists():destination.write_bytes(path.read_bytes())
    if destination.exists():assert t.digest(path)==t.digest(destination)
    totals=audit(path,image,len(data))
    assert totals==audit(path,image,len(data),OLD)
    def first(status):
        return next((v["row"] for v in data if v["status"]==status),None)
    count=Counter(r["status"] for r in data)
    assert totals==dict(예정=len(data),읽은수=len(data),일치수=count["pass"],불일치수=count["mismatch"],
        해석보류수=count["unreadable"],첫불일치=first("mismatch"),첫보류=first("unreadable"))
    byOutcome={}
    for label,expected in [("valid",True),("wrong",False)]:
        part=[r for r in data if r["originallyCorrect"]==expected]
        byOutcome[label]={k:sum(r["status"]==k for r in part) for k in ("pass","mismatch","unreadable")}
    return dict(csv=t.digest(path),log=t.digest(trial.LOG),groups=byOutcome,totals=totals,items=data)

def check(record=False,develop=False):
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="제안 감사 ") as tmp:
        home=Path(tmp)
        folder,info=build(home)
        img=folder/IMAGE.name
        control=controls(home,img)
        prior=compare(home,img,t.last,134,record)
        if develop:return dict(build=info,controls=control,prior=prior)
        current=compare(home,img,t,135,record)
        for p in PKG,IMAGE:
            if record and not p.exists():p.write_bytes((folder/p.name).read_bytes())
            assert t.digest(p)==t.digest(folder/p.name)
        return dict(modelCalls=0,postHoc=True,source=t.digest(SOURCE),build=info,controls=control,
                    prior=prior,current=current)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    dev="--dev" in sys.argv
    record="--record" in sys.argv
    assert not (dev and record)
    data=check(record,dev)
    if not dev:
        path=t.OUT/"comparison.json"
        if record and not path.exists():t.seal(path,data)
        assert data==t.read(path)
    print("PASS",data["build"],data["controls"]["example"],data["prior"]["groups"])
    if not dev:print(data["current"]["groups"])
