"""Supply the legacy listOnly flag without modifying locked scores, costs or sessions."""
from unittest.mock import patch
from decimal import Decimal
import sys
import count_aim as locked
from trial_aim import read,OUT,seal

def recount(record=False):
    roll=locked.acceptance_pages.roll
    def compat(rows):
        assert all("listOnly" not in x and x["actions"] for x in rows)
        counted=roll([dict(x,listOnly=all(a=="list" for a in x["actions"])) for x in rows])
        assert counted["listOnly"]==sum(set(x["actions"])=={"list"} for x in rows)
        return counted
    with patch.object(locked.acceptance_pages,"roll",compat):
        doc=locked.report(record)
    # Independent sum on the originally assigned groups, including failures.
    for group,data in doc["groups"].items():
        for arm,stats in data["arms"].items():
            rows=[x for x in doc["sessions"] if x["arm"]==arm and x["group"]==group]
            done=sum(r["ok"] for r in rows)
            assert (len(rows),done)==(stats["count"],stats["done"])
            assert (stats["perSuccess"] is None)==(done==0)
            for k,v in stats["totals"].items():
                total=sum(Decimal(str(x["stats"][k])) for x in rows)
                loss=sum(Decimal(str(x["stats"][k])) for x in rows if not x["ok"])
                assert total==Decimal(str(v)) and loss==Decimal(str(stats["failed"][k]))
                if done:assert abs(Decimal(str(stats["perSuccess"][k]))-total/done)<=Decimal("0.000051")
    return doc

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=recount("--record" in sys.argv)
    path=OUT/"scores.json"
    if "--record" in sys.argv:seal(path,result)
    assert read(path)==result
    print("PASS",result["receipts"],"model calls")
