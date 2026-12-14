"""Recount the independent arm totals and all failure costs with the existing Omnis program."""
import sys
import cost_approval as cost
import transfer_draft as h
from transfer_draft import t

ROWS=h.BASE/"추가검사.csv"
PROOF=h.BASE/"추가검산.json"

def check(record=False):
    image=t.OUT/cost.IMAGE.name
    assert t.digest(image)==t.read(t.OUT/"native.json")["files"][image.name]
    plans,body=cost.source_rows(h.LOG,h.LOCK,h.SUITE)
    assert len(plans["open"])==8
    if record and not ROWS.exists():ROWS.write_bytes(body)
    assert ROWS.read_bytes()==body
    results={}
    for arm,label in cost.ARMS.items():
        row=cost.query(t.BIN,image,ROWS,cost.NAMES["open"],label,plans["open"])
        cost.reconcile(row,t.read(h.RESULT)["arms"][arm])
        results[arm]=row
    data=dict(plan=plans["open"],groups=results,rows=t.digest(ROWS),image=t.digest(image))
    if record and not PROOF.exists():t.seal(PROOF,data)
    assert data==t.read(PROOF)
    return data

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    data=check("--record" in sys.argv)
    print("PASS",[(k,v["통과수"],v["건당초"]) for k,v in data["groups"].items()])
