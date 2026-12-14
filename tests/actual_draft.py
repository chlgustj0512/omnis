"""Expose the cost boundary. A sent request without counters is never a free call."""
from copy import deepcopy
from fractions import Fraction
import sys
import resume_draft as bridge
from resume_draft import t

PATH=t.OUT/"costs.json"

def check(record=False):
    bridge.verify()
    receipt=t.read(bridge.PLAN)
    assert receipt["turn"]==0 and receipt["delivered"] is False
    assert receipt["case"]==21 and receipt["arm"]=="focus" and receipt["group"]=="ask"
    assert receipt["original"]["tokenCost"]=="unknown"
    results=deepcopy(t.read(t.OUT/"acceptance.json"))
    summary=results["groups"]["ask"]
    arm=summary["arms"]["focus"]
    sessions=t.lines(t.LOG)
    assert len(sessions)==128
    assert sessions[111]["turns"][0]["reply"]["requestHash"]==receipt["request"]["requestHash"]
    assert sessions[111]["group"]=="ask" and sessions[111]["seed"]==91
    duration=receipt["original"]["elapsedNs"]
    assert type(duration)==int and duration>0
    # The timer on the lost request covered capture() only, not all of evaluate().
    known_ns=int(Fraction(str(arm["totals"]["ms"]))*10**6)+duration
    done=arm["done"]
    results["interruption"]=dict(receipt=t.digest(bridge.PLAN),missingCounters=1,
          group="ask",arm="focus",case=21,seed=91,measuredExtraNs=duration,
          knownNs=known_ns,knownNsPerSuccess=str(Fraction(known_ns,done)) if done else None,
          reportedCalls=arm["totals"]["modelCalls"],extraDispatches=1,extraToolCalls=0,
          delivered=False,additionalTokens=None,
          recordedOnly=deepcopy(arm),additionalServiceSetupsOutsideTask=True)
    arm["totals"]["modelCalls"]+=1
    if done:arm["perSuccess"]["modelCalls"]=round(arm["totals"]["modelCalls"]/done,4)
    if summary.get("deltaPerSuccess") is not None:
        summary["deltaPerSuccess"]["modelCalls"]=round(
            summary["arms"]["split"]["perSuccess"]["modelCalls"]-arm["perSuccess"]["modelCalls"],4)
    for key in ("input","output","ms"):
        arm["totals"][key]=None
        if done:arm["perSuccess"][key]=None
        if summary.get("deltaPerSuccess") is not None:summary["deltaPerSuccess"][key]=None
    arm["partial"]=True
    if record and not PATH.exists():t.seal(PATH,results)
    assert t.read(PATH)==results
    return results

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    print(check("--record" in sys.argv)["groups"]["ask"]["arms"]["focus"]["perSuccess"])
