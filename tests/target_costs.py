"""Rebuild the exact schema and POST bytes, then reuse prior independent scope and cost checks."""
from trial_targets import (ROOT,OUT,LOG,SUITE,LOCK,ARMS,MODELS,inspect_suite,report,read,review,
    json,deepcopy,wire,key,patch,digest,sha256,sys,save,get)
import menu_costs as prior
original_audit=prior.audit_row
original_diagnostics=prior.diagnostics

def audit_row(row,c,cfg):
    # The previous checker knows the common full menu. Verify the extra field here
    # before projecting back to that original menu for its independent grading.
    common=deepcopy(row)
    common["arm"]="always"
    history=[dict(role="system",content=cfg["rule"]),dict(role="user",content=c["request"])]
    targets=[]
    for t,copy in zip(row["turns"],common["turns"],strict=True):
        assert t["baseSchema"]==key(wire(cfg["schema"]))
        schema=deepcopy(cfg["schema"])
        if row["arm"]=="bound"and targets:schema["properties"]["target"]["enum"]=list(targets)
        assert t["targets"]==schema["properties"]["target"].get("enum",[])
        assert t["schema"]==key(wire(schema))
        data=dict(model=row["model"],options=cfg["options"],format=schema,
                  messages=history,stream=False,keep_alive="5m")
        sent=json.dumps(data,ensure_ascii=False,separators=(",",":")).encode()
        assert t["reply"]["requestHash"]==sha256(sent).hexdigest()and t["reply"]["requestBytes"]==len(sent)
        if (t["action"]or{}).get("tool")=="list":
            targets=[x["target"]for x in t["result"]]if type(t["result"])==list else []
            assert len(set(targets))==len(targets)
        history.extend([dict(role="assistant",content=t["reply"]["answer"]),dict(role="user",content=wire(t["result"]))])
        copy["schema"]=copy["baseSchema"]
    return original_audit(common,c,cfg)

def diagnostics(rows):
    r=original_diagnostics(rows)
    turns=[t for row in rows for t in row["turns"]]
    r.update(requestBytes=sum(t["reply"]["requestBytes"]for t in turns),
        targetChoiceTurns=sum(bool(t["targets"])for t in turns),
        enumBytes=sum(len(wire({"type":"string","enum":t["targets"]}).encode())-len(wire({"type":"string"}).encode())
                      for t in turns if t["targets"]),
        notOffered=sum(bool(t["targets"])and (t["action"]or{}).get("tool")=="edit"and
                       t["action"]["target"]not in t["targets"]for t in turns),
        validWrongScope=sum(row["group"]!="ask"and row["check"]["saved"]and not row["check"]["scopeOK"]for row in rows))
    return r

def recompute():
    with patch.multiple(prior,LOG=LOG,SUITE=SUITE,LOCK=LOCK,ARMS=ARMS,inspect_suite=inspect_suite,
                        report=report,get=get,audit_row=audit_row,diagnostics=diagnostics):
        r=prior.recompute()
    for group in r["groups"].values():
        count=group["successes"]
        group["requestBytesPerSuccess"]=round(group["diagnostics"]["requestBytes"]/count,3)if count else None
    return r
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=recompute()
    if "--record"in sys.argv:save("costs",r)
    assert get("costs")==r
    print("PASS",r["episodes"],r["modelCalls"],r["totals"])
