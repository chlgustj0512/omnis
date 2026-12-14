"""Check role paths against old scalar output, structural declarations and actual edits."""
from pathlib import Path
import json,subprocess,sys
from unittest.mock import patch
from tempfile import TemporaryDirectory
from collections import Counter
import native_public as previous
import trial_roles as t
import test_roles
from trial_roles import ROOT,OUT,EXE,cli,read,digest,seal,native
from role_review import projection

OLD=t.prev.EXE
EXAMPLES=[ROOT/"examples"/name for name in (
    "edit/겹친역할.omni","edit/전시요금.omni","edit/좌석안내.omni","control/라운드판정.omni",
    "records/두팀점수.omni","collections/세칸배열.omni","collections/득점정정.omni","values/연락처.omni",
    "tasks/저녁준비.omni","tasks/한칸전달.omni","numbers/절반이상승리.omni","modules/대회점수.omni")]
EXAMPLES.extend([ROOT/"src/tools/묶음검산.omni",ROOT/"src/values/관찰범위.omni"])

def verify_package(q):
    doc=read(q)
    rev=doc["revision"]
    plain=native("value-sites",q,rev,"--uses",exe=OLD)
    assert plain==cli("value-sites",q,rev,"--uses")
    rows=json.loads(plain)["sites"]
    raw=cli("value-roles",q,rev)
    assert raw==cli("value-roles",q,rev)
    table=json.loads(raw)
    captions=projection(doc,table,rows)
    assert len(captions)==len(rows) and all(captions)
    assert [{k:v for k,v in r.items() if k!="steps"} for r in table["sites"]]==rows
    nodes={r["id"]:r for r in doc["nodes"]}
    up={child["id"]:node["id"] for node in doc["nodes"] for child in node["children"]}
    ctx={r["statement"]["id"]:r for r in table["contexts"]}
    assert len(ctx)==len(table["contexts"])
    for key,r in ctx.items():
        assert r.get("parent")==up.get(key)
        assert r["statement"]["kind"]==nodes[key]["kind"]
        assert key in r["source"]
        if key in up:assert up[key] in ctx
    def owner(key):
        while key in up:key=up[key]
        return key
    def walk(x):
        if type(x) is list:
            if len(x)==3 and x[0]=="call":yield x[1]
            for el in x:yield from walk(el)
        if type(x) is dict:
            for el in x.values():yield from walk(el)
    oracle=Counter((key,owner(key),callee) for key,n in nodes.items() for callee in walk(n["attributes"]))
    assert Counter((r["statement"],r["caller"],r["callee"]) for r in table["calls"])==oracle
    # Follow each role path from the real ONS expression to precisely this value.
    for row in table["sites"]:
        key=row["statement"]["id"]
        assert owner(key)==row["owner"]["id"] and key in ctx
        a=nodes[key]["attributes"]
        expr,=[a[k] for k in ("value","test","count","items") if k in a]
        for step in row["steps"]:
            part=step["part"]
            if part in ("argument","field"):
                assert expr[0] in ("call","record","copy")
                if expr[0]!="copy":assert expr[1]==step["declaration"]["id"]
                bind,expr=expr[2][step["position"]-1]
                assert bind==step["binding"]["id"]
            elif part=="element":
                assert expr[0] in ("list","array")
                expr=expr[2][step["position"]-1]
            elif part=="replacement":
                assert expr[0]=="replace"
                expr=expr[3]
            elif part in ("left","right"):
                if expr[0] in ("binary","unary"):
                    assert step["operator"]==expr[1]
                    expr=expr[2+int(part=="right")]
                else:
                    # Built-in expression encodings can carry an annotation.
                    children=[e for e in expr[1:] if type(e)==list]
                    expr=children[-1] if part=="right" else children[-2] if len(children)>1 and expr[0] in ("at","append","replace","structural_equal") else children[0]
            else:raise AssertionError(step)
        assert expr==row["before"],(q,row,expr)
    return table,captions

def check():
    assert "value-roles" in cli("--help") and json.loads(cli("doctor","--json"))["ok"]
    results={}
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        w=Path(tmp)
        for i,src in enumerate(EXAMPLES):
            q=w/f"{i}.ons"
            cli("pack",q,src)
            table,labels=verify_package(q)
            results[src.name]=dict(sites=len(labels),edges=len(table["calls"]))
            if i==0:
                assert "신호 모름 · 반환" in labels and "신호 거짓 · 반환" in labels
                assert any("합산 둘 인자" in s for s in labels) and any("합산 하나 인자" in s for s in labels)
                assert any("오른쪽 필드" in s for s in labels) and any("왼쪽 필드" in s for s in labels)
                assert any("반복 " in s and "대입" in s for s in labels)
                assert cli("run",q)=="[-9, -8, 6]"
                rev=read(q)["revision"]
                sites=table["sites"]
                for key in dict.fromkeys(x["statement"]["id"] for x in sites):
                    picked=json.loads(cli("value-roles",q,rev,key))
                    assert picked["scope"]=="statement"
                    assert picked["sites"]==[x for x in sites if x["statement"]["id"]==key]
                    assert picked["calls"]==[x for x in table["calls"] if x["statement"]==key]
                x=sites[labels.index("신호 모름 · 반환")]
                assert x["before"][0]=="unary" and x["at"]==1
                change=x["statement"]["id"],x["at"],x["kind"],"-9","-17"
                plan=cli("plan-value",q,rev,*change)
                assert plan==native("plan-value",q,rev,*change,exe=OLD)
                dest=w/"new.ons"
                edit=[q,rev,dest,json.loads(plan)["ticket"],*change]
                new=cli("edit-value",*edit)
                assert json.loads(native("verify-value",*edit,exe=OLD))["revision"]==new
                assert cli("run",dest)=="[-17, -8, 6]"
                assert verify_package(dest)[1]==labels
                for params,code in [([dest,rev],"E_REVISION"),([q,rev,"ffffffff-ffff-4fff-8fff-ffffffffffff"],"E_ID"),
                        ([q,rev,"x","y"],"E_ARGUMENT"),([src,rev],"E_PATCH")]:
                    proc=subprocess.run([EXE,"value-roles",*params],capture_output=True)
                    assert proc.returncode==2 and not proc.stdout and code in proc.stderr.decode(),proc.stderr.decode()
    return dict(examples=results,negative=4,signedEdit=True,oldTicket=True)

def legacy():
    with patch.multiple(previous,EXE=EXE,OLD=OLD,cli=cli):
        assert previous.compare_evidence(previous.check(),read(t.prev.OUT/"native.json"))
        result=previous.legacy()
        assert result==read(t.prev.OUT/"regression.json")
        return dict(priorRows=read(t.prev.OUT/"native.json")["checkedRows"],
            priorCases=result["earlier"]["crossChecks"],previous=digest(t.prev.OUT/"regression.json"))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    for name,fn in [("native",check),("precheck",test_roles.check),("regression",legacy)]:
        f=OUT/(name+".json")
        data=fn()
        if "--record" in sys.argv and not f.exists():seal(f,data)
        assert data==read(f)
        print("PASS",name,data if name!="precheck" else data["invalid"],flush=True)
