"""Compare the prior compiler, the Omnis contract, and the independent seed."""
import transfer_release as rel
from test_build_routes import (ROOT,LAST,TOOL,STAGE,FILES,MAIN,GIVE,EXE,ok,execute,packed,check_one,parsed,
                              prev,source,entry,simple,start,BAD,walk,cases,custom,additions,read,save,tools,
                              digest,Path,json,tempfile,combine)
from test_build_isolation import examples,labels,expensive
from transfer_release import OUT,FRESH,STRESS,PRIOR
from review_isolation import identity

def historical(w,old):
    ref=rel.prior("routes")["programs"]
    text={**cases(),**{k:src for k,(src,want) in {**custom(),**additions()}.items()}}
    rows={}
    for key,last in ref.items():
        flags=[];start_at=None
        if key=="linked":
            p=MAIN;flags=["--lock",LAST/"audit/작업.lock","--library",LAST/"audit/작업분기.ons"]
        elif key=="alternate":p=GIVE;start_at="접수"
        else:p=packed(w,key,text[key])
        want=["wait"] if key=="bound" else labels(last["flow"])
        row=check_one(w,p,key,old,want,flags=flags,start=start_at,run="actual" in last or key=="bound")
        assert row["before"]==last["flow"] and row["source"]==last["source"],key
        if "actual" in last:assert row["capture"]==last["capture"],key
        if key=="bound":
            assert row["flow"]["scanComplete"] and row["flow"]["copyRounds"]==128**2
            assert row["actual"][0]["readTickets"]==1
        rows[key]=row
    assert len(rows)==103
    return rows

def projected(f):return {identity(s):s["status"] for s in f["sites"]}

def rerun(w,old):
    prev_rows=rel.prior("isolation")["programs"]
    analogs=rel.prior("paired-limits")["pairs"]
    rows={}
    for k,(src,want,run) in examples().items():
        baseline=prev_rows[k];same=k in ("depth","depthReturn")
        if not same:want=labels(analogs[k]["complete"])
        p=packed(w,k,src)
        row=check_one(w,p,k,old,want,run=run)
        assert row["source"]==baseline["source"] and row["before"]==baseline["flow"],k
        if run:assert row["capture"]==baseline["capture"]
        v=row["flow"]
        if same:assert v==row["before"]
        else:
            assert v["scanComplete"] and v["copyRounds"]>=128**2
            assert projected(v)==projected(analogs[k]["complete"])
            for site in row["before"]["sites"]:
                if site["status"]!="review":assert projected(v)[identity(site)]==site["status"]
            if row["rejected"] and not baseline["rejected"]:
                dest=w/(k+"-saved.obc")
                ok(old,"build",p,dest,"--reject-dropped")
                stamp=digest(dest)
                r=execute(TOOL,"build",p,dest,"--reject-dropped")
                assert r.returncode==2 and not r.stdout and b"E_TASK_DROPPED" in r.stderr and digest(dest)==stamp
        rows[k]=row
    return rows

def safety(w,old):
    # A non-copy expression deliberately prevents the summary. Re-run all
    # earlier saturation expectations to preserve isolation at the limit.
    rows={}
    for k,(src,want,run) in examples().items():
        if k in ("depth","depthReturn"):continue
        key="slow"+k
        d=w/key;d.mkdir()
        src=src.replace("const local value:1","const local value:1+0")
        row=check_one(w,packed(d,k,src),key,old,want,run=run)
        assert not row["flow"]["scanComplete"] and row["flow"]==row["before"]
        assert "copyRounds" not in row["flow"]
        rows[k]=row
    return rows

def main():
    rel.setup()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as f:
        w=Path(f);old=rel.previous(w)
        rows=historical(w,old)
        print("PASS 103 old cases",flush=True)
        fixed=rerun(w,old);fallback=safety(w,old)
        table=prev.matrix(w,old);earlier=prev.previous(w)
        save("transfer",dict(toolSha256=tools(),prior=digest(PRIOR),fresh=digest(FRESH),stress=digest(STRESS),
                             programs=rows,fixed=fixed,fallback=fallback,matrix=table,invalid=prev.invalid(w,earlier)))
        print("PASS",len(fixed),"partial scans",len(fallback),"fallbacks")
if __name__=="__main__":main()
