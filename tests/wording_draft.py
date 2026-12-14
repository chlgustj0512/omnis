"""After scoring only. Isolate a wording rejected by the amount reader, without tuning."""
from transfer_draft import t,SUITE,PROJECTS,LOG
import test_amount,sys

FILE=t.OUT/"transfer"/"wording.json"

def probe(record=False):
    cases=t.read(SUITE)["cases"]
    projects=t.read(PROJECTS)["projects"]
    evidence=[]
    for i,c in enumerate(cases):
        original=c["steps"][0]["request"]
        if "원짜리" not in original:continue
        p=projects[i]
        old=p["old"]
        goal=c["new"]
        rates=[]
        for word in ("원짜리","원인","원에서","원일 때만"):
            prompt=original.replace("원짜리",word)
            answer=test_amount.probe(prompt,old,goal)
            assert answer["code"]==(8 if word=="원짜리" else 0)
            rates.append(dict(word=word,request=prompt,result=answer))
        runs=[]
        for r in t.lines(LOG):
            if r["project"]!=i:continue
            assert not r["verdict"]["saved"]
            end=r["turns"][-1]
            op=end["action"]
            if op["tool"]=="edit":
                assert (op["old"],op["new"],op["at"])==(old,goal,1)
                assert end["result"]["amount"]==rates[0]["result"]
                choices=[turn["result"]["편집후보"] for turn in r["turns"]
                         if turn["action"]==dict(tool="list")][-1]
                row,=[v for v in choices if v["target"]==op["target"]]
                allowed=[p["names"][c["side"]]+"::"+p["branches"][c["side"]][k][0] for k in c["allow"]]
                assert row["함수"] in allowed
            else:assert op["tool"]=="ask"
            runs.append(dict(seed=r["seed"],arm=r["arm"],action=op))
        evidence.append(dict(case=i+1,variants=rates,runs=runs))
    assert len(evidence)==2 and sum(r["action"]["tool"]=="edit" for item in evidence for r in item["runs"])==6
    data=dict(postHoc=True,noModelCalls=True,inputs=t.digest(SUITE),image=t.digest(t.IMAGE),evidence=evidence)
    if record and not FILE.exists():t.seal(FILE,data)
    assert t.read(FILE)==data
    return data

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    print("PASS",len(probe("--record" in sys.argv)["evidence"]))
