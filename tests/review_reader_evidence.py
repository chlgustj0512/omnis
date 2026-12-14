"""Compare definite static findings against both reachable arms of bounded ownership programs."""
import argparse
import itertools
import json
from pathlib import Path
import tempfile
import zipfile

from review_upgrade_evidence import EXE, ROOT, call, sha
from source_fixture import pin
from test_file_handoff import branches
from test_files import fn

SAMPLE=ROOT/"examples/files/옛표검토.omni"
OLD=ROOT/"output/effect-review-0.23"
ACTIONS={"keep":"const unused value:1","move":"const given value:propagate(file.move_read(saved,받을곳))",
         "adopt":"set target:saved value:propagate(file.move_read(saved,받을곳))","switch":"set target:saved value:spare"}


def fixture(yes,no,target,guard=False):
    flag=fn(4,"isA",[("v","option<integer>")],"boolean",[
        "match v\n@-1 case pattern:없음\n@-1-1 return false\n@-2 case pattern:있음(b)\n@-2-1 return b = 65"])
    tail=SAMPLE.read_text(encoding="utf8").split("\n2 함수 받을구역",1)[1]
    body=["const original value:propagate(file.open_read(원본))","const spare value:propagate(file.open_read(원본))",
          "var saved type:file.reader value:original","const alias value:saved"]
    condition="isA(propagate(file.byte_at(spare,0)))"
    read=branches(f"file.byte_at({target},0)",("실패(e)",["return ok(file.error_code(e))"]),("성공(v)",['return ok("읽음")']))
    if guard:
        body.append("const choose value:"+condition); condition="choose"
        read='if choose\n@-1 then\n@-1-1 return ok("건너뜀")\n@-2 else\n@-2-1 '+read.replace("@","@-2-1")
    body.extend(["if "+condition+"\n@-1 then\n@-1-1 "+ACTIONS[yes]+"\n@-2 else\n@-2-1 "+ACTIONS[no],read])
    return fn(1,"넘긴뒤확인",[("원본","file.source"),("받을곳","file.receiver")],"result<text,file.error>",body)+"2 함수 받을구역"+tail+flag


def check_cases(work,previous):
    all_cases=[]
    groups={"always":0,"sometimes":0,"never":0}
    byte_inputs={}
    for ch in "AB":
        path=work/(ch+".bin"); path.write_bytes(ch.encode()); byte_inputs[ch]=path
    for yes,no,target in itertools.product(ACTIONS,ACTIONS,("saved","alias")):
        name=f"{yes}-{no}-{target}"
        raw=work/(name+".omni")
        raw.write_bytes(pin(fixture(yes,no,target),"reader-bounded/"+name,1,True).encode())
        expired=[action=="move" or (action=="adopt" and target=="alias") for action in (yes,no)]
        key="always" if all(expired) else "sometimes" if any(expired) else "never"
        groups[key]+=1
        report=json.loads(call(EXE,"review-readers",raw,status=int(all(expired))).stdout)
        found=report["findings"]
        assert len(found)==int(all(expired)),name
        possible=report["conditional"]
        assert len(possible)==int(key=="sometimes"),name
        if found or possible:
            item,=found or possible
            assert item["binding"]["name"]==target and item["operation"]=="file.byte_at"
            assert [s["site"]["path"] for s in item["transfers"]]==[f"1-8-{i}-1" for i,dead in enumerate(expired,1) if dead]
        images=[]
        for flavor,compiler in (("old",previous),("current",EXE)):
            image=work/(name+flavor+".obc")
            call(compiler,"build",raw,image)
            images.append(image.read_bytes())
        assert images[0]==images[1]
        outcomes={}
        for (ch,data),expect_dead,action in zip(byte_inputs.items(),expired,(yes,no),strict=True):
            expect='성공(성공("'+("expired" if expect_dead else "읽음")+'"))'
            traces=[]
            for runner in (previous,EXE):
                rows=[json.loads(line) for line in call(runner,"trace-tasks",image,"--read-file",data).stdout.splitlines()]
                traces.append(rows)
            assert traces[0]==traces[1] and traces[0][-1]["value"]==expect
            events=[r["event"] for r in traces[0][:-1]]
            assert events.count("file-open")==events.count("file-close")==2
            assert events.count("file-move")==int(action in ("move","adopt"))
            outcomes[ch]={"value":expect,"trace":traces[0]}
        all_cases.append({"case":name,"group":key,"sourceSha256":sha(raw.read_bytes()),"bytecodeSha256":sha(images[0]),
                          "findings":found,"conditional":possible,"executions":outcomes})
    assert groups=={"always":5,"sometimes":14,"never":13}
    return groups,all_cases


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    out=parser.parse_args().out; out.mkdir(parents=True,exist_ok=True)
    before=sha(SAMPLE.read_bytes())
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d); prev=work/"previous.exe"
        with zipfile.ZipFile(OLD/"trial-runtime.zip") as z:
            prev.write_bytes(z.read("build/omnis.exe"))
        old_hash=sha(prev.read_bytes())
        assert old_hash==json.loads((OLD/"manifest.json").read_bytes())["executable"]
        assert b"review-readers" not in call(prev,"--help").stdout
        groups,cases=check_cases(work,prev)
        guard=work/"correlated.omni"
        guard.write_bytes(fixture("move","keep","alias",guard=True).encode())
        guarded=json.loads(call(EXE,"review-readers",guard).stdout)
        assert not guarded["findings"] and len(guarded["conditional"])==1
        guarded_values={ch:call(EXE,"run",guard,"--read-file",work/(ch+".bin")).stdout.decode().strip() for ch in "AB"}
        assert list(guarded_values.values())==['성공(성공("건너뜀"))','성공(성공("읽음"))']
        samples={}
        fixed=work/"fixed.omni"
        fixed.write_bytes(SAMPLE.read_bytes().replace("바이트읽기(사본".encode(),"바이트읽기(새표".encode()))
        for label,source in (("stale",SAMPLE),("fresh",fixed)):
            report=json.loads(call(EXE,"review-readers",source,status=int(label=="stale")).stdout)
            values=[call(x,"run",source,"--read-file",ROOT/"examples/files/인사.txt").stdout.decode().strip() for x in (prev,EXE)]
            assert values[0]==values[1]=='성공(성공("'+("expired" if label=="stale" else "읽음")+'"))'
            samples[label]={"report":report,"value":values[0]}
    assert sha(SAMPLE.read_bytes())==before
    evidence={"executable":sha(EXE.read_bytes()),"previousExecutable":old_hash,"sampleSha256":before,
              "samples":samples,"groups":groups,"generatedPrograms":len(cases),"crossRuntimeTraces":4*len(cases),"cases":cases,
              "correlatedCondition":{"source":guard.name,"sourceText":fixture("move","keep","alias",guard=True),
                                     "report":guarded,"values":guarded_values}}
    (out/"verification.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf8")
    print(groups,len(cases),"programs;",4*len(cases),"trace executions; identical bytecode across both compilers")


if __name__=="__main__":
    main()
