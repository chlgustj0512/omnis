"""Single-session adapter for future local editing trials. Never edits a frozen driver.
Pass a unique per-attempt directory, including retries and restarted conversations.
"""
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch
import json
import trial_targets as driver


def payload(model,schema,messages,seed):
    if type(seed) is not int:
        raise ValueError("E_SEED")
    return driver.model_trials.wire(dict(model=model,options=dict(driver.model_trials.OPTIONS,seed=seed),
        format=schema,messages=messages,stream=False,keep_alive="5m")).encode()


def write(path,event):
    with path.open("x",encoding="utf8",newline="\n") as f:
        json.dump(event,f,ensure_ascii=False,allow_nan=False)
        f.write("\n")


def capture(folder,messages,seed,model,schema):
    """Same reply shape as trial_targets.captured. The shared client is single-threaded."""
    start=perf_counter_ns()
    folder=Path(folder)
    folder.mkdir(exist_ok=False)
    expected=payload(model,schema,messages,seed)
    meta=dict(seed=seed,model=model,requestHash=sha256(expected).hexdigest(),requestBytes=len(expected))
    write(folder/"planned.json",meta)
    real=driver.model_trials.CLIENT
    sent=False
    class CheckedClient:
        def open(self,request,**opts):
            nonlocal sent
            if sent or request.full_url!=driver.model_trials.SERVER+"/api/chat" or request.data!=expected:
                raise ValueError("E_REQUEST_BODY")
            write(folder/"dispatch.json",meta)
            sent=True
            return real.open(request,**opts)
    try:
        with patch.object(driver.model_trials,"CLIENT",CheckedClient()):
            reply=driver.INFER(messages,seed,model,schema)
    except Exception as exc:
        write(folder/"failure.json",dict(error=type(exc).__name__,sent=sent,
               elapsedNs=perf_counter_ns()-start,tokenCost="unknown" if sent else "no-model-call"))
        raise
    # The caller may still reject this reply. Save known costs before any
    # postcondition or higher-level parser can discard it.
    write(folder/"meter.json",dict(sent=sent,input=reply.get("input"),output=reply.get("output"),
                                    modelMs=reply.get("ms"),elapsedNs=perf_counter_ns()-start))
    if not sent or any(type(reply.get(k)) is not int or reply[k]<0 for k in ("input","output")):
        raise ValueError("E_USAGE")
    return dict(reply,requestBytes=meta["requestBytes"],requestHash=meta["requestHash"])
