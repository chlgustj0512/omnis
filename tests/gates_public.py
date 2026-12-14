"""Audit the false positives of progressively stricter gates after the locked trial.
No inference calls. Saved copies only. Never replace the official verdict."""
import sys
from trial_public import OUT,read,lines,LOG,seal
from judge_public import PUBLIC,CHECK

def check():
    logs=lines(LOG)
    assert len(logs)==56
    report={}
    for group in ("open","located"):
        report[group]={}
        for arm in ("focus","split"):
            runs=[r for r in logs if r["group"]==group and r["arm"]==arm]
            samples=[]
            for r in runs:
                result=r["verdict"]
                if not result["saved"]:continue
                preview=[x["response"] for x in r["history"] if "바뀜" in x.get("response",{})][-1]
                observed,compiled,wanted=[result[k] for k in ["observed","compiled","wanted"]]
                assert len(observed)==len(compiled)==len(wanted)==1+2*len(CHECK)
                main=observed[0]==compiled[0]==wanted[0]
                live=1+2*len(PUBLIC)
                public=observed[:live]==compiled[:live]==wanted[:live]
                all_inputs=observed==compiled==wanted
                done=all_inputs and result["scope"]
                assert done==result["complete"]
                samples.append(dict(case=r["project"]+1,seed=r["seed"],count=preview["개수일치"],
                    main=main,public=public,protected=all_inputs,complete=done,
                    missed=[dict(feature=1+idx%2,input=CHECK[idx//2],expected=expect,observed=value)
                        for idx,(value,expect) in enumerate(zip(observed[1:],wanted[1:],strict=True)) if value!=expect]))
            counts={k:sum(row[k] for row in samples) for k in ("count","main","public","protected","complete")}
            assert len(samples)>=counts["main"]>=counts["public"]>=counts["protected"]>=counts["complete"]
            false_ok={k:sum(row[k] and not row["complete"] for row in samples)
                for k in ("count","main","public","protected")}
            report[group][arm]=dict(attempts=len(runs),saved=len(samples),passes=counts,falseOK=false_ok,detail=samples)
    return report

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check()
    path=OUT/"false-positives.json"
    if "--record" in sys.argv and not path.exists():seal(path,result)
    assert result==read(path)
    print({k:{arm:r["passes"] for arm,r in v.items()} for k,v in result.items()})
