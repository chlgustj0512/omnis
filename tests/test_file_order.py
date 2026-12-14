"""Specify an intentional change in real file order and verify it on publication."""
import argparse
from itertools import permutations
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata

from test_file_effects import ROOT, write, review, overview, file_verdict
from file_effects import read_observation, specified_order
from review_member_edit import file_hash, run
from check_file_order import check
from test_file_sites import forms


FIXTURES = ROOT/"output/file-effects-0.23"
READS = {"at":2,"before":{"event":"file-read","grant":1,"offsetRange":[0,1]},"order":"reverse"}
CLOSES = {"at":3,"before":[{"event":"file-close","grant":1},{"event":"file-close","grant":2}],"order":[2,1]}


def contract(package, **rules):
    return {"format":"omnis-file-order/1","baseRevision":json.loads(package.read_bytes())["revision"],**rules}


def suite(exe, work, out):
    pkg = FIXTURES/"score.ons"
    race = FIXTURES/"scoped-edit.ons"
    data = work/"both.bin"
    data.write_bytes(b"AA")
    file = work/"order.json"
    case_name = "기록 확인"
    extra = {"cases":FIXTURES/"cases.json","case_files":[data]}
    def score(flag="true", **options):
        return review(FIXTURES/(flag+".jsonl"),pkg,["0"],9,exe=exe,arguments=[("file",data),("value",flag)],
                      call_adapter="점수정정",**options)
    def close(**options):
        return review(FIXTURES/"scoped-edit.jsonl",race,["points"],9,exe=exe,
                      arguments=[("file",data),("file",data),("value","20")],call_adapter="apply",**options)
    rejected = []
    def reject(label, action):
        try:
            action()
        except ValueError:
            rejected.append(label)
        else:
            raise AssertionError(label)
    outputs = {}
    untouched = work/"wrong.ons"
    # Both source scopes still produce the requested points. Exactly one obeys
    # the requested I/O contract, opposite to the previous preserve-only rule.
    for kind,inspect,window,package,native_args in (
            ("read",score,READS,pkg,["--read-file",data,"--arg","true"]),
            ("close",close,CLOSES,race,["--read-file",data,"--read-file",data,"--arg","20"])):
        rule = contract(package,primary=[window])
        write(file,rule)
        previous = inspect()
        report = inspect(file_order=file)
        assert report["format"]=="omnis-member-edit-review/6"
        assert report["fileOrder"]==rule and report["fileEffectsPolicy"]=="specified-order"
        assert [k for k,v in previous["choices"].items() if v["available"]]==["single"]
        assert [k for k,v in report["choices"].items() if v["available"]]==["shared"]
        single,shared = report["choices"]["single"],report["choices"]["shared"]
        assert single["resultSha256"]==shared["resultSha256"]
        assert single["fileEffects"]["state"]=="preserved" and shared["fileEffects"]["state"]=="changed"
        assert shared["fileOrder"]["state"]=="matched" and single["fileOrder"]["state"]=="mismatch"
        bad = file_verdict(report,"single")["fileEffects"]
        assert bad["firstIndex"]==window["at"] and bad["expectedAction"]==bad["actualAction"]==kind
        key,values = ("offset",[1,0]) if kind=="read" else ("grant",[2,1])
        assert bad["changedFields"][key]==values
        assert file_verdict(report,"shared")["fileEffects"]=={"state":"matched"}
        assert inspect(file_order=file,limit=0)["review"]==report["review"]
        reject(kind+"-old-ticket",lambda:inspect(file_order=file,publish="shared",ticket=previous["review"],out=untouched))
        reject(kind+"-unchanged-order",lambda:inspect(file_order=file,publish="single",ticket=report["review"],out=untouched))
        saved = work/(kind+".ons")
        receipt = overview(inspect(file_order=file,publish="shared",ticket=report["review"],out=saved))
        assert receipt["revision"]==json.loads(saved.read_bytes())["revision"]==shared["revision"]
        trace = work/(kind+".jsonl")
        trace.write_bytes(run(exe,"trace-files",saved,"--effects",*native_args))
        root,obs = read_observation(trace,file_hash(saved),receipt["revision"])
        assert obs.digest==shared["fileOrder"]["expectedSha256"] and root==json.loads(run(exe,"result-tree",saved,*native_args))["root"]
        before = json.loads(package.read_bytes())
        assert [n["id"] for n in before["nodes"]]==[n["id"] for n in json.loads(saved.read_bytes())["nodes"]]
        image = work/(kind+".obc")
        run(exe,"build",saved,image)
        assert run(exe,"run",image,*native_args)==run(exe,"run",saved,*native_args)
        outputs[kind] = {"contract":rule,"receipt":receipt,"wrong":file_verdict(report,"single"),
                         "right":file_verdict(report,"shared"),"effects":obs.digest,"runtimeValue":root}
        if out:
            (out/(kind+".ons")).write_bytes(saved.read_bytes())
            (out/(kind+".effects.jsonl")).write_bytes(trace.read_bytes())
            write(out/(kind+"-order.json"),rule)
    case_rule = contract(pkg,cases={unicodedata.normalize("NFD",case_name):[READS]})
    write(file,case_rule)
    mixed = score("false",file_order=file,**extra)
    assert file_verdict(mixed,"single")["fileEffects"]["input"]=={"kind":"case","name":case_name}
    assert overview(mixed)["choices"]["single"]["cases"]["firstFailure"]["fileOrderMismatch"]["expected"]["operation"]["offset"]==1
    assert mixed["choices"]["shared"]["fileEffects"]["state"]=="preserved" and mixed["choices"]["shared"]["available"]
    assert mixed["choices"]["shared"]["cases"][0]["fileOrder"]["state"]=="matched"
    score("false",file_order=file,publish="shared",ticket=mixed["review"],out=work/"case.ons",**extra)
    # Same file and flag in both inputs. The unspecified supplemental case must
    # preserve its original sequence; otherwise the primary-only contract leaks.
    write(file,contract(pkg,primary=[READS]))
    conflicting = score(file_order=file,**extra)
    assert not any(c["available"] for c in conflicting["choices"].values())
    verdict = file_verdict(conflicting,"shared")["fileEffects"]
    assert verdict["state"]=="changed" and verdict["input"]=={"kind":"case","name":case_name}
    reject("preserve-unspecified-case",lambda:score(file_order=file,publish="shared",ticket=conflicting["review"],out=untouched,**extra))
    write(file,contract(pkg,primary=[READS],cases={case_name:[READS]}))
    all_ordered = score(file_order=file,**extra)
    assert file_verdict(all_ordered,"shared")["checkedInputs"]==2 and all_ordered["choices"]["shared"]["available"]
    reject("changed-contract-ticket",lambda:score(file_order=file,publish="shared",ticket=conflicting["review"],out=untouched,**extra))
    write(file,contract(pkg,primary=[READS]))
    reject("returns-only-conflict",lambda:score(file_order=file,file_effects="returns-only"))
    reject("preserve-conflict",lambda:score(file_order=file,file_effects="preserve"))
    original = score(file_order=file)
    data.write_bytes(b"AB")
    reject("changed-bytes",lambda:score(file_order=file,publish="shared",ticket=original["review"],out=untouched))
    data.write_bytes(b"AA")
    def invalid(label,rule):
        write(file,rule)
        reject(label,lambda:score(file_order=file,**extra))
    invalid("stale-revision",contract(race,primary=[READS]))
    invalid("unknown-case",contract(pkg,cases={"unlisted":[READS]}))
    invalid("missing-input",contract(pkg))
    invalid("overlap",contract(pkg,primary=[READS,READS]))
    for label,patch in (("lost-event",{"order":[1]}),("duplicate-index",{"order":[2,2]}),
                        ("bool-index",{"order":[True,2]}),("identity",{"order":[1,2]}),
                        ("bad-action",{"before":[{"event":"read"},{"event":"file-close"}]}),
                        ("wrong-origin",{"at":1}),("past-end",{"at":7}),("partial-span",{"at":4}),
                        ("wrong-file",{"before":{"event":"file-read","grant":2,"offsetRange":[0,1]}}),
                        ("bad-offset",{"before":{"event":"file-read","offsetRange":[0,True]}}),
                        ("too-long",{"before":{"event":"file-read","offsetRange":[0,2**62]}}),
                        ("unknown-property",{"before":[{"event":"file-read","typo":5},{"event":"file-read"}]})):
        invalid(label,contract(pkg,primary=[{**READS,**patch}]))
    file.write_text('{"format":1,"format":2}',encoding="utf8")
    reject("duplicate-key",lambda:score(file_order=file))
    assert not untouched.exists()
    # A changed read after the requested window is caught even after a correct
    # prefix; the expected diagnostic names the last original statement.
    raw = [json.loads(line) for line in (FIXTURES/"original.effects.jsonl").read_bytes().splitlines()]
    header = raw[0]
    reads = [r for r in raw if r["event"]=="file-read"]
    extra_read = {**reads[0],"offset":7}
    def trace(label, sequence):
        path = work/(label+".jsonl")
        lines=[r for r in raw if r["event"] in ("capture","site","file-open")]+sequence
        lines += [next(r for r in raw if r["event"]=="file-close"),
                  {**raw[-1],"fileEffects":len(sequence)+2,"fileObservations":len(sequence)}]
        path.write_text("\n".join(map(json.dumps,lines)),encoding="utf8")
        return read_observation(path,header["artifactSha256"],header["packageRevision"])[1]
    target = specified_order(trace("base-extra",[*reads,extra_read]),[READS])
    for label,seq in (("later-read",[*reversed(reads),{**extra_read,"offset":8}]),
                      ("short",list(reversed(reads))),("long",[*reversed(reads),extra_read,extra_read])):
        diff = target.compare(trace(label,seq))
        assert diff["state"]=="changed" and diff["firstDifference"]["index"]==(5 if label=="long" else 4)
    reject("indistinguishable",lambda:specified_order(trace("same",[reads[0],reads[0]]),
        [{"at":2,"before":[{"event":"file-read"},{"event":"file-read"}],"order":"reverse"}]))
    original_four = trace("four",[*reads,extra_read,{**extra_read,"offset":8}])
    more = {**READS,"at":4,"before":{"event":"file-read","offsetRange":[7,8]}}
    assert specified_order(original_four,[READS,more]).compare(trace("four-swapped",[
        *reversed(reads),{**extra_read,"offset":8},extra_read]))["state"]=="preserved"
    four_events=[*reads,extra_read,{**extra_read,"offset":8}]
    verified_permutations=0
    for positions in permutations(range(4)):
        if positions==(0,1,2,3):
            continue
        rule={"at":2,"before":[{"event":"file-read","offset":r["offset"]} for r in four_events],
              "order":[i+1 for i in positions]}
        expected_order=specified_order(original_four,[rule])
        permuted=trace("permutation",[four_events[i] for i in positions])
        assert expected_order.compare(permuted)["state"]=="preserved"
        assert expected_order.compare(original_four)["state"]=="changed"
        verified_permutations+=1
    # No selected integer or operand capture. A boolean patch between actual
    # packages changes the order in which two markers are read, with a text result.
    source = (ROOT/"examples/files/표식검사순서.omni").read_text(encoding="utf8")
    _,markers,_ = forms(exe,work,"markers",source)
    marker_rule = contract(markers,primary=[READS])
    write(file,marker_rule)
    original = json.loads(markers.read_bytes())
    direction = next(n["id"] for n in original["nodes"] if n["attributes"].get("name")=="앞부터")
    checked = work/"markers-reversed.ons"
    run(exe,"patch",markers,original["revision"],checked,direction,"value","false")
    arg = [("file",data)]
    independent = check(markers,checked,exe=exe,arguments=arg,file_order=file)
    assert independent["available"] and independent["return"]["state"]=="matched"
    assert independent["fileOrder"]["state"]=="matched" and independent["fileEffects"]["state"]=="changed"
    assert not check(markers,checked,exe=exe,arguments=arg)["available"]
    short_file=work/"short.bin"
    short_file.write_bytes(b"A")
    end_check=check(markers,checked,exe=exe,arguments=[("file",short_file)],file_order=file)
    assert end_check["available"] and end_check["fileOrder"]["state"]=="matched"
    first=end_check["fileEffects"]["firstDifference"]
    assert [first[k]["operation"]["state"] for k in ("before","after")]==["data","end"]
    same_result = json.loads(run(exe,"result-tree",markers,"--read-file",data))["root"]
    assert same_result["payload"]["payload"]["value"]=="확인 완료"
    expected = work/"expected.json"
    write(expected,same_result)
    assert check(markers,checked,exe=exe,arguments=arg,file_order=file,expected=expected)["available"]
    same_result["payload"]["payload"]["value"]="틀린 결과"
    write(expected,same_result)
    wrong_return = check(markers,checked,exe=exe,arguments=arg,file_order=file,expected=expected)
    assert not wrong_return["available"] and wrong_return["fileOrder"]["state"]=="matched"
    assert wrong_return["return"]["state"]=="mismatch"
    reject("different-package",lambda:check(markers,race,exe=exe,arguments=arg,file_order=file))
    file.write_text("[]",encoding="utf8")
    reject("invalid-contract",lambda:check(markers,checked,exe=exe,arguments=arg,file_order=file))
    write(file,marker_rule)
    if exe==(ROOT/"build/omnis.exe").resolve():
        cli=[sys.executable,"-X","utf8",ROOT/"experiments/ai_view/check_file_order.py",markers,checked,"--read-file",data]
        for more_args,code in ((["--file-order",file],0),([],1),(["--file-order",expected],2)):
            proc=subprocess.run([*cli,*more_args],capture_output=True,timeout=40)
            assert proc.returncode==code,(proc.stdout,proc.stderr)
            if code==0:
                assert json.loads(proc.stdout)==independent
        write(file,contract(pkg,primary=[READS]))
        cli=[sys.executable,"-X","utf8",ROOT/"experiments/ai_view/review_member_edit.py",FIXTURES/"true.jsonl",pkg,
             "--member","0","--new","9","--read-file",data,"--arg","true","--call-adapter","점수정정","--file-order",file]
        assert json.loads(subprocess.check_output([*cli,"--file-verdict","shared"]))==outputs["read"]["right"]
    if out:
        write(out/"case-order.json",contract(pkg,cases={case_name:[READS]}))
        write(out/"case-verdict.json",file_verdict(mixed,"single"))
        write(out/"markers-order.json",marker_rule)
        write(out/"markers-check.json",independent)
        for p in (markers,checked):
            (out/p.name).write_bytes(p.read_bytes())
    return {"runtime":file_hash(exe),"cases":outputs,"refused":rejected,"checkedMixedInputs":2,
            "outsideWindowDetected":["later-read","short","long"],"modelCalls":0,"standalone":independent["checkSha256"],
            "shortFileReadStates":[first[k]["operation"]["state"] for k in ("before","after")],
            "permutationsOfFour":verified_permutations}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path,nargs="?",default=ROOT/"build/omnis.exe")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    if args.out:
        args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        proof=suite(args.exe.resolve(),Path(tmp),args.out)
    if args.out:
        write(args.out/"verification.json",proof)
    print("PASS explicit read and close order, mixed inputs, complete observations and publication")
