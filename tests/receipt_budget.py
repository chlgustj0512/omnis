"""Account for the explicit cost of reopening the same review.
Each model task is counted once, including failures. No new inference implied.
"""
from test_assembly import get, save, sys
from test_restore_receipt import records, sha
from collections import Counter
from fractions import Fraction

def compute():
    groups={}
    for (label,r,raw),row in zip(records(),get("receipt")["cases"],strict=True):
        assert row["group"]==label and sha(raw.encode())==row["pin"] and row["outcome"]==r["outcome"]
        assert row["key"]==[r[k]for k in ("index","arm","model","seed")]
        data=groups.setdefault(label,{"outcomes":Counter(),"original":Counter(),"before":Counter(),"after":Counter()})
        data["outcomes"][r["outcome"]]+=1
        data["original"].update(r["tokens"])
        for k in ["before","after"]:data[k].update(row[k])
    for g,d in groups.items():
        assert sum(d["outcomes"].values())==get("receipt")["stats"][g]["n"]
        for key in ("before","after"):assert d[key]==get("receipt")["stats"][g][key]
        m=d["outcomes"]["edited"];correct=m+d["outcomes"]["hold"]
        d["cost"]={}
        for k,n in d["original"].items():
            def scenario(total):
                return dict(tokens=total,perEdit=str(Fraction(total,m)) if m else None,
                            perCorrect=str(Fraction(total,correct)) if correct else None)
            d["cost"][k]=dict(noReplay=scenario(n),
                 oneBefore=scenario(n+d["before"][k]),oneAfter=scenario(n+d["after"][k]))
    assert groups["named"]["cost"]["o200k_base"]["noReplay"]["perEdit"]=="26141/4"
    return groups
if __name__=="__main__":
    result=compute()
    if "--record" in sys.argv:save("cost",result)
    assert get("cost")==result
    for k,d in result.items():print(k,d["cost"]["o200k_base"])
