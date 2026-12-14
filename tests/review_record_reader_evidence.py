"""Compare record field ownership with actual traces from two compiler generations."""
import argparse
import itertools
import json
from pathlib import Path
import tempfile
import zipfile

from review_reader_evidence import fixture as scalar_fixture
from review_upgrade_evidence import EXE,ROOT,call,sha
from source_fixture import pin
from test_file_handoff import branches
from test_files import fn

DIR=ROOT/"output/reader-review-0.23"
SAMPLE=ROOT/"examples/files/보관함인계.omni"
TRANSFER="const fresh value:propagate(file.move_read(before.inner.primary,받을곳))"
NEW_INNER="record.copy(shown.inner,primary:fresh)"
SWAPPED="record.copy(shown.inner,primary:spare,spare:original)"
ACTIONS={"keep":["const same value:1"],"move":[TRANSFER],
         "replace":[TRANSFER,"set target:shown value:record.copy(shown,inner:"+NEW_INNER+")"],
         "rotate":[TRANSFER,"set target:shown value:record.copy(shown,inner:"+SWAPPED+")"]}


def finish(body,read):
    tail=scalar_fixture("keep","keep","alias").split("2 함수 받을구역",1)[1]
    start=["const original value:propagate(file.open_read(원본))","const spare value:propagate(file.open_read(원본))"]
    end=branches(f"file.byte_at({read},0)",("실패(e)",["return ok(file.error_code(e))"]),("성공(v)",['return ok("읽음")']))
    records="5 record Pair\n5-1 field primary type:file.reader\n5-2 field spare type:file.reader\n6 record Chest\n6-1 field inner type:Pair\n"
    return fn(1,"넘긴뒤확인",[("원본","file.source"),("받을곳","file.receiver")],"result<text,file.error>",start+body+[end])+"2 함수 받을구역"+tail+records


def source(yes,no,field):
    body=["const before value:Chest(inner:Pair(primary:original,spare:spare))","var shown type:Chest value:before"]
    branch="if isA(propagate(file.byte_at(spare,0)))"
    for i,action in enumerate((yes,no),1):
        branch+=f"\n@-{i} "+("then" if i==1 else "else")
        for j,op in enumerate(ACTIONS[action],1):
            branch+=f"\n@-{i}-{j} "+op
    return finish(body+[branch],"shown.inner."+field)


def selected_source(moves,target):
    body=["const a value:Pair(primary:original,spare:spare)","const b value:Pair(primary:spare,spare:original)",
          "var x type:Pair value:a","var y type:Pair value:b",
          "if isA(propagate(file.byte_at(spare,0)))\n@-1 then\n@-1-1 const n value:0\n@-2 else\n@-2-1 set target:x value:b\n@-2-2 set target:y value:a"]
    body.extend(f"const fresh{i} value:propagate(file.move_read({name}.primary,받을곳))" for i,name in enumerate(moves))
    return finish(body,target+".primary")


def previous_receipt(exe,raw):
    return json.loads(call(exe,"review-readers",raw).stdout)


def compare_case(work,old,name,body,flags,move_counts):
    raw=work/(name+".omni")
    raw.write_bytes(pin(body,"record-readers/"+name,1,True).encode())
    old_review=previous_receipt(old,raw)
    assert not old_review["findings"] and not old_review["conditional"]
    images=[]
    for executable,label in ((old,"previous"),(EXE,"current")):
        image=work/(name+label+".obc")
        call(executable,"build",raw,image); images.append(image.read_bytes())
    assert images[0]==images[1]
    outcomes={}
    for label,dead,moves in zip("AB",flags,move_counts,strict=True):
        traces=[]
        for runner in (old,EXE):
            res=call(runner,"trace-tasks",image,"--read-file",work/(label+".bin"))
            traces.append([json.loads(line) for line in res.stdout.splitlines()])
        assert traces[0]==traces[1]
        events=[r["event"] for r in traces[0][:-1]]
        assert events.count("file-open")==events.count("file-close")==2
        assert events.count("file-move")==moves
        value=traces[0][-1]["value"]
        assert value=='성공(성공("'+("expired" if dead else "읽음")+'"))'
        outcomes[label]={"trace":traces[0],"expired":dead}
    key="always" if all(flags) else "sometimes" if any(flags) else "never"
    review=json.loads(call(EXE,"review-readers",raw,status=int(key=="always")).stdout)
    assert (len(review["findings"]),len(review["conditional"]))==(int(key=="always"),int(key=="sometimes")),name
    return {"name":name,"group":key,"sourceSha256":sha(raw.read_bytes()),"sameBytecodeSha256":sha(images[0]),
            "previous":old_review,"current":review,"outcomes":outcomes}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    out=parser.parse_args().out; out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        work=Path(temp); old=work/"previous.exe"
        with zipfile.ZipFile(DIR/"trial-runtime.zip") as z: old.write_bytes(z.read("build/omnis.exe"))
        old_sha=sha(old.read_bytes()); assert old_sha==json.loads((DIR/"manifest.json").read_bytes())["executable"]
        for ch in "AB": (work/(ch+".bin")).write_bytes(ch.encode())
        cases=[]
        for yes,no,field in itertools.product(ACTIONS,ACTIONS,("primary","spare")):
            flags=[(a,field) in (("move","primary"),("rotate","spare")) for a in (yes,no)]
            case=compare_case(work,old,f"{yes}-{no}-{field}",source(yes,no,field),flags,[int(a!="keep") for a in (yes,no)])
            for hit in case["current"]["findings"]+case["current"]["conditional"]:
                assert [x["name"] for x in hit["fields"]]==["inner",field]
                assert [c["site"]["path"] for c in hit["transfers"]]==[f"1-8-{i}-1" for i,v in enumerate(flags,1) if v]
                assert all([x["name"] for x in c["fields"]]==["inner","primary"] for c in hit["transfers"])
            cases.append(case)
        for moves,target,flags in ((["a"],"x",[True,False]),(["x"],"a",[True,False]),(["x"],"x",[True,True]),
                                  (["x"],"y",[False,False]),(["a","b"],"x",[True,True])):
            case=compare_case(work,old,"selected-"+"".join(moves)+"-"+target,selected_source(moves,target),flags,[len(moves)]*2)
            for hit in case["current"]["findings"]+case["current"]["conditional"]:
                assert [x["name"] for x in hit["fields"]]==["primary"]
                assert {c["site"]["path"] for c in hit["transfers"]}=={f"1-{11+i}" for i in range(len(moves))}
            cases.append(case)
        groups={key:sum(c["group"]==key for c in cases) for key in ("always","sometimes","never")}
        assert groups=={"always":4,"sometimes":14,"never":19}
        sample={}
        for field in ("이전.주표","이후.주표","이전.예비표","이후.예비표"):
            raw=work/(field+".omni")
            raw.write_bytes(SAMPLE.read_bytes().replace("바이트읽기(이전.주표".encode(),("바이트읽기("+field).encode()))
            old_r=previous_receipt(old,raw); assert not old_r["findings"] and not old_r["conditional"]
            new_r=json.loads(call(EXE,"review-readers",raw,status=int(field=="이전.주표")).stdout)
            values=[call(run,"run",raw,"--read-file",work/"A.bin").stdout.decode().strip() for run in (old,EXE)]
            assert values[0]==values[1]=='성공(성공("'+("expired" if field=="이전.주표" else "읽음")+'"))'
            sample[field]={"current":new_r,"value":values[0]}
        # Recheck the archived scalar diagnostics, including location and both sets of witnesses.
        historical=json.loads((DIR/"verification.json").read_bytes())
        for case in historical["cases"]:
            yes,no,name=case["case"].split("-")
            raw=work/"scalar.omni"
            raw.write_bytes(pin(scalar_fixture(yes,no,name),"reader-bounded/"+case["case"],1,True).encode())
            assert sha(raw.read_bytes())==case["sourceSha256"]
            for exe in (EXE,old):
                report=json.loads(call(exe,"review-readers",raw,status=int(bool(case["findings"]))).stdout)
                assert all(report[k]==case[k] for k in ("findings","conditional"))
    result={"executable":sha(EXE.read_bytes()),"previousExecutable":old_sha,"sampleSha256":sha(SAMPLE.read_bytes()),
            "sample":sample,"groups":groups,"previousEmpty":len(cases),"crossRuntimeTraces":len(cases)*4,
            "scalarReportsRechecked":len(historical["cases"]),"cases":cases}
    (out/"verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("Verified 37 record programs, 148 traces, four sample reads and 32 earlier scalar reports.",groups)


if __name__=="__main__":
    main()
