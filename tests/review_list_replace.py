"""Measure a checked positional replacement against its existing-language implementation."""
import argparse
import json
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from test_list_replace import ROOT, PRIOR, OPT, call, fn, sha


def sources(size, repeats):
    signature=[("xs","list<integer>"),("position","integer"),("item","integer")]
    reference=fn(1,"change",signature,OPT,[
        "if value:(position < 1) or (position > list.length(xs))\n@-1 then\n@-1-1 return none\n@-2 else",
        "var resultItems type:list<integer> value:[]","var p type:integer value:0",
        "loop mode:each items:xs name:old\n@-1 set target:p value:p+1\n@-2 if value:p=position"
        "\n@-2-1 then\n@-2-1-1 set target:resultItems value:list.append(resultItems,item)"
        "\n@-2-2 else\n@-2-2-1 set target:resultItems value:list.append(resultItems,old)",
        "return some(resultItems)"])
    direct=fn(1,"change",signature,OPT,["return list.replace(xs,position,item)"])
    main=fn(2,"main",[],"list<option<integer>>",[
        "var xs type:list<integer> value:[]",f"loop mode:times count:{size}\n@-1 set target:xs value:list.append(xs,1)",
        "const original value:xs",f"const target value:{size//2+1}","var count type:integer value:0",
        f"loop mode:times count:{repeats}\n@-1 set target:count value:count+1\n@-2 match change(xs:xs,position:target,item:count)"
        "\n@-2-1 case pattern:none\n@-2-1-1 return []\n@-2-2 case pattern:some(updated)\n@-2-2-1 set target:xs value:updated",
        "return [original[target],xs[target],xs[1],xs[list.length(xs)]]"])
    return {"loop":reference+main,"builtin":direct+main}


def review(out):
    exe=ROOT/"build/omnis.exe"
    driver=ROOT/"build/omnis-bench-list-replace.exe"
    rows=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        old=work/"previous.exe"
        with ZipFile(PRIOR/"trial-runtime.zip") as z: old.write_bytes(z.read("build/omnis.exe"))
        previous=sha(old.read_bytes())
        assert previous==json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
        for n in (3,65,1025):
            repeats=8
            verified=f"[있음(1), 있음({repeats}), 있음(1), 있음(1)]"
            inputs=sources(n,repeats)
            cases={}
            for mode,source in inputs.items():
                raw=work/(mode+".omni")
                image=work/(mode+".obc")
                if image.exists(): image.unlink()
                raw.write_text(source,encoding="utf8")
                call(exe,"build",raw,image)
                assert call(exe,"run",raw).decode().strip()==call(exe,"run",image).decode().strip()==verified
                if mode=="loop":
                    assert call(old,"run",raw).decode().strip()==call(old,"run",image).decode().strip()==verified
                cases[mode]={"sourceBytes":raw.stat().st_size,"imageBytes":image.stat().st_size,
                             "sourceSha256":sha(raw.read_bytes()),"measurements":[]}
            order=["loop","builtin"]*7
            Random(n).shuffle(order)
            for mode in order:
                row=json.loads(call(driver,work/(mode+".obc"),"main","--obc"))
                assert row.pop("value")==verified
                cases[mode]["measurements"].append(row)
            for case in cases.values():
                samples=case["measurements"]
                case["medians"]={k:median(r[k] for r in samples) for k in ("eval_ms","fields_and_check_ms","gc_eval_peak","peak_working_set")}
            rows.append({"size":n,"edits":repeats,"expected":verified,"cases":cases})
    data={"runtime":sha(exe.read_bytes()),"driver":sha(driver.read_bytes()),"previous":previous,
          "samplesPerMode":7,"rows":rows}
    out.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    for row in rows:
        print(row["size"],{k:v["medians"] for k,v in row["cases"].items()})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report",type=Path,required=True)
    review(p.parse_args().report)
