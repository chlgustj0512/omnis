"""After scoring only. Infer effective edits using new observations, without handing the
intended side, location or rule to the Omnis classifier. Cross-check against cases afterwards."""
from pathlib import Path
from unittest.mock import patch
import sys
import tempfile
import check_batch
import recheck_phrases as rebuild
from projects_qualifier import lib
from trial_qualifier import BASE, ROOT, LOCK, LOG, PROJECTS, SUITE, BUILD, OUT, SRC, run, read, driver, digest, lines

SOURCE=SRC/"변화판별.omni"
IMAGE=BUILD/"변화판별.obc"
DEST=OUT/"reverse.json"
POINTS=[(0,1),(1,0),(2,0),(0,3),(2,3),(2,5),(5,3),(7,13),(10**28+3,11)]
LABELS=["고정","첫째 수량","둘째 수량","곱"]
SIDES=["첫째 사용처","둘째 사용처"]


def infer(rows,delta):
    return check_batch.invoke("run",IMAGE,"실측::변화판별","--arg",run.wire(rows),
                              "--arg",str(delta),exe=run.EXE).strip()


def controls():
    cases=[([],10,"판별 불가"),([[1,1,1,3,5,5]],2,"판별 불가"),
           ([[1,2,10,12,30,32]],2,"일치 없음"),([[1,1,30]],2,"행 길이 오류"),
           ([[2,3,1,2,3,4]],0,"판별 불가"),([[2,3,1,5,3,3],[2,5,1,11,3,3]],2,"일치 없음")]
    for k in range(4):
        for side in range(2):
            delta=13 if side else -19
            rows=[]
            for x,y in POINTS:
                effect=delta*[1,x,y,x*y][k]
                rows.append([x,y,20,20+(0 if side else effect),30,30+(effect if side else 0)])
            cases.append((rows,delta,SIDES[side]+" · "+LABELS[k]))
    for row,delta,expected in cases:
        assert infer(row,delta)==expected,expected
    return len(cases)


def report():
    contents=lines(LOG)
    assert len(contents)==36
    projects=read(PROJECTS)["projects"]
    cache={}
    checks=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        source=Path(d)/"test.obc"
        check_batch.invoke("build",SOURCE,source,exe=run.EXE)
        assert digest(source)==digest(IMAGE)
    count=controls()
    for r in contents:
        if not r["saved"]:
            continue
        i=r["project"]
        c=projects[i]
        image_hash=r["files"]["program.obc"]
        if image_hash not in cache:
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                w=Path(d)
                params=run.anchor.core.flags(BASE/str(i))
                before=w/"original.obc"
                check_batch.invoke("build",params[0],before,*params[1:],exe=run.EXE)
                with patch.multiple(rebuild,BASE=BASE,lib=lib):
                    after=rebuild.rebuild(c,r,w)
                assert digest(after)==image_hash
                samples=[("앱::"+name,list(map(str,pt))) for pt in POINTS for name in c["roles"]]
                a,b=[[int(z["value"]) for z in check_batch.many(f,samples,exe=run.EXE)] for f in (before,after)]
                values=[[x,y,a[j*2],b[j*2],a[j*2+1],b[j*2+1]] for j,(x,y) in enumerate(POINTS)]
                cache[image_hash]=dict(image=image_hash,original=digest(before),rows=values,project=i)
        row=cache[image_hash]
        assert row["project"]==i
        change,=r["review"]["plan"]["changes"]
        diff=int(change["new"])-int(change["old"])
        result=infer(row["rows"],diff)
        job,=read(SUITE)["cases"][i]["steps"]
        assert diff==job["new"]-job["old"]
        assert result==SIDES[job["side"]]+" · "+LABELS[job["index"]]
        checks.append(dict(identity=r["identity"],result=result,delta=diff,image=image_hash))
    return dict(format="omnis-observed-delta/1",protocol=digest(LOCK),log=digest(LOG),source=digest(SOURCE),
                machine=digest(IMAGE),points=[list(p) for p in POINTS],controls=count,checks=checks,artifacts=list(cache.values()),
                programRuns=len(cache)*len(POINTS)*4)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=report()
    if "--record" in sys.argv:
        driver.sealed(DEST,data)
    assert data==read(DEST)
    print(len(data["checks"]),data["controls"],data["programRuns"])
