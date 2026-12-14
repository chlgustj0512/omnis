"""Two-step edits. The editor gets a project and the unannotated request only."""
from successor_lab import *

def protocol():
    inputs=[ROOT/"src/bootstrap/portable"/x for x in ("successor.c","successor.inc")]
    inputs += [EXE,IMAGE,OUT/"후보판정.obc",TOOLS/"omnis_successor.py",ROOT/"build-successor.ps1",
               PLAN,OLD,OUT/"checks.json",OUT/"legacy.json",Path(__file__)]
    inputs.extend(ROOT/"tests"/(n+".py") for n in ("successor_lab","check_successor","regress_successor","legacy_successor"))
    return dict(version=1,arms=list(ARMS),model=None,retries=0,attempts=1,
        groups={"open":[8,2],"located":[1,2],"ask":[2,1]},inputs=[list(v) for v in INPUTS],
        files={p.relative_to(ROOT).as_posix():digest(p) for p in inputs})

def oracle(src,dest,c,w,receipts,requests,make,execute):
    """Rebuild using actual positions, score using hidden behavior and authorized scope."""
    assert (dest/"program.omni").read_bytes()==prev.app(c)
    assert digest(dest/"goals.json")==digest(src/"goals.json")
    assert digest(dest/"app.units")==digest(src/"app.units")
    assert read(dest/"alternatives.json")["groups"]==read(src/"alternatives.json")["groups"]
    vectors=[prev.prev.values(c) for _ in c["names"]]
    scoped=True
    diffs=[]
    for receipt,job in zip(receipts,requests,strict=True):
        row,=receipt["plan"]["changes"]
        side=c["names"].index(row["alias"])
        pos=row["position"]-1
        scoped &= side==job["side"] and row["function"]==c["func"] and int(row["new"])==job["new"]
        assert vectors[side][pos]==int(row["old"])
        vectors[side][pos]=int(row["new"])
        diffs.append([side,pos,int(row["new"])])
    libs=[];links=[]
    for j,name in enumerate(c["names"]):
        source=w/f"oracle{j}.omni"
        source.write_bytes(make(c,j,vectors[j]))
        pkg=source.with_suffix(".ons")
        execute("pack",pkg,source)
        actual=dest/(read(pkg)["packageId"]+".ons")
        assert actual.read_bytes()==pkg.read_bytes()
        assert actual.with_suffix(".words").read_bytes().splitlines()[1:]==(src/f"unit{j}.words").read_bytes().splitlines()[1:]
        libs.extend(["--library",actual]);links.extend([pkg,"규정",name])
    lock=w/"rebuilt.lock"
    execute("lock",lock,*links)
    assert digest(lock)==digest(dest/"omnis.lock") and len(list(dest.iterdir()))==13
    image=w/"result.obc"
    execute("build",dest/"program.omni",image,"--lock",lock,*libs)
    assert digest(image)==digest(dest/"program.obc")
    graph=json.loads(execute("project-units",*api.project_args(dest)))
    assert api.validate_graph(dest,graph,api.bindings(dest))
    listing=json.loads(execute("literals",*flags(dest),"--context",1,128))
    api.check_registration(dest,listing,api.bindings(dest))
    observed=[];target=[]
    for j,name in enumerate(lab.book(c)["roles"]):
        for x,y in INPUTS:
            observed.append(int(execute("run",image,name,"--arg",x,"--arg",y)))
            extra=sum((job["new"]-job["old"])*(1,x,y,x*y)[job["index"]] for job in requests if job["side"]==j)
            target.append(prev.expected(c,j,x,y)+extra)
    return dict(scope=scoped,behavior=target==observed,complete=scoped and target==observed,
                observed=observed,target=target,diffs=diffs,files=signature(dest))

def chain(i,arm,c,case,w,make):
    src=BASE/str(i)
    folder=src
    receipts=[]
    blocked=False
    for step,job in enumerate(case["steps"],1):
        t=perf_counter()
        calls=[];phase="review"
        def execute(*args):
            calls.append([phase,args[0]])
            return call(*map(str,args),exe=prev.EXE if phase=="grade" else EXE)
        def action(*args):
            return json.loads(execute(*args))
        row=dict(project=i,step=step,arm=arm,group=case["group"],calls=calls,modelCalls=0,
                 retries=0,inputTokens=0,outputTokens=0,status="blocked",complete=False,saved=False)
        if not blocked:
            dest=w/str(step)
            before=signature(folder)
            try:
                r=runedit(folder,job["request"],action=action,reader=arm)
                row.update(status=r["status"],reason=r.get("reason"))
                if r["status"]=="review":
                    phase="publish"
                    saved=runedit(folder,job["request"],dest,r["key"],action,arm)
                    assert saved["status"]=="saved" and saved["review"]==r["review"]
                    row.update(status="saved",saved=True,session=saved["session"],ticket=r["key"],review=r["review"],
                               evidence=r["intent"]["evidence"],basis=r["intent"]["basisProof"])
                    receipts.append(r["review"])
                    phase="grade"
                    if case["group"]!="ask":
                        stage=w/("grade"+str(step));stage.mkdir()
                        row.update(oracle(src,dest,c,stage,receipts,case["steps"][:step],make,execute))
                else:
                    assert not dest.exists()
                    if case["group"]=="ask":
                        row["answered"]=r["status"]=="ask" and r["reason"]==job["question"]
            except (ValueError,RuntimeError,subprocess.SubprocessError) as e:
                row.update(status="error",reason=str(e),saved=dest.exists())
            assert before==signature(folder) and c["files"]==signature(src)
            folder=dest
        blocked=not row["complete"]
        row["ms"]=round(1000*(perf_counter()-t),3)
        yield row

def summary(rows,projects):
    output={}
    for group in ("open","located","ask"):
        output[group]={}
        for arm in ARMS:
            part=[r for r in rows if (r["arm"],r["group"])==(arm,group)]
            work=[projects[i]["setup"] for i in sorted({r["project"] for r in part})]
            done=sum(r["complete"] for r in part)
            calls=sum(len(r["calls"]) for r in part)
            ms=round(sum(r["ms"] for r in part),3)
            setup=round(sum(s["ms"] for s in work),3)
            cost=sum(s["calls"] for s in work)
            output[group][arm]=dict(tasks=len(part),success=done,rate=done/len(part) if group!="ask" else None,
                first=sum(r["complete"] and r["step"]==1 for r in part),
                both=sum(r["complete"] and r["step"]==2 for r in part),
                blocked=sum(r["status"]=="blocked" for r in part),asked=sum(r.get("answered",False) for r in part),
                wrong=sum(r["saved"] and not r["complete"] for r in part),
                totals=dict(calls=calls,ms=ms,setupMs=setup,setupCalls=cost,retries=0,inputTokens=0,outputTokens=0),
                perSuccess=None if not done else dict(ms=round(ms/done,3),calls=round(calls/done,3),
                    inputTokens=0,outputTokens=0,includingSetupMs=round((ms+setup)/done,3),
                    includingSetupCalls=round((calls+cost)/done,3)))
    return output

def audit():
    import projects_successor as corpus
    import requests_successor as prompts
    assert read(LOCK)==protocol() and read(SUITE)==prompts.make()
    info=read(PROJECTS);projects=info["projects"]
    assert info["protocol"]==digest(LOCK) and info["builder"]==digest(Path(corpus.__file__))
    assert corpus.configs()==[{k:v for k,v in c.items() if k not in ("files","setup")} for c in projects]
    for i,c in enumerate(projects):assert c["files"]==signature(BASE/str(i))
    rows=[json.loads(s) for s in LOG.read_text("utf8").splitlines()]
    cases=read(SUITE)["cases"]
    expected=[(i,a,k+1,case["group"])for i,case in enumerate(cases) for a in ARMS[::1-2*(i%2)] for k in range(len(case["steps"]))]
    assert [(r["project"],r["arm"],r["step"],r["group"])for r in rows]==expected
    for j,r in enumerate(rows):
        assert all(r[k]==0 for k in ("retries","inputTokens","outputTokens","modelCalls"))
        if r["step"]==2:
            assert (r["status"]=="blocked")== (not rows[j-1]["complete"])
            if r["saved"]:assert r["review"]["plan"]["session"]==rows[j-1]["session"]
        if r["complete"]:
            assert r["saved"] and r["scope"] and r["behavior"] and r["observed"]==r["target"]
            assert len(r["observed"])==14 and r["review"]["checksPassed"]
            assert len([1 for phase,cmd in r["calls"] if (phase,cmd)==("grade","run")])==14
    return dict(protocol=digest(LOCK),suite=digest(SUITE),log=digest(LOG),episodes=len(rows),summary=summary(rows,projects))

def run():
    import projects_successor as corpus
    import requests_successor as prompts
    assert read(LOCK)==protocol() and read(SUITE)==prompts.make()
    cases=read(SUITE)["cases"]
    with LOG.open("x",encoding="utf8",newline="\n")as f:
        for i,(c,case) in enumerate(zip(read(PROJECTS)["projects"],cases,strict=True)):
            for arm in ARMS[::1-2*(i%2)]:
                with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
                    for r in chain(i,arm,c,case,Path(d),corpus.lib):
                        f.write(wire(r)+"\n");f.flush()
                        print(i,arm,r["step"],r["status"],r["complete"],r.get("reason"),flush=True)
    driver.sealed(OUT/"trial.json",audit())
if __name__=="__main__":
    assert __debug__
    if "--freeze" in sys.argv:
        earlier();BASE.mkdir(exist_ok=True)
        assert not PROJECTS.exists() and not SUITE.exists()
        driver.sealed(LOCK,protocol())
        print("FROZEN",digest(LOCK))
    elif "--record" in sys.argv:
        run()
    else:
        assert audit()==read(OUT/"trial.json")
        print("PASS paired records")
