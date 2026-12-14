"""Post-test format diagnostic. No test-set reply is relabeled as an edit."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json,sys,tempfile
from pathlib import Path
from unittest.mock import patch
import trial_guide as t
from trial_guide import ROOT, OUT, f, prior, driver, literal, digest, read, seal
from test_reach import dev

strict=f.module("strict_request",t.SRC/"separate.py")
base=literal.ui.base


def audit():
    schema=deepcopy(base.SCHEMA)
    before=deepcopy(schema)
    spec=strict.schema(schema)
    assert before==schema and len(spec["oneOf"])==2
    for alt in spec["oneOf"]:
        assert set(alt["required"])==set(alt["properties"]) and not alt["additionalProperties"]
    def parse(raw):
        return strict.validate(raw,schema,base.action)
    valid=dict(tool="edit",target="s2",old=9,new=12,at=1)
    assert parse(literal.ui.wire(valid))==valid
    for tool in ("list","ask","source"):
        assert parse(literal.ui.wire(dict(tool=tool)))==dict(tool=tool)
        assert parse(literal.ui.wire(dict(valid,tool=tool))) is None
    for raw in ('{"tool":"list","tool":"edit"}','{"tool":"edit"}','{"tool":"delete"}',
                literal.ui.wire(dict(valid,at=True)),literal.ui.wire(dict(valid,extra="x"))):
        assert parse(raw) is None
    schema["properties"]["tool"]["enum"].remove("edit")
    assert set(strict.schema(schema)["properties"])=={"tool"} and parse(literal.ui.wire(valid)) is None
    total=Counter()
    details={}
    for row in t.lines(t.LOG):
        key=row["group"]+"/"+row["arm"]
        group=details.setdefault(key,Counter())
        for step in row["turns"]:
            raw=step["reply"]["answer"]
            original=base.action(raw)
            guarded=strict.validate(raw,before,base.action)
            assert guarded is None or guarded==original
            name=original["tool"] if original else "invalid"
            for ctr in [group,total]:
                ctr[name]+=1
                if not guarded:
                    ctr["invalid_"+name]+=1
                if name=="edit":
                    assert guarded==original
                elif guarded:
                    assert set(guarded)=={"tool"}
    return dict(input=digest(t.LOG),afterTrial=True,formatOnly=True,total=total,groups=details)


def demo(live):
    protocol=t.protocol()
    c=dict(dev(),roles=["동부접수","서부접수"])
    question="동부만 9원에서 12원으로 올려 줘."
    sample=dict(group="open",reason="early",side=0,allow=[1,2],new=12,steps=[dict(request=question)])
    log=OUT/"demo.json"
    calls=[]
    if not live:
        data=read(log)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        folder=Path(d)
        c["files"]=f.build(folder/"source",c)
        def answer(messages,schema,i):
            assert schema==protocol["schema"]
            fmt=strict.schema(schema)
            if live:
                value=driver.captured(messages,driver.SEED,t.MODEL,fmt)
            else:
                value=data["calls"][i]["reply"]
            payload=driver.payload(t.MODEL,fmt,messages)
            assert value["requestHash"]==sha256(payload).hexdigest()
            parsed=strict.validate(value["answer"],schema,base.action)
            calls.append(dict(messages=list(messages),schema=fmt,reply=value,accepted=parsed))
            # Invalid data must not reach the original forgiving read parser.
            return value if parsed else dict(value,answer="")
        def trial():
            with patch.object(f,"Editor",prior.Filtered):
                return f.evaluate(folder/"source",folder,c,sample,"dev",answer)
        if live:
            assert not log.exists()
            with driver.old.server() as tags:
                assert tags[t.MODEL]==protocol["hash"]
                report=trial()
        else:
            report=trial()
            report["stats"]["ms"]=data["report"]["stats"]["ms"]
    result=dict(model=protocol["hash"],developmentOnly=True,question=question,calls=calls,report=report)
    if live:
        seal(log,result)
    assert result==read(log)
    return result


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--audit" in sys.argv:
        data=audit()
        seal(OUT/"contract.json",data)
        print(data["total"])
    else:
        r=demo("--live" in sys.argv)
        print([x["accepted"] for x in r["calls"]],r["report"]["status"],r["report"]["verdict"]["complete"])
