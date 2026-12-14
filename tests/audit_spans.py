"""Recount failure costs and project scope from raw traces. Replay single-run results in batches."""
from run_spans import t
from trial_spans import *
import lookup_spans as second
import projects_lookup_spans as corpus
import recheck_phrases as post
import check_batch as batch
from functools import partial

def recount(folder):
    base=folder/"trial"
    cases=read(base/"cases.json")["cases"]
    projects=read(base/"projects.json")["projects"]
    scores=read(folder/"trial.json")["summary"]
    answers=before.lines(base/"responses.jsonl")
    records=before.lines(base/"trials.jsonl")
    checks={}
    for g in GROUPS:
        ids=[i for i,x in enumerate(cases)if x["group"]==g]
        turns=[a for a in answers if a["project"] in ids]
        checks[g]={}
        for arm in ROUTES:
            rows=[r for r in records if r["group"]==g and r["route"]==arm]
            assert sorted(r["project"]for r in rows)==ids
            hits=[];failed=[];questions=[]
            for r in rows:
                i=r["project"];c=projects[i];task,=cases[i]["steps"]
                rounds=[item for item in turns if item["project"]==i]
                assert rounds[0]["messages"][1]["content"]==task["request"]
                for n,item in enumerate(rounds):
                    data=driver.payload(MODEL,item["schema"],item["messages"])
                    assert sha256(data).hexdigest()==item["reply"]["requestHash"]
                    assert item["turn"]==n and item["suite"]==digest(base/"cases.json")
                assert len(rounds)==r["modelCalls"] and r["calls"].count(["search","literals"])==len(rounds)-1
                correct=False
                if r["saved"] and g!="ask":
                    j,k=task["side"],task["index"]
                    row,=r["review"]["plan"]["changes"]
                    targets=[]
                    for side in range(2):
                        for x,y in INPUTS:
                            v=(1+x)*(1+y)*c["amount"]+int(c["shared"])*c["amount"]
                            if c["shape"]=="tier" and x>0:v+=7
                            if side==j:v+=(task["new"]-task["old"])*[1,x,y,x*y][k]
                            targets.append(v)
                    pkg=read(base/str(i)/f"unit{j}.ons")
                    target=(row["alias"]==c["names"][j] and row["packageId"]==pkg["packageId"]
                            and row["function"]==c["func"] and row["new"]==str(task["new"]))
                    correct=target and r["observed"]==targets
                    assert r["scope"]==target
                    assert r["target"]==targets
                    if arm=="spans":
                        proof=r["evidence"]
                        assert proof["request"]["fileSha256"]==anchor.digest(task["request"])
                        raw=task["request"].encode()
                        quotes=proof["request"]["results"]
                        for hit in quotes:
                            assert raw[slice(*hit["byteRange"])].decode()==hit["text"]
                        assert [h["text"] for h in quotes[-2:]]==[str(task[v])+c["unit"]for v in ("old","new")]
                        assert proof["source"]["scope"]["id"]==row["statement"]["id"]
                        assert proof["source"]["results"][0]["text"]==row["old"]
                assert r["complete"]==correct
                (hits if correct else failed).append(i)
                if g=="ask" and r["status"]=="ask" and r["reason"]==task["question"]:questions.append(i)
            n=len(hits)
            costs=dict(inputTokens=sum(a["reply"]["input"]for a in turns),outputTokens=sum(a["reply"]["output"]for a in turns),
                       modelCalls=len(turns),includingSetupMs=round(sum(r["ms"]for r in rows)+sum(projects[i]["setup"]["ms"]for i in ids),3),
                       includingSetupCalls=sum(len(r["calls"]) for r in rows)+sum(projects[i]["setup"]["calls"]for i in ids))
            s=scores[g][arm]
            assert s["success"]==n and s["asked"]==len(questions)
            assert s["totals"]["failedMs"]==round(sum(r["ms"]for r in rows if r["project"]in failed),3)
            for k,v in costs.items():
                if n:assert abs(s["perSuccess"][k]-v/n)<.00051
                else:assert s["perSuccess"] is None
            checks[g][arm]=dict(done=sorted(hits),questions=sorted(questions),cost=costs)
    return checks
def verify():
    assert t.report()==read(OUT/"trial.json")
    with second.shared():assert t.report()==read(second.OUT/"trial.json")
    def rows(path):return [dict(r,identity=str(r["project"])+"-"+r["route"])for r in before.lines(path)]
    with patch.multiple(post,BASE=second.BASE,LOG=second.LOG,PROJECTS=second.PROJECTS,lines=rows,
                        BATCH=EXE,many=partial(batch.many,exe=EXE),lib=corpus.lib):
        batch_check=post.run()
    return dict(first=recount(OUT),lookup=recount(second.OUT),batch=batch_check)
if __name__=="__main__":
    assert __debug__
    r=verify()
    if "--record" in sys.argv:driver.sealed(OUT/"audit.json",r)
    assert read(OUT/"audit.json")==r
    print("PASS",len(r["batch"]["records"]),r["lookup"]["single"])
