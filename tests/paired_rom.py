"""Cost attribution by matched request. This does not create a new trial or remove failures."""
import sys
from build_rom import BASE,digest
from check_frames import read,driver
from count_separate import roll
import trial_condition as trial

METRICS=("input","output","tools","ms","builds","denied","retries")


def subtotal(rows):
    result=roll(rows)
    def take(k):
        values=result[k]
        return {m:values[m] for m in METRICS} if values is not None else None
    return dict(done=result["done"],count=result["count"],totals=take("totals"),failed=take("failed"),
                perSuccess=take("perSuccess"))


def paired(account,arms):
    left,right=arms
    grouped={a:{} for a in arms}
    for r in account["sessions"]:
        if r["group"]!="open":
            continue
        table=grouped[r["arm"]]
        pos=r["case"],r["seed"]
        assert pos not in table
        table[pos]=r
    a,b=grouped[left],grouped[right]
    assert a and a.keys()==b.keys()
    cases=sorted({k for k,_ in a})
    seeds=sorted({s for _,s in a})
    assert len(a)==len(cases)*len(seeds)
    results={}
    for arm,table in grouped.items():
        summary=subtotal(list(table.values()))
        original=account["groups"]["open"][arm]
        assert (summary["done"],summary["count"])==(original["done"],original["count"])
        for name in ("totals","failed","perSuccess"):
            if summary[name] is None:
                assert original[name] is None
            else:
                assert all(original[name][m]==summary[name][m] for m in METRICS)
        results[arm]=summary
    rows=[]
    for key in cases:
        item={"case":key}
        for arm,table in grouped.items():
            item[arm]=subtotal([table[key,s] for s in seeds])
        item["delta"]={m:round(item[right]["totals"][m]-item[left]["totals"][m],3) for m in METRICS}
        item["deltaDone"]=item[right]["done"]-item[left]["done"]
        rows.append(item)
    for arm in arms:
        for m in METRICS:
            assert round(sum(r[arm]["totals"][m] for r in rows),3)==results[arm]["totals"][m]
    for m in METRICS:
        assert round(sum(r["delta"][m] for r in rows),3)==round(results[right]["totals"][m]-results[left]["totals"][m],3)
    return dict(seeds=seeds,allOpen=results,taskBreakdown=rows,unmatchedOutcomes=[
        dict(case=k,seed=s,winner=left if a[k,s]["ok"] else right)
        for k,s in sorted(a) if a[k,s]["ok"]!=b[k,s]["ok"]])


def check():
    file=trial.OUT/"accounting.json"
    account=read(file)
    audit=paired(account,trial.ARMS)
    assert audit["unmatchedOutcomes"]==[dict(case=6,seed=17,winner="focus")]
    rows=audit["taskBreakdown"]
    assert len(rows)==12 and rows[5]["split"]["perSuccess"] is None
    assert rows[5]["split"]["totals"]["ms"]>0 and rows[5]["split"]["totals"]["tools"]==0
    assert all((r[a]["done"]==0)==(r[a]["perSuccess"] is None) for r in rows for a in trial.ARMS)
    # Removing a failed attempt from both arms must still disagree with the fixed manifest.
    for mode in ("single","both","duplicate","misgroup"):
        records=account["sessions"].copy()
        k=next(i for i,r in enumerate(records) if r["group"]=="open" and not r["ok"])
        entry=records[k]
        if mode=="single":
            records.pop(k)
        if mode=="both":
            records=[r for r in records if (r["case"],r["seed"])!=(entry["case"],entry["seed"])]
        if mode=="duplicate":
            records.append(entry)
        if mode=="misgroup":
            records[k]=dict(entry,group="ask")
        try:
            paired(dict(account,sessions=records),trial.ARMS)
        except AssertionError:
            continue
        raise AssertionError(mode)
    return dict(source=digest(file),newModelCalls=0,controls=4,currency=None,**audit)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    path=BASE/"paired.json"
    data=check()
    if "--record" in sys.argv:
        driver.sealed(path,data)
    assert data==read(path)
    print(data["unmatchedOutcomes"],data["taskBreakdown"][5])
