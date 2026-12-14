"""Independent log recount plus real opposite-side and changed-scope controls."""
from trial_successor import *
from projects_successor import lib
def opposite(w):
    i=0
    c=read(PROJECTS)["projects"][i]
    first=read(SUITE)["cases"][i]["steps"][0]
    p=BASE/str(i)
    before=signature(p)
    q=first["request"].replace("순항","회항")
    review=runedit(p,q)
    dest=w/"wrong"
    saved=runedit(p,q,dest,review["key"])
    def execute(*args):
        return call(*map(str,args),exe=prev.EXE)
    def grade(name,job):
        stage=w/name;stage.mkdir()
        return oracle(p,dest,c,stage,[saved["review"]],[job],lib,execute)
    result=grade("both",first)
    assert not result["scope"] and not result["behavior"] and not result["complete"]
    sums=lambda vals:[x+y for x,y in zip(vals[:7],vals[7:],strict=True)]
    assert sums(result["observed"])==sums(result["target"])
    assert grade("right",dict(first,side=1))["complete"]
    assert signature(p)==before
    return dict(built=True,totals=sums(result["observed"]),scope=result["scope"],complete=result["complete"])

def recount():
    trial=audit()
    assert trial==read(OUT/"trial.json")
    projects=read(PROJECTS)["projects"]
    cases=read(SUITE)["cases"]
    records=[json.loads(s) for s in LOG.read_text("utf8").splitlines()]
    # Reconstruct task outcomes without consulting the recorded complete bit.
    seen={}
    comparison={}
    for r in records:
        i,k,a=r["project"],r["step"],r["arm"]
        c=projects[i]
        job=cases[i]["steps"][k-1]
        if r["status"]=="error":raise AssertionError(r["reason"])
        if r["saved"]:
            info=r["review"]
            change,=info["plan"]["changes"]
            assert info["behavior"]=="goals" and info["checksPassed"]
            side=job["side"]
            assert change["alias"]==c["names"][side] and change["function"]==c["func"]
            assert (change["old"],change["new"])==(str(job["old"]),str(job["new"]))
            assert r["basis"][:3].count(job["index"]+1)>=1
            assert r["files"]["program.obc"]==info["plan"]["imageSha256"]
            assert r["files"]["omnis.lock"]==info["plan"]["nextLockSha256"]
            assert r["files"]["program.omni"]==c["files"]["program.omni"]
            assert all(r["files"][("app" if t["package"]=="app" else t["package"])+".units"]==t["after"] for t in info["tables"])
            expect=[]
            for j in range(2):
                for x,y in INPUTS:
                    v=c["amount"]*(x*y+x+y+1+int(c["shared"]))
                    for op in cases[i]["steps"][:k]:
                        if op["side"]==j:
                            v+=(op["new"]-op["old"])*[1,x,y,x*y][op["index"]]
                    expect.append(v)
            assert r["observed"]==expect and r["complete"]
            if (i,k) in seen:assert seen[i,k]==r["files"]
            seen[i,k]=r["files"]
        elif r["group"]=="ask":
            assert r["answered"] and r["reason"]==job["question"]
        else:assert not r["complete"]
    rows=[r for r in records if r["group"]=="open"]
    shared=set.intersection(*[{(r["project"],r["step"]) for r in rows if r["arm"]==a and r["saved"]}for a in ARMS])
    for name,predicate in (("same",lambda r:(r["project"],r["step"]) in shared),
                           ("oldUnits",lambda r:projects[r["project"]]["unit"] in ("원","점")),
                           ("newUnits",lambda r:projects[r["project"]]["unit"] not in ("원","점"))):
        comparison[name]={}
        for arm in ARMS:
            part=[r for r in rows if r["arm"]==arm and predicate(r)]
            comparison[name][arm]=dict(tasks=len(part),saved=sum(r["saved"] for r in part),
                calls=sum(len(r["calls"])for r in part),ms=round(sum(r["ms"]for r in part),3))
    return dict(episodes=len(records),saved=sum(r["saved"]for r in records),comparison=comparison,
        phases={a:dict(Counter(phase for r in rows if r["arm"]==a for phase,cmd in r["calls"]))for a in ARMS})
def check():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        return dict(recount(),control=opposite(Path(d)))
if __name__=="__main__":
    assert __debug__
    data=check()
    driver.sealed(OUT/"audit.json",data)
    print(data)
