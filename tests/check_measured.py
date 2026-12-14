"""Public lesson, counterexamples and post-hoc checks. No new model results."""
from check_units import *
from unittest.mock import patch
from copy import deepcopy
from collections import Counter
import shutil,sys
from importlib.util import module_from_spec,spec_from_file_location

SOURCE=ROOT/"src/tools/omnis_measured.py"
BOOK=OUT/"수강료"
REQUEST="정규반 5명부터 11명까지 등록비 9원을 14원으로 올려 줘."
def measured():
    spec=spec_from_file_location("_contract",OUT/SOURCE.name)
    app=module_from_spec(spec)
    with patch.object(sys,"dont_write_bytecode",True):spec.loader.exec_module(app)
    return app
def terms(folder,quantity="명",amount="원"):
    data=dict(format="omnis-terms/1",program=digest(folder/"program.omni"),lock=digest(folder/"omnis.lock"),
              packages={},terms={"등록비":dict(kind="기본료",unit=amount),"수강단가":dict(kind="단가",unit=amount+"/"+quantity),
                                "장학금":dict(kind="할인",unit=amount),"기준":dict(kind="기준",unit=quantity)})
    for i in (1,2):
        pkg=folder/f"unit{i}.ons"
        info=json.loads(pkg.read_bytes())
        dst=pkg.with_suffix(".units")
        text=fill(template(pkg,dst),{" input ":quantity," output":amount})
        dst.write_bytes(text.encode())
        data["packages"][info["packageId"]]=dict(revision=info["revision"],table=digest(dst),protected=i==2)
    return data
def encode(data):
    return (json.dumps(data,indent=2,ensure_ascii=False)+"\n").encode()
def project(src,folder):
    folder.mkdir()
    for path in src.iterdir():
        if path.is_file():shutil.copyfile(path,folder/path.name)
    data=terms(folder)
    (folder/"terms.json").write_bytes(encode(data))
    return data
def params(folder):
    return folder/"program.omni",folder/"omnis.lock",[folder/"unit1.ons",folder/"unit2.ons"],folder/"terms.json"
def controls(w):
    api=measured()
    folder=w/"학원"
    data=project(PREV/"수강료",folder)
    source,lock,libs,policy=params(folder)
    def ask(q=REQUEST):
        return api.inspect(source,lock,libs,policy,q)
    receipt=ask()
    assert receipt["status"]=="review"and not receipt["saved"],receipt
    assert receipt["units"]["site"]["powers"]=={"원":1}
    assert len(receipt["probes"])==20 and all(x["difference"]==5 for x in receipt["differences"])
    assert receipt["change"]["literalPath"]==receipt["units"]["site"]["path"]
    assert receipt==ask(unicodedata.normalize("NFD",REQUEST))
    assert api.intervals.Review(source,lock,libs).run(REQUEST)["status"]=="ask"
    rate=ask(REQUEST.replace("등록비","수강단가"))
    assert rate["units"]["site"]["powers"]=={"원":1,"명":-1}and rate["ticket"]!=receipt["ticket"]
    assert all(x["difference"]==5*x["quantity"]for x in rate["differences"])
    assert ask("정규반 12명 이상 장학금 5원을 7원으로 올려 줘.")["differences"][0]["difference"]==-2
    assert ask("정규반 기준을 5명에서 8명으로 올려 줘.")["units"]["site"]["powers"]=={"명":1}
    for word in ("등록비 수강단가","미등록비","수량에 곱하는 등록비","등록비 단가","알수없는비용"):
        r=ask(REQUEST.replace("등록비",word))
        assert r["status"]=="ask"and not r["saved"],r
    for q in (REQUEST.replace("명","장"),REQUEST.replace("14원","14점"),REQUEST.replace("9원","9원화"),REQUEST.replace("9원","9")):
        assert ask(q)["reason"]=="E_UNIT_LABEL"
    assert ask(REQUEST.replace("등록비","등록비는 유지하고 운송비"))["status"]=="ask"
    assert ask(REQUEST.replace("정규반","체험반"))["reason"]=="E_PROTECTED"
    broken=deepcopy(data)
    broken["terms"]["등록비"]["unit"]="원/명"
    policy.write_bytes(encode(broken))
    assert ask()["reason"]=="E_UNIT_CHECK"
    # A wrong kind alone must not make a plausible but different preview.
    broken["terms"]["등록비"]=dict(kind="단가",unit="원")
    policy.write_bytes(encode(broken))
    assert ask()["reason"]=="E_UNIT_CHECK"
    policy.write_bytes(encode(data))
    for p in [source,lock,libs[0].with_suffix(".units"),libs[1].with_suffix(".units")]:
        before=p.read_bytes()
        p.write_bytes(before+b"\n")
        assert ask()["status"]=="unsupported"
        p.write_bytes(before)
    for p in [policy,libs[0].with_suffix(".units")]:
        temp=w/"withheld"
        p.rename(temp)
        assert ask()["reason"]=="E_UNIT_MISSING"
        temp.rename(p)
    actor=api.Review(source,lock,libs,policy)
    policy.write_bytes(encode(data)+b" ")
    assert actor.run(REQUEST)["result"]["reason"]=="E_SNAPSHOT"
    policy.write_bytes(encode(data))
    assert ask()==receipt
    return dict(previews=4,probes=20,asks=6,unitLabels=4,protected=1,roleMismatch=2,stale=5,missing=2,
                ticket=receipt["ticket"],reviewHash=receipt["reviewHash"],saved=False)
def replay(w):
    # Same two economic dimensions for all libraries. This is a deliberately
    # added premise, not part of the original tasks. Check every numeric site
    # against the previous editor's literal paths and signed values.
    root=PREV/"trial"
    cases=json.loads((root/"cases.json").read_bytes())["cases"]
    counts=Counter();twins=[]
    for i,c in enumerate(cases):
        folder=root/str(i)
        source,lock,libs,_=params(folder)
        ref=measured().intervals.Review(source,lock,libs)
        assert isinstance(ref.list_rows(),list)
        for j,pkg in enumerate(libs):
            tag=f"{i}-{j}"
            contract=w/(tag+".units")
            image=w/(tag+".obc")
            base=w/(tag+"-base.obc")
            orig=digest(pkg)
            raw=template(pkg,contract)
            spec=fill(raw,{" input ":"상자"," output":"원"})
            contract.write_bytes(spec.encode())
            args=("units",pkg,"--check",contract)
            if "sum"in c["kinds"]:
                call(*args,"--out",image,fail="E_UNIT_MISMATCH")
                assert not image.exists()
                counts["inconsistent"]+=1
            else:
                report=json.loads(call(*args,"--out",image))
                call("build",pkg,base,exe=PREV/"omnis.exe")
                assert image.read_bytes()==base.read_bytes()
                counts["identical"]+=1
                if j==1:call("units",libs[0],"--check",contract,fail="E_UNIT_STALE")
                sites={(x["node"],x["path"]):x for x in report["sites"]if "value"in x}
                rows=[r for r in ref.refs.values()if r["alias"]==c["names"][j]]
                legacy={(r["statement"]["id"],p):v for r in rows for p,v in zip(r["paths"],r["values"],strict=True)}
                assert {k:v["value"]for k,v in sites.items()}==legacy and len(sites)==8
                counts["literalPaths"]+=len(sites)
                if i==7 and j==c["side"]:
                    for r in rows:
                        if r["values"]==["66","66"]:
                            for k,path in enumerate(r["paths"]):
                                node=r["statement"]["id"]
                                unit=["원","원/상자"][k]
                                assert json.loads(call(*args,"--expect-unit",node,path,unit))==report
                                call(*args,"--expect-unit",node,path,["원/상자","원"][k],fail="E_UNIT_EXPECT")
                                twins.append(sites[node,path])
            assert digest(pkg)==orig
    assert len(twins)==2 and sum(counts[k]for k in ("identical","inconsistent"))==30
    return dict(counts=counts,twins=twins,suite=digest(root/"cases.json"))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    shutil.copyfile(SOURCE,OUT/SOURCE.name)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        w=Path(d);r=controls(w);print("PASS",r,flush=True)
        result=replay(w);print("PASS",result["counts"])
        save("contract-review",dict(controls=r,prior=result))
