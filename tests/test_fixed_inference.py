"""Compare the fixed-width receiver query with checked source, execution and exact bounds."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

from test_source_inference import RECORDS, ROW, ROOT, EXE, ENGINE, check_positive, inspect_via, match
from source_bindings import BINDER, SourceIndex, facts, native
from source_inference import TypeQuery


def via_result(expr):
    return ("1 function main\n1-1 output integer\n1-2 match "+expr+"\n"
            "1-2-1 case ok(n)\n1-2-1-1 match [R(score:3)][integer.widen(n)]\n"
            "1-2-1-1-1 case some(v)\n1-2-1-1-1-1 return v.score\n"
            "1-2-1-1-2 case none\n1-2-1-1-2-1 return 0\n1-2-2 case err(e)\n"
            "1-2-2-1 return -7\n"+RECORDS)


def program(expr, checked):
    if checked:
        return via_result(expr),"1-2-1-1-1-1"
    return match(f"[R(score:3)][{expr}]"),ROW


def boundary_matrix(exe, work):
    """Use the actual syntax type table and Omnis inference steps, plus a separate C check per literal."""
    file = work/"widths.omni"
    probe = work/"one-literal.omni"
    groups = [(name,w) for w in range(1,65) for name in ("signed","unsigned")]
    tables = []
    for start in range(0,len(groups),8):
        chunk = groups[start:start+8]
        file.write_text(RECORDS+"".join(
            f"{i} function f{i}\n{i}-1 output {name}<{w}>\n{i}-2 return 0\n"
            for i,(name,w) in enumerate(chunk,4)),encoding="utf8")
        index = SourceIndex(facts([file]),[file])
        query_work = work/f"batch-{start}"
        query_work.mkdir()
        q = TypeQuery(index,{},exe,BINDER,query_work)
        record = index.path[0,"2"]
        sequence = q.step("literal",[q.known(record.type_key)])
        tests = []
        for name,w in chunk:
            t = f"{name}<{w}>"
            low = -(1<<(w-1)) if name=="signed" else 0
            high = low+(1<<w)-1
            row = {"type":t,"cases":[]}
            tables.append(row)
            for n in (low-1,low,high,high+1):
                fixed = q.step("fixed-literal",value=q.by_spelling[t],fields=[n])
                widened = q.step("widen",[fixed],q.by_spelling["integer"])
                selected = q.step("some",[q.step("list-at",[sequence,widened])])
                tests.append((selected,low<=n<=high))
                probe.write_text(f"1 function main\n1-1 output {t}\n1-2 return {t}.of({n})\n",encoding="utf8")
                proc = subprocess.run([exe,"check",probe],capture_output=True,timeout=10)
                assert (proc.returncode==0 if low<=n<=high else
                        proc.returncode==2 and b"E_RANGE" in proc.stderr),(t,n,proc.stderr)
                row["cases"].append([str(n),low<=n<=high])
        answers = q.evaluate()
        for pos,valid in tests:
            assert answers[pos-1]==(record.number if valid else -1),(chunk,pos,valid,answers[pos-1])
    return tables


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exe",nargs="?",type=Path,default=EXE)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--matrix",action="store_true")
    args = parser.parse_args()
    exe = args.exe.resolve()
    positive = {
        "integer.widen(unsigned<8>.reinterpret(0b00000001))":3,
        "정수(integer).넓히기(widen)(무부호정수<8>.만들기(+(01)))":3,
        "integer.widen(unsigned<8>.wrap(257))":3,
        "integer.widen(signed<1>.of(-(0)))+1":3,
        "integer.widen(unsigned<8>.saturate(999))-254":3,
        "integer.widen(unsigned<64>.of(18446744073709551615))-18446744073709551614":3,
        "integer.widen(signed<64>.of(-9223372036854775808))+9223372036854775809":3,
        "integer.widen(unsigned<8>.wrap_add(255,2))":3,
        "integer.widen(unsigned<8>.wrap_sub(0,255))":3,
        "integer.widen(unsigned<8>.wrap_mul(3,171))":3,
        "integer.widen(signed<8>.saturate_add(127,1))-126":3,
        "integer.widen(signed<8>.saturate_sub(-128,1))+129":3,
        "integer.widen(signed<8>.saturate_mul(64,2))-126":3,
        "integer.widen(+unsigned<8>.wrap(signed<16>.of(257)))":3,
    }
    results = {"unsigned<8>.checked(1)":3,"unsigned<8>.checked(256)":-7,
               "signed<8>.of(127)+1":-7,"1+unsigned<8>.of(0)":3,
               "1-signed<8>.of(0)":3,"signed<8>.of(1)*1":3,
               "-signed<8>.of(-1)":3,"-signed<8>.of(-128)":-7}
    invalid = [
        ("integer.widen(1)",False,"E_TYPE"),("integer.widen(0b00000001)",False,"E_TYPE"),
        ("integer.widen(unsigned<8>.checked(1))",False,"E_TYPE"),
        ("integer.widen(unsigned<8>.of(256))",False,"E_RANGE"),
        ("integer.widen(unsigned<8>.of(-1))",False,"E_RANGE"),
        ("integer.widen(unsigned<8>.of(1+0))",False,"E_TYPE"),
        ("integer.widen(unsigned<8>.of(-(-1)))",False,"E_TYPE"),
        ("integer.widen(unsigned<8>.of(1e0))",False,"E_TYPE"),
        ("integer.widen(unsigned<64>.of(999999999999999999999999999999))",False,"E_RANGE"),
        ("integer.widen(unsigned<8>.wrap(1/2))",False,"E_TYPE"),
        ("integer.widen(unsigned<8>.saturate(true))",False,"E_TYPE"),
        ("integer.widen(unsigned<8>.wrap_add(signed<8>.of(1),0))",False,"E_TYPE"),
        ("integer.widen(unsigned<8>.saturate_sub(1,257))",False,"E_RANGE"),
        ("signed<8>.of(1)+unsigned<8>.of(1)",True,"E_TYPE"),
        ("unsigned<8>.of(1)*unsigned<16>.of(1)",True,"E_TYPE"),
        ("unsigned<8>.of(1)/1",True,"E_TYPE"),
        ("unsigned<8>.of(1)+256",True,"E_RANGE"),
        ("(1+0)+unsigned<8>.of(1)",True,"E_TYPE"),
    ]
    report = {"runtime":sha256(exe.read_bytes()).hexdigest(),"engine":sha256(ENGINE.read_bytes()).hexdigest(),
              "valid":{},"invalid":{}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        file=work/"source.omni"
        for checked,group in ((False,positive),(True,results)):
            for expr,expected in group.items():
                source,row = program(expr,checked)
                file.write_text(source,encoding="utf8")
                try:
                    report["valid"][expr]=check_positive(exe,[file],row,expected)
                except Exception as exc:
                    raise AssertionError(expr) from exc
        for expr,checked,code in invalid:
            source,row = program(expr,checked)
            file.write_text(source,encoding="utf8")
            _,fields,_,answers = inspect_via(exe,[file],row)
            u,=fields
            assert answers[u.key]=={"state":"E_TYPE","node":0},(expr,answers[u.key])
            proc = subprocess.run([exe,"check",file],capture_output=True)
            assert proc.returncode==2 and f" {code}:".encode() in proc.stderr,(expr,proc.stderr)
            report["invalid"][expr]={"query":"E_TYPE","compiler":code}
        src=ROOT/"examples/numbers/점수위치.omni"
        pkg,image=work/"sample.ons",work/"sample.obc"
        native([exe,"pack",pkg,src])
        native([exe,"build",pkg,image])
        report["paths"]={}
        for name,value in (("main","3"),("범위확인",'실패("E_RANGE")'),("끝에서멈춤","255")):
            outcomes=[native([exe,"run",p,name]).decode().strip() for p in (src,pkg,image)]
            assert outcomes==[value]*3,outcomes
            report["paths"][name]=outcomes
        if args.matrix:
            report["widths"]=boundary_matrix(exe,work)
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(report["valid"]),"valid,",len(invalid),"invalid,",len(report.get("widths",[])),"width/sign pairs")


if __name__=="__main__":
    main()
