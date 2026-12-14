"""Task analysis demand. Compare old and new compilers, VM events and independent answers."""
import demand_release as rel
rel.setup()
import test_build_reread as archive
from test_build_reread import (ROOT,TOOL,FRESH,STRESS,STAGE,OUT,EXE,FILES,RULE,ok,execute,tools,read,save,
    digest,Path,json,tempfile,check_one,packed,labels,actual,mutations,concrete,cases,transitions,
    saturated,main_fn,branch,single,start,VALUES,product)
from demand_release import PRIOR

def check_history(groups):
    before=rel.prior("reread")["groups"]
    assert groups.keys()==before.keys()
    for group,rows in groups.items():
        assert rows.keys()==before[group].keys()
        for tag,row in rows.items():
            last=before[group][tag]
            assert {k:v for k,v in row.items() if k!="flow"}=={k:v for k,v in last.items() if k!="flow"},tag
            def without_counts(d):
                return {k:v for k,v in d.items() if k not in ("scanStates","states","truthSplits","mergedReads")}
            def decisions(flow):
                return {**without_counts(flow),"sites":[without_counts(s) for s in flow["sites"]]}
            assert decisions(row["flow"])==decisions(last["flow"]),tag
            if group=="stress":assert row["flow"]["scanStates"]<last["flow"]["scanStates"]

def history(w):
    old=archive.rel.previous(w)
    groups={}
    for title,fn in (("matrix",cases),("transitions",transitions)):
        d=w/title;d.mkdir()
        rows=groups[title]=concrete(d,old,fn())
        print("PASS",title,len(rows),sum(len(x["runs"]) for x in rows.values()),flush=True)
    stress={}
    for n in (3,7,9):
        tag=f"wide{n}"
        p=packed(w,tag,saturated(n))
        r=check_one(w,p,tag,old,["mixed"],run=False)
        f=r["flow"]
        assert f["scanComplete"] and not f.get("truthSplits") and not f.get("mergedReads")
        rows=[actual(w/(tag+".obc"),old,f,seq) for seq in [(0,)*n,(1,)*n,(1,)+(0,)*(n-1),(0,)+(1,)*(n-1)]]
        assert [v["reads"] for v in rows]==[[1],[1],[0],[0]]
        stress[tag]={**r,"runs":rows}
    groups["stress"]=stress
    # Check reasoning inside a guard when the right operand truly fails.
    tag="divide";code=single("(flag and (not flag)) or ((1%0)=1)")
    p=packed(w,tag,code)
    r=check_one(w,p,tag,old,["review"],run=False)
    assert not r["flow"]["scanComplete"] and r["flow"]["sites"][0]["reason"]=="zero-divisor"
    for tool in (old,TOOL,FRESH,STRESS):
        for v in ("true","false"):
            result=execute(tool,"run",w/(tag+".obc"),"main","--arg",v)
            assert result.returncode and b"E_ZERO_DIVIDE" in result.stderr
    groups["fault"]={tag:r}
    check_history(groups)
    return dict(toolSha256=tools(),prior=digest(archive.PRIOR),fresh=digest(FRESH),stress=digest(STRESS),
                groups=groups,rule=digest(RULE),mutations=mutations(w,old))


if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:save("reread",history(Path(folder)))
