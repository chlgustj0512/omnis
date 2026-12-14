"""Compare archived and current compilers, static receipts and actual file lifetimes."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import zipfile

from effect_examples import EXAMPLES, ROOT
from review_upgrade_evidence import EXE, call, sha
from source_fixture import fixed_id

PREVIOUS=ROOT/"output/upgrade-review-0.23"
FOCUS=fixed_id("effect-score/1/3")


def read(*args,exe=EXE,status=0):
    return json.loads(call(exe,*args,status=status).stdout)


def check_runtime(work,old,stage,expected_opens):
    pkg=EXAMPLES/(stage+".ons")
    lock=EXAMPLES/(stage+".lock")
    src=EXAMPLES/"안내판.omni"
    images=[]
    observations={}
    checks=0
    for index,producer in enumerate((old,EXE)):
        image=work/f"{stage}-{index}.obc"
        call(producer,"link",image,lock,src,pkg)
        images.append(image.read_bytes())
        for runner in (old,EXE):
            call(runner,"verify-link",image,lock,src,pkg)
            for label,data in (("A",b"A"),("B",b"B"),("empty",b"")):
                path=work/"input.bin"
                path.write_bytes(data)
                args=(image,"--read-file",path)
                rows=[json.loads(line) for line in call(runner,"trace-tasks",*args).stdout.splitlines()]
                result=call(runner,"run",*args).stdout.decode().strip()
                assert result==rows[-1]["value"]
                opened=[r["ticket"] for r in rows[:-1] if r["event"]=="file-open"]
                closed=[r["ticket"] for r in rows[:-1] if r["event"]=="file-close"]
                assert sorted(opened)==sorted(closed) and len(set(opened))==len(opened)==expected_opens
                sample={"value":result,"opens":len(opened),"closes":len(closed),"trace":rows}
                assert observations.setdefault(label,sample)==sample
                checks+=1
    assert images[0]==images[1]
    return {"imageSha256":sha(images[0]),"crossRuns":checks,"inputs":observations}


def report_examples(work,old):
    src=EXAMPLES/"안내판.omni"
    before=EXAMPLES/"기준.ons"
    after=EXAMPLES/"후보.ons"
    lock=EXAMPLES/"기준.lock"
    next_lock=EXAMPLES/"후보.lock"
    args=("review-upgrade",after,FOCUS,"--consumer","안내판",lock,src,before)
    prior=read(*args,exe=old)
    current=read(*args,status=1)
    assert prior["consumers"][0]["status"]=="checked" and not prior["needsReview"]
    row=current["consumers"][0]
    assert current["needsReview"] and row["status"]=="effects-changed" and not row.get("changedReferences")
    group,=row["changedEffects"]
    site,=group["sites"]
    assert site["statement"]["path"]=="1-4"
    assert src.read_bytes()[site["startByte"]:site["endByte"]].decode()=="리그::예상"
    operations=["file.open_read","file.byte_at"]
    assert [e["operation"] for e in group["added"]]==operations and not group["removed"]
    for op in group["added"]:
        assert [s["function"]["name"] for s in op["route"]]==["예상","읽기"]
    def facts(selector,lock,pkg):
        return read("effects-linked",selector,lock,src,pkg,"--summary")["effects"]
    roots=[facts("2",l,pkg) for l,pkg in ((lock,before),(next_lock,after))]
    assert roots[0]==roots[1]
    assert facts(FOCUS,lock,before)==[]
    assert facts(FOCUS,next_lock,after)==[{"operation":op,"context":"current"} for op in operations]
    runs={stage:check_runtime(work,old,stage,opens) for stage,opens in (("기준",1),("후보",2))}
    a,b=(runs[k]["inputs"] for k in ("기준","후보"))
    assert a["A"]["value"]==b["A"]["value"]==a["B"]["value"]==a["empty"]["value"]
    assert "있음(65)" in a["A"]["value"] and "있음(66)" in b["B"]["value"] and "없음" in b["empty"]["value"]
    return {"previousReport":prior,"currentReport":current,"entryEffectPairs":roots[0],"buildAndRun":runs}


def measure_views(work):
    sys.path.insert(0,str(ROOT/"experiments/ai_view"))
    from benchmark import Counts, measure
    from compare import wire
    counts=Counts()
    args=["effects-linked","2","examples/effects/후보.lock","examples/effects/안내판.omni","examples/effects/후보.ons"]
    def exchange(options):
        # Use a portable JSON request; hashes and package revisions live in every response.
        cmd=args+options
        return {"argv":cmd,"reply":read(*cmd)}
    full=exchange([])
    brief=exchange(["--summary"])
    pairs=brief["reply"]["effects"]
    assert pairs==[{k:v for k,v in e.items() if k!="route"} for e in full["reply"]["effects"]]
    details=[exchange(["--route",e["operation"],e["context"]]) for e in pairs]
    assert [d["reply"]["effects"][0] for d in details]==full["reply"]["effects"]
    pick=next(d for d in details if d["reply"]["filter"]["operation"]=="file.open_read")
    variants={"allAtOnce":[full],"operationsOnly":[brief],"knownReadRoute":[pick],
              "summaryThenReadRoute":[brief,pick],"summaryThenEveryRoute":[brief,*details]}
    scale={}
    for size in (3,24,97):
        src=work/f"chain-{size}.omni"
        lines=[]
        for index in range(1,size+1):
            lines.extend((f"{index} function f{index}",f"{index}-1 input src type:file.source",
                          f"{index}-2 output result<option<integer>,file.error>"))
            if index<size:
                lines.append(f"{index}-3 return f{index+1}(src)")
            else:
                lines.extend((f"{index}-3 const r value:propagate(file.open_read(src))",
                              f"{index}-4 return file.byte_at(r,0)"))
        src.write_bytes(("\n".join(lines)+"\n").encode())
        records={}
        for mode,options in (("full",[]),("summary",["--summary"]),("oneRoute",["--route","file.byte_at","current"])):
            samples=[]
            for _ in range(3):
                packet,metric=measure(lambda:read("effects",src,"1",*options))
                samples.append(metric)
            records[mode]={"packet":packet,"samples":samples,"replyTokens":counts(wire(packet))}
        expected=records["full"]["packet"]["effects"]
        assert [e["operation"] for e in expected]==["file.open_read","file.byte_at"]
        assert all(len(e["route"])==size for e in expected)
        assert records["oneRoute"]["packet"]["effects"]==expected[1:]
        opened=read("effects",src,"1","--route","file.open_read","current")
        assert opened["effects"]+records["oneRoute"]["packet"]["effects"]==expected
        assert records["summary"]["packet"]["effects"]==[{k:v for k,v in e.items() if k!="route"} for e in expected]
        for record in records.values():
            assert record.pop("packet")["sourceTextSha256"]==sha(src.read_bytes())
        scale[str(size)]={"sourceSha256":sha(src.read_bytes()),"sourceBytes":src.stat().st_size,"modes":records}
    return {"tokenizers":["o200k_base","cl100k_base","qwen"],"exchangeForms":variants,"chainScale":scale,
            "serializedTokens":{key:counts(wire(messages)) for key,messages in variants.items()}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    out=parser.parse_args().out
    out.mkdir(parents=True,exist_ok=True)
    def inputs():
        return {p.name:sha(p.read_bytes()) for p in sorted(EXAMPLES.iterdir()) if p.is_file()}
    snapshots=inputs()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        work=Path(temp)
        old=work/"previous.exe"
        with zipfile.ZipFile(PREVIOUS/"trial-runtime.zip") as z:
            old.write_bytes(z.read("build/omnis.exe"))
        old_sha=sha(old.read_bytes())
        assert old_sha==json.loads((PREVIOUS/"manifest.json").read_bytes())["executable"]
        results=report_examples(work,old)
        protocol=measure_views(work)
    results.update(executable=sha(EXE.read_bytes()),previousExecutable=old_sha,
                   inputHashes=snapshots,protocol=protocol)
    assert inputs()==snapshots
    (out/"verification.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf8")
    print("Two compiler generations, 24 cross-runs, lossless report views and source hashes verified.")


if __name__=="__main__":
    main()
