"""Audit the trial and trace correctly chosen, unsaved requests without a new model call."""
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch

import page_retry_sample as page
import trial_retry_sample as study
from trial_retry_sample import (run, score, OUT, ROOT, LOG, RESPONSES, driver, digest, read,
                                lines, experiment, report)
from verify_portable import hashes

DOC=ROOT/"docs/implementation/AI-EDIT-110.md"
VER=OUT/"verification.json"


def diagnose():
    # No feedback to the model. Reuse only the sealed replies to exactly the original messages.
    ref=read(OUT/"paired.json")
    history=lines(LOG)
    replies=lines(RESPONSES)
    ph=run.anchor.ph
    check=ph.check
    dictionary=ph.editor.dictionary
    frame=ph.frame_info
    cfg,projects,cases,lib=run.data()
    records={}
    for arm in cfg["routes"]:
        selected=ref["totals"][arm]
        exact=set(selected["firstRole"]) & set(selected["firstRule"])
        rows=[]
        for i in sorted(exact):
            original,=[r for r in history if r["project"]==i and r["route"]==arm]
            if original["complete"]:
                continue
            assert not original["saved"] and original["reason"]=="ask-basis"
            trace=dict(project=i,phrase=[],decision=[],frame=[])
            def lookup(pkg,phrase,invoke):
                result=dictionary(pkg,phrase,invoke)
                trace["phrase"].append(dict(text=phrase,dictionary=result["rule"],
                                           axes=[a["words"] for a in result["axes"]]))
                return result
            def record(invoke,image,name,*args):
                value=check(invoke,image,name,*args)
                if name=="판정하기":
                    trace["decision"].append(dict(phrase=args[0],rule=value))
                return value
            def evidence(*args,**kwargs):
                value=frame(*args,**kwargs)
                trace["frame"].append(value["status"])
                return value
            def fetch(project,j,messages,schema):
                item,=[x for x in replies if (x["route"],x["project"],x["turn"])==(arm,i,j)]
                assert project==i and item["messages"]==messages and item["schema"]==schema
                return item["reply"]
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d, patch.object(ph.editor,"dictionary",lookup), \
                 patch.multiple(ph,check=record,frame_info=evidence):
                new=run.evaluate(i,projects[i],cases[i],lib,Path(d),fetch,arm)
            assert dict(new,ms=original["ms"],searchMs=original["searchMs"])==original
            rows.append(trace)
        records[arm]=dict(initialCorrect=sorted(exact),stopped=rows)
    assert records["names"]==records["difference"]
    return records


def verify():
    with experiment():
        assert score.score()==read(OUT/"trial.json")
        assert score.recheck()==read(OUT/"recheck.json")
        assert report()==read(OUT/"paired.json")
        diagnostics=diagnose()
    assert diagnostics==read(OUT/"diagnosis.json")
    assert page.PAGE.read_bytes()==page.render()
    assert read(OUT/"screen.json")==dict(page=digest(page.PAGE),widths=[360,1080],tasks=28,external=0)
    assert digest(study.LOCK)=="d01d7182d15cfbd3b2ce6b48a9b672b864face0e4216a54e11e0535fab11e27f"
    assert digest(study.SUITE)=="268f37c9a638749f0d737261e6119576e3bd6985f9e80d611904621fa3c2adc3"
    for link in re.findall(r"\]\((.*?)\)",DOC.read_text("utf8")):
        dest=(DOC.parent/link).resolve()
        assert dest==VER or dest.is_file(),link
    files=[p for p in OUT.rglob("*") if p.is_file() and p!=VER]
    sources=[DOC,page.view.TEMPLATE,Path(page.view.__file__),*Path(__file__).parent.glob("*_retry_sample.py")]
    return dict(format="omnis-retry-sample-verification/1",protocol=digest(study.LOCK),cases=digest(study.SUITE),
                assignments=len(lines(LOG)),modelCalls=len(lines(RESPONSES)),sourceSha256=hashes(ROOT,sources),
                outputSha256=hashes(OUT,files))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--diagnose" in sys.argv:
        with experiment():
            driver.sealed(OUT/"diagnosis.json",diagnose())
    else:
        data=verify()
        if "--record" in sys.argv:
            driver.sealed(VER,data)
        assert data==read(VER)
        print("PASS",len(data["outputSha256"]),digest(VER))
