"""Compare the prior compiler, the Omnis contract, and the independent seed."""
import shifts_release as rel
from test_build_routes import (ROOT,LAST,TOOL,STAGE,FILES,MAIN,GIVE,EXE,ok,execute,packed,check_one,parsed,
                              prev,source,entry,simple,start,BAD,walk,cases,custom,additions,read,save,tools,
                              digest,Path,json,tempfile,combine)
from test_build_isolation import examples,labels,expensive
from shifts_release import OUT,FRESH,STRESS,PRIOR
from review_isolation import identity

def historical(w,old):
    ref=rel.prior("transfer")["programs"]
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
    prev_rows=rel.prior("transfer")["fixed"]
    rows={}
    for k,(src,want,run) in examples().items():
        baseline=prev_rows[k];same=k in ("depth","depthReturn")
        if not same:want=labels(prev_rows[k]["flow"])
        p=packed(w,k,src)
        row=check_one(w,p,k,old,want,run=run)
        assert row["source"]==baseline["source"] and row["before"]==baseline["flow"],k
        if run:assert row["capture"]==baseline["capture"]
        v=row["flow"]
        if same:assert v==row["before"]
        else:
            assert v["scanComplete"] and v["copyRounds"]>=128**2
            assert projected(v)==projected(prev_rows[k]["flow"])
            for site in row["before"]["sites"]:
                if site["status"]!="review":assert projected(v)[identity(site)]==site["status"]
        rows[k]=row
    return rows

def safety(w,old):
    prior=rel.prior("transfer")
    recovered={};rows={}
    for k,(src,want,run) in examples().items():
        if k in ("depth","depthReturn"):continue
        key="slow"+k
        d=w/key;d.mkdir()
        src=src.replace("const local value:1","const local value:1+0")
        input_file=packed(d,k,src)
        row=check_one(w,input_file,key,old,labels(prior["fixed"][k]["flow"]),run=run)
        assert row["before"]==prior["fallback"][k]["flow"] and row["source"]==prior["fallback"][k]["source"]
        assert row["flow"]["integerRounds"]>=128**2 and row["flow"]["scanComplete"]
        # +0 changes the instruction offset of later sites. Verify against
        # the same bytecode for pc, and the equivalent original for intent.
        def semantic(f):
            return [(s["start"]["id"],s["operation"],s["target"]["id"],s["status"]) for s in f["sites"]]
        assert semantic(row["flow"])==semantic(prior["fixed"][k]["flow"]),k
        assert set(projected(row["flow"]))==set(projected(row["before"])),k
        if run:assert row["capture"]==prior["fallback"][k]["capture"]
        if row["rejected"] and not row["before"]["counts"]["drop"]:
            dest=d/"keep.obc"
            ok(old,"build",input_file,dest,"--reject-dropped")
            stamp=digest(dest)
            r=execute(TOOL,"build",input_file,dest,"--reject-dropped")
            assert r.returncode==2 and not r.stdout and b"E_TASK_DROPPED" in r.stderr and digest(dest)==stamp
        recovered[k]=row
        key="multiply"+k
        d=w/key;d.mkdir()
        src=src.replace("const local value:1+0","const local value:1*1")
        row=check_one(w,packed(d,k,src),key,old,want,run=run)
        assert not row["flow"]["scanComplete"] and row["flow"]==row["before"]
        assert "copyRounds" not in row["flow"]
        rows[k]=row
    return recovered,rows

def main():
    rel.setup()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as f:
        w=Path(f);old=rel.previous(w)
        rows=historical(w,old)
        print("PASS 103 old cases",flush=True)
        fixed=rerun(w,old);recovered,fallback=safety(w,old)
        table=prev.matrix(w,old);earlier=prev.previous(w)
        save("shifts",dict(toolSha256=tools(),prior=digest(PRIOR),fresh=digest(FRESH),stress=digest(STRESS),
                             programs=rows,fixed=fixed,recovered=recovered,fallback=fallback,matrix=table,invalid=prev.invalid(w,earlier)))
        print("PASS",len(fixed),"partial scans",len(fallback),"fallbacks")
if __name__=="__main__":main()
