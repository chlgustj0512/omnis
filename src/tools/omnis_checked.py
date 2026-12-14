"""Shipped proposal UI. An explicit question always terminates a session.
Uses the archived experiment's command validation for every other action.
No saving, no rewriting of an invalid edit into a valid one.
"""
import json
import sys
from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec

if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_trial_probes",Path(__file__).resolve().with_name("omnis_probes.py"))
candidate=module_from_spec(spec)
spec.loader.exec_module(candidate)
base=candidate.base

def decide(raw):
    if not isinstance(raw,str)or len(raw.encode("utf8"))>8192:
        raise ValueError("E_INPUT")
    # Conflicting duplicate keys, malformed input and unsupported JSON
    # constants cannot be treated as authorization. End the exchange.
    def reject(_):raise ValueError("E_INPUT")
    try:
        value=json.loads(raw,object_pairs_hook=base.distinct,parse_constant=reject)
    except (ValueError,TypeError,RecursionError)as exc:raise ValueError("E_INPUT")from exc
    if type(value)!=dict or not isinstance(value.get("tool"),str):
        raise ValueError("E_INPUT")
    if value["tool"]=="ask"and len(value)>1:
        return base.wire(dict(tool="ask"))
    return raw

class Review(candidate.Review):
    def run(self,request,respond,rule=candidate.RULE):
        raw=[]
        def guarded(messages,schema,index):
            reply=respond(messages,schema,index)
            raw.append(reply)
            return dict(reply,answer=decide(reply["answer"]))
        try:
            result=super().run(request,guarded,rule)
            for t,original in zip(result["turns"],raw,strict=True):
                if t["reply"]!=original:
                    if t["action"]!={"tool":"ask"} or result["status"]!="ask"or t is not result["turns"][-1]:
                        raise ValueError("E_REVIEW")
                    t["reply"]=original
                    t["ignoredExtraFields"]=True
            return result
        finally:
            self.closed=True;self.refs={};self.pending=None;self.slots={}

if __name__=="__main__":
    candidate.Review=Review
    try:candidate.main()
    except (ValueError,TypeError,IndexError,KeyError,OSError,base.subprocess.SubprocessError,base.http.client.HTTPException)as exc:
        print(base.wire(dict(status="error",saved=False,reason=str(exc)if base.re.fullmatch("E_[A-Z_]+",str(exc))else "E_REVIEW")))
        raise SystemExit(2)
