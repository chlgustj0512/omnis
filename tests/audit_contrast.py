"""Independent scoring from sealed task vectors and tool records, plus cross-VM replay."""
from trial_contrast import *
import projects_contrast as cohort
import recheck_phrases as post
import check_batch as batch
from functools import partial
from decimal import Decimal
def audit():
    result=report()
    assert result==read(OUT/"trial.json")
    cases=read(SUITE)["cases"];projects=read(PROJECTS)["projects"]
    records=lines(LOG);turns=lines(RESPONSES)
    summary={}
    for group in GROUPS:
        ids=[i for i,c in enumerate(cases)if c["group"]==group]
        summary[group]={}
        for arm in ARMS:
            pool=[r for r in records if r["project"]in ids and r["route"]==arm]
            calls=[v for v in turns if v["project"]in ids and v["route"]==arm]
            assert sorted(r["project"] for r in pool)==ids
            finished=[];asked=[];where=[];which=[];both=[];multi=[];problems=Counter()
            for r in pool:
                i=r["project"];c=projects[i];job,=cases[i]["steps"]
                trace=r["trace"];directory=BASE/str(i)
                meta=read(directory/"goals.json")
                role=r["choice"].get("role");rule=r["choice"].get("rule")
                if trace:
                    assert trace["session"]==read(directory/"quantities.json")["session"]
                    if trace["evidence"]:
                        d=trace["evidence"]
                        assert d["entries"]==[s[0]for s in meta["rules"]]
                        expected=[]
                        for j,(x,y) in enumerate(reader.SAMPLES):
                            row=d["rows"][j]
                            assert row["args"]==[str(x),str(y),"0","1"]
                            assert [s["value"]for s in row["results"]]==list(map(str,[1,x,y,x*y]))
                            if j+1 in [1,*d["selected"]]:
                                expected.append(dict(수량=dict(zip(c["axes"],[x,y],strict=True)),증가량=dict(
                                    zip(trace["catalog"]["기준"],[1,x,y,x*y],strict=True))))
                        assert trace["catalog"]["단가를 1 올릴 때 기준별 증가량"]==expected
                if group=="ask":
                    assert not r["complete"]
                    if r["status"]=="ask" and r["reason"]==job["question"]:asked.append(i)
                    continue
                side=job["side"];idx=job["index"]
                if role=="앱::"+c["roles"][side]:where.append(i)
                if rule==idx+1:which.append(i)
                if i in where and i in which:both.append(i)
                if not r["saved"]:
                    assert not r["complete"]
                    problems[r["reason"]]+=1
                    continue
                change,=r["review"]["plan"]["changes"]
                start=1+sum(3 if q==c["equal"]else 1 for q in c["order"][:c["order"].index(idx)])
                allowed=[start,start+1] if c["equal"]==idx else [start]
                if len(allowed)>1:multi.append(i)
                pkg=read(directory/f"unit{side}.ons")
                scoped=(change["position"]in allowed and change["packageId"]==pkg["packageId"]
                        and change["alias"]==c["names"][side] and change["function"]==c["func"]
                        and change["old"]==str(job["old"]) and change["new"]==str(job["new"]))
                baseline=[];expected=[]
                for j in range(2):
                    for x,y in INPUTS:
                        value=c["amount"]*(1+x+y+x*y+int(c["shared"]))+7*int(c["shape"]=="tier" and x>0)
                        baseline.append(value)
                        expected.append(value+(job["new"]-job["old"])*(1,x,y,x*y)[idx]*int(side==j))
                assert expected==r["target"] and expected!=baseline
                correct=scoped and expected==r["observed"]
                assert correct==r["complete"]
                if correct:finished.append(i)
                else:problems["incorrect-save"]+=1
            target=result["summary"][group][arm]
            assert sorted(finished)==result["done"][group][arm] and target["asked"]==len(asked)
            total=dict(inputTokens=sum(a["reply"]["input"]for a in calls),outputTokens=sum(a["reply"]["output"]for a in calls),
                modelCalls=len(calls),retries=sum(r["retries"]for r in pool),calls=sum(len(r["calls"])for r in pool),
                ms=sum(Decimal(str(r["ms"]))for r in pool),setupMs=sum(Decimal(str(projects[i]["setup"]["ms"]))for i in ids),
                setupCalls=sum(projects[i]["setup"]["calls"]for i in ids),
                failedMs=sum(Decimal(str(r["ms"]))for r in pool if r["project"]not in finished))
            assert all(Decimal(str(target["totals"][k]))==v for k,v in total.items())
            total.update(includingSetupMs=total["ms"]+total["setupMs"],includingSetupCalls=total["calls"]+total["setupCalls"])
            if finished:
                for k,v in total.items():
                    assert abs(Decimal(str(target["perSuccess"][k]))-Decimal(v)/len(finished))<=Decimal("0.000501")
            else:assert target["perSuccess"] is None
            summary[group][arm]=dict(done=sorted(finished),modelRole=sorted(where),modelRule=sorted(which),modelBoth=sorted(both),
                                     question=sorted(asked),alternative=sorted(multi),errors=dict(problems))
    pairs=[]
    for i,case in enumerate(cases):
        ref,new=[next(r for r in records if (r["project"],r["route"])==(i,a))for a in ARMS]
        a,b=[next(k for k in turns if (k["project"],k["route"],k["turn"])==(i,arm,0))for arm in ARMS]
        assert a["messages"]==b["messages"] and a["reply"]["requestHash"]==b["reply"]["requestHash"]
        matched=a["reply"]["answer"]==b["reply"]["answer"]
        if matched and ref["trace"] and new["trace"]:
            catalog=dict(new["trace"]["catalog"]);catalog.pop("단가를 1 올릴 때 기준별 증가량")
            assert ref["trace"]["catalog"]==catalog
        pairs.append(dict(i=i,firstReplyEqual=matched,delta=int(new["complete"])-int(ref["complete"])))
    with patch.multiple(post,BASE=BASE,PROJECTS=PROJECTS,LOG=LOG,BATCH=EXE,lib=cohort.lib,many=partial(batch.many,exe=EXE)):
        repeated=post.run()
    return dict(groups=summary,pairs=pairs,batch=repeated)
if __name__=="__main__":
    assert __debug__
    r=audit()
    if "--record"in sys.argv:driver.sealed(OUT/"audit.json",r)
    assert r==read(OUT/"audit.json")
    print("PASS",r["groups"],len(r["batch"]["records"]))
