"""Compare Omnis receiver inference with checked declarations, execution and actual structural edits."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from source_fixture import pin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"experiments/ai_view"))
from source_bindings import BINDER, BRIDGE, EXE, SourceIndex, facts, inspect, native
from source_inference import ENGINE


RECORDS = "2 record R\n2-1 field score type:integer\n3 record S\n3-1 field score type:integer\n"
EXAMPLE = ROOT/"examples/collections/기록명단.omni"
ROW = "1-2-1-1"
RESULT_ROW = "1-4-1-1-1"


def match(expr, pattern="some(v)", read="v.score", other="none", records=RECORDS):
    return ("1 function main\n1-1 output integer\n1-2 match "+expr+"\n1-2-1 case "+pattern+
            "\n1-2-1-1 return "+read+"\n1-2-2 case "+other+"\n1-2-2-1 return 0\n"+records)


def nested_list(expr):
    leaf = ("1-2-1-1 match items[1]\n1-2-1-1-1 case some(v)\n1-2-1-1-1-1 return v.score\n"
            "1-2-1-1-2 case none\n1-2-1-1-2-1 return 0")
    return match(expr,"some(items)").replace("1-2-1-1 return v.score",leaf)


def nested_result(items,prelude=""):
    return ("1 function main\n1-1 output integer\n1-2 var total type:integer value:0\n"+prelude+
            f"1-4 loop mode:each name:outcome items:[{items}]\n1-4-1 match outcome\n"
            "1-4-1-1 case ok(v)\n1-4-1-1-1 set target:total value:total+v.score\n"
            "1-4-1-2 case err(e)\n1-4-1-2-1 set target:total value:total\n1-5 return total\n"+RECORDS)


def inspect_via(exe,files,path):
    idx = SourceIndex(facts(files),files)
    node = idx.path[0,path].number
    all_fields = [u for u in idx.uses[node] if u.role=="field"]
    baseline = idx.resolve([node],exe,infer=False)
    answers = idx.resolve([node],exe)
    return idx,all_fields,baseline,answers


def check_positive(exe,files,path,expected):
    idx,fields,before,after = inspect_via(exe,files,path)
    assert fields
    checked = {tuple(r[3:6]):r[-1] for r in facts(files,oracle=True) if r[0]=="use" and r[1]==fields[0].statement and r[6]=="field"}
    assert {tuple((u.begin,u.label_end,u.end)) for u in fields}==checked.keys()
    for u in fields:
        assert after[u.key]=={"state":"found","node":checked[u.begin,u.label_end,u.end]},(files,path,u,after[u.key])
    assert int(native([exe,"run",*files]))==expected
    return {"before":[before[u.key]["state"] for u in fields],
            "after":[[idx.nodes[after[u.key]["node"]].file,idx.nodes[after[u.key]["node"]].path] for u in fields],
            "output":expected}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("exe",nargs="?",type=Path,default=EXE)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    exe=args.exe.resolve()
    r,s="R(score:3)","S(score:7)"
    valid = {
        "single":(match(f"list.at([{r}],1)"),ROW,3),
        "constructor-and-return":(match(f"[make(),({r})][2]",records=RECORDS+"4 function make\n4-1 output R\n4-2 return R(score:8)\n"),ROW,3),
        "typed-empty":(match("list<R>.of()[1]"),ROW,0),
        "typed-list":(match(f"list<R>.of({r})[1]"),ROW,3),
        "untyped-of":(match(f"list.of({r})[1]"),ROW,3),
        "append-empty":(match(f"list.append([],{r})[1+0]"),ROW,3),
        "typed-array":(match(f"array.at(array<R,2>.of({r},R(score:8)),1)"),ROW,8),
        "array-to-list":(match(f"array.to_list(array<R,1>.of({r}))[1]"),ROW,3),
        "arithmetic-index":(match(f"[{r}][(3%2)^(1)]"),ROW,3),
        "fixed-width-index":(match(f"[{r}][integer.widen(unsigned<8>.of(1))]"),ROW,3),
        "array-fixed-offset":(match(f"list.of(array.get(array<R,1>.of({r}),0))[1]"),ROW,3),
        "alias":(EXAMPLE.read_text(encoding="utf8"),"3-6-1-1",21),
        "each":(EXAMPLE.read_text(encoding="utf8"),"3-5-1",21),
    }
    for key,expr,expected in (("replace",f"list.replace([{r}],1,R(score:6))",6),
                              ("empty-nested",f"[[],[{r}]][2]",3),
                              ("empty-nested-last",f"[[{r}],[]][1]",3),
                              ("typed-nested-array",f"array.at(array<list<R>,1>.of([{r}]),0)",3)):
        valid[key]=(nested_list(expr),"1-2-1-1-1-1",expected)
    # A nested pattern must cover the missing branch in the inner option.
    for key,expr in (("none-first",f"[none,some({r})][2]"),("none-last",f"[option<R>.some({r}),none][1]"),
                     ("lookup-sibling",f"[list.at([],1),some({r})][2]"),
                     ("lookup-sibling-reversed",f"[some({r}),list.at([],1)][1]")):
        code=match(expr,"some(some(v))").replace("1-2-2 case none","1-2-3 case some(none)\n1-2-3-1 return 0\n1-2-2 case none")
        valid[key]=(code,ROW,3)
    valid["result-err"]=(match(f'result<text,R>.err({r})',"err(v)",other="ok(message)"),ROW,3)
    valid["result-anchor-last"]=(nested_result(f'ok({r}),err("사유"),result<R,text>.ok({r})'),RESULT_ROW,6)
    valid["result-anchor-first"]=(nested_result(f'result<R,text>.err("사유"),result.ok({r})'),RESULT_ROW,3)
    contextual = match("list<option<R>>.of(list.at([],1))[1]","some(some(v))").replace(
        "1-2-2 case none","1-2-3 case some(none)\n1-2-3-1 return 0\n1-2-2 case none")
    valid["nested-expected-type"]=(contextual,ROW,0)
    valid["chained-fields"]=(match("list.at([Outer(card:R(score:4))],1)",read="v.card.score",
                            records=RECORDS+"4 record Outer\n4-1 field card type:R\n"),ROW,4)
    invalid = {
        "mixed-right":(match(f"[{r},{s}][1]"),"E_TYPE","E_TYPE"),
        "mixed-left":(match(f"[{s},{r}][2]"),"E_TYPE","E_TYPE"),
        "wrong-index":(match(f'[{r}]["1"]'),"E_TYPE","E_TYPE"),
        "numeric-member":(match("[1,2.0][1]"),"E_TYPE","E_TYPE"),
        "wrong-array-length":(match(f"array.at(array<R,2>.of({r}),0)"),"E_TYPE","E_ARRAY_SIZE"),
        "no-evidence":(match("[][1]"),"requires-type","E_TYPE"),
        "typed-mismatch":(match(f"list<R>.of({s})[1]"),"E_TYPE","E_TYPE"),
        "wrong-family":(match(f"list.at(array<R,1>.of({r}),1)"),"E_TYPE","E_TYPE"),
        "division-index":(match(f"list.at([{r}],1/0)"),"E_TYPE","E_TYPE"),
        "nested-mixed":(nested_list(f"[[{r}],[{s}]][1]"),"E_TYPE","E_TYPE"),
        "result-without-anchor":(nested_result(f'ok({r}),err("사유")'),"requires-type","E_TYPE"),
        "wrong-result-payload":(nested_result(f'ok({s}),result<R,text>.ok({r})'),"E_TYPE","E_TYPE"),
        "no-inference-across-initializers":(nested_result(f'guess,result<R,text>.ok({r})',
             f"1-3 const guess value:ok({s})\n"),"requires-type","E_TYPE"),
    }
    report={"runtime":sha256(exe.read_bytes()).hexdigest(),"engine":sha256(ENGINE.read_bytes()).hexdigest(),
            "bridge":sha256(BRIDGE.read_bytes()).hexdigest(),"valid":{},"invalid":{}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        file=work/"query.omni"
        for name,(src,path,expected) in valid.items():
            file.write_bytes(src.encode())
            try:
                report["valid"][name]=check_positive(exe,[file],path,expected)
            except Exception as exc:
                raise AssertionError(name) from exc
        for name,(src,want,native_code) in invalid.items():
            file.write_bytes(src.encode())
            path = {"nested-mixed":"1-2-1-1-1-1","result-without-anchor":RESULT_ROW,
                    "wrong-result-payload":RESULT_ROW,"no-inference-across-initializers":RESULT_ROW}.get(name,ROW)
            idx,fields,_,after=inspect_via(exe,[file],path)
            u,=fields
            assert after[u.key]=={"state":want,"node":0},(name,after[u.key])
            check=subprocess.run([exe,"check",file],capture_output=True)
            assert check.returncode==2 and f" {native_code}:".encode() in check.stderr,(name,check.stderr)
            report["invalid"][name]={"field":want,"checker":native_code}
        lost=match(f'[result<R,text>.ok({r}),result<R,text>.err("사유")][1]',"some(ok(v))").replace(
            "1-2-2 case none","1-2-3 case some(err(e))\n1-2-3-1 return 0\n1-2-2 case none")
        file.write_bytes(lost.encode())
        rejected = subprocess.run([exe,"pack",work/"lost.ons",file],capture_output=True)
        assert rejected.returncode==2 and b"E_UNHANDLED" in rejected.stderr and not (work/"lost.ons").exists()
        report["unhandledResult"]="E_UNHANDLED"
        # Same record spelling and field spelling in two modules.
        other=work/"profiles.omni"
        other.write_text("1 record R module:B visibility:package\n1-1 field score type:integer\n",encoding="utf8")
        file.write_text(match("list<B::R>.of(B::R(score:4))[1]",records=RECORDS),encoding="utf8")
        view,code=inspect([file,other],ROW,expression_reader=True)
        field,=[r for r in view["bindings"] if r["role"]=="field"]
        assert code==0 and field["declaration"]["source"]==1
        assert facts([file,other],oracle=True)
        report["qualified"]=field["declaration"]
        file.write_bytes(pin(EXAMPLE.read_text(encoding="utf8"),"inferred-edit",0,True).encode())
        pkg,candidate,image=work/"old.ons",work/"new.ons",work/"new.obc"
        native([exe,"pack",pkg,file])
        original=json.loads(pkg.read_bytes())
        selected="3-6-1-1"
        full,code=inspect([file],selected)
        assert code==0 and inspect([file],selected,expression_reader=True)==(full,code)
        target,=[r["declaration"]["id"] for r in full["bindings"] if r["role"]=="field"]
        native([exe,"patch",pkg,original["revision"],candidate,target,"name","득점"])
        updated=json.loads(candidate.read_bytes())
        a,b=({n["id"]:n for n in p["nodes"]} for p in (original,updated))
        assert a.keys()==b.keys() and [k for k in a if a[k]!=b[k]]==[target] and b[target]["attributes"]["name"]=="득점"
        native([exe,"build",candidate,image])
        assert [native([exe,"run",p]).strip() for p in (pkg,candidate,image)]==[b"21"]*3
        assert [native([exe,"run",p,"팀점수"]).strip() for p in (pkg,candidate,image)]==[b"17"]*3
        file.write_bytes(file.read_bytes()+b"\n")
        assert inspect([file],selected,expected=full["review"])[0]["status"]=="stale"
        report["edit"]={"ids":len(a),"changed":target,"outputs":[21,21,21],"otherRecord":[17,17,17],"stale":"rejected"}
        if args.out and exe==EXE:
            args.out.parent.mkdir(parents=True,exist_ok=True)
            (args.out.parent/"기록명단.ons").write_bytes(pkg.read_bytes())
            (args.out.parent/"선수득점.ons").write_bytes(candidate.read_bytes())
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(f"PASS {len(valid)} valid, {len(invalid)} invalid, qualified record, checked edit")


if __name__=="__main__":
    main()
