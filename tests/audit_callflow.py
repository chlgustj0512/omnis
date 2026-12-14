"""Independently check canonical positions, every probe and raw cost totals."""
from run_callflow import *
import audit_rebind as audit
from copy import deepcopy
from decimal import Decimal
from collections import defaultdict

def verify(row,c,cfg):
    api=before.ui if row["arm"]=="current"else client.ui
    r=deepcopy(row)
    check=r["check"]
    renumber=0
    if check["saved"]:
        side,k,old,new=check["diff"]
        result=r["result"]
        x=result["change"]
        path=authored(c,x)
        assert path==check["authoredPath"]
        renumber=int(path!=x["statement"]["path"])
        x["statement"]["path"]=path
        actual=deepcopy(c["values"])
        actual[side][k]=new
        probes=result["probes"]
        points=[-1,0,1,2,13,10**20+1]if "calculation"in result else [0,1]
        missing={(t,j)for t in points for j in (0,1)}
        for p in probes:
            j=c["roles"].index(p["entry"].split("::")[-1])
            n=int(p["args"][0])
            missing.remove((n,j))
            a,b=[expected(c,v,n)[j]for v in (c["values"],actual)]
            assert (p["before"],p["after"])==(str(a),str(b))and p["pass"]
            assert p["rule"]==("keep"if a==b else "want")
        assert not missing
        result["probes"]=[p for p in probes if int(p["args"][0])in (0,1)]
    def task(case,v,n):
        with patch.object(fixture,"expected",expected):return fixture.task(case,v,n)
    with patch.multiple(audit,layout=layout,expected=expected,task=task,ui=api),patch.object(client.editor,"read_request",client.app.original):
        correct,cost=audit.verify_trial(r,c,BASE/str(row["index"]),cfg)
    return correct,cost,renumber

def calculate():
    cfg,cs=inspect_suite()
    rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    summary=get("trial")
    assert summary==corrected_report(rows)
    groups=defaultdict(list)
    renumber=probes=0
    details=[]
    for row in rows:
        i=row["index"]
        passed,cost,changed=verify(row,cs[i],cfg)
        renumber+=changed
        probes+=len(row["result"].get("probes",[]))
        details.append(dict(index=i,group=row["group"],arm=row["arm"],model=row["model"],correct=passed,
                            reason=row["result"].get("reason",row["status"]),route=row["route"],
                            **dict(cost,ms=float(cost["ms"]))))
        for m in (row["model"],"pool"):
            groups[row["group"],m,row["arm"]].append((passed,cost))
    assert len(groups)==18
    for (g,m,k),samples in groups.items():
        stat=summary["summary"][g][m][k]
        hits=sum(ok for ok,_ in samples)
        assert (len(samples),hits)==(stat["tasks"],stat["success"])
        for item in stat["totals"]:
            good,bad=[sum(v[item]for passed,v in samples if passed==flag)for flag in (True,False)]
            assert [good,bad,good+bad]==[Decimal(str(stat[f][item]))for f in ("successCost","failureCost","totals")]
            assert stat["perSuccess"][item]==(round(float(good+bad)/hits,3)if hits else None)
    return dict(groups=len(groups),probes=probes,renumbered=renumber,raw=digest(LOG),rows=details,
                tableBytes=sum(p["tableBytes"]for p in cs),projectMs=round(sum(p["creationMs"]for p in cs),3))
if __name__=="__main__":
    assert __debug__
    result=calculate()
    if "--record"in sys.argv:save("audit",result)
    assert result==get("audit")
    print("PASS",result["groups"],result["probes"],result["renumbered"])
