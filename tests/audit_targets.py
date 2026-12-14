"""Post-run compatibility shim for the frozen independent cost checker.

The old auditor uses the label "always" for an unmodified set of tool verbs.
Its name check must use the old namespace only while verifying that projection.
The full rows and the statistical grouping retain the original free/bound labels.
"""
from trial_targets import LOG,ARMS,read,sys,save,get,patch,json
import target_costs as frozen
import trial_menu

def recompute():
    check=frozen.original_audit
    def verify_common(row,c,cfg):
        assert row["arm"]=="always"
        with patch.object(frozen.prior,"ARMS",trial_menu.ARMS):
            return check(row,c,cfg)
    raw=[json.loads(line)for line in LOG.read_bytes().splitlines()]
    assert len(raw)==64 and {r["arm"]for r in raw}==set(ARMS)
    with patch.object(frozen,"original_audit",verify_common):r=frozen.recompute()
    # Count without any label conversion, including the independently verified failed attempts.
    for group in ("open","located","ask"):
        for arm in ARMS:
            rows=[x for x in raw if x["group"]==group and x["arm"]==arm]
            stats=r["groups"][f"{group}/pool/{arm}"]
            assert stats["diagnostics"]["requestBytes"]==sum(t["reply"]["requestBytes"]for x in rows for t in x["turns"])
            assert stats["successes"]==sum(x["status"]=="ask"if group=="ask"else x["check"]["complete"]for x in rows)
            assert stats["successes"]+stats["unsuccessful"]==len(rows)
    return r
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=recompute()
    if "--record"in sys.argv:save("costs",r)
    assert r==get("costs")
    print("PASS",r["episodes"],r["modelCalls"],r["totals"])
