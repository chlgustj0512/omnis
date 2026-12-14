"""Compare two bounded Omnis paths using the same lexer, executable, inputs and output schema."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tempfile

from review_fold_file import sample
from test_source_lexer import ROOT, run
from source_tokens import ENTRIES, EXE, body_check, source_bytes


def main():
    target=ROOT/"output/source-lexer-0.23/costs.json"
    records={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        work=Path(temp)
        program, image, body=(work/n for n in ("비교.omni","비교.obc","body"))
        program.write_bytes(source_bytes()+b"\n"+(ROOT/"tests/lexer_whole.omni").read_bytes())
        run([EXE,"build",program,image])
        for key,content in (("name",'함수(function) "Cafe\\u0301"'.encode()),("list",b"return ["+b"1,"*300+b"2]"),
                            ("8191",b"return "+b","*8190),("one-long-string",b'return "'+b'x'*32768+b'"')):
            body.write_bytes(content)
            modes={"whole":["글자분석::모두시작","글자분석::모두읽기","글자분석::모두완료"],"stream":ENTRIES}
            rows={k:[] for k in modes}
            for repeat in range(3):
                successful=[]
                for mode in (modes if repeat%2==0 else reversed(modes)):
                    args=[EXE,"fold-file",image,*modes[mode],"--read-file",body,"--require-ok"]
                    code,out,err,stats=sample(args)
                    if code==0:
                        value=json.loads(out)["root"]
                        assert value["tag"]=="ok"
                        successful.append(value)
                        stats["status"]="ok"
                    else:
                        assert code==3 and b"E_RESOURCE" in err, (key,mode,code,err)
                        stats["status"]="E_RESOURCE"
                    rows[mode].append(stats)
                if len(successful)==2:
                    assert successful[0]==successful[1]
            record={"bytes":len(content),"sha256":sha256(content).hexdigest(),"paths":{}}
            for mode,tests in rows.items():
                assert len({r["status"] for r in tests})==1
                record["paths"][mode]={"runs":tests,"status":tests[0]["status"],"medianMs":median(r["ms"] for r in tests),
                         "medianPeakWorkingSetBytes":median(r["peakWorkingSet"] for r in tests)}
            records[key]=record
        assert records["8191"]["paths"]["stream"]["status"]=="ok" and records["8191"]["paths"]["whole"]["status"]=="E_RESOURCE"
        limited=body_check(image,body)
        assert limited=={"status":"error","code":"E_RESOURCE","stage":"lexer-runtime"}
    target.write_text(json.dumps({"comparison":"same Omnis program; only fold callbacks change",
                      "sourceSha256":sha256(source_bytes()).hexdigest(),"files":records},indent=2),encoding="utf8")
    print("PASS 24 fresh processes, byte and time scopes, matching complete outputs and runtime-limit receipt")


if __name__=="__main__":
    main()
