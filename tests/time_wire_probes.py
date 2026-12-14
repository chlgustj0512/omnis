"""Fixed inputs and alternating order. Replayed numbers are never replaced."""
from stage_wire_profile import PROBE,OUT,ROOT,OPER,read,digest,json,sys,VERSIONS
from test_operand import checked,Path,perf,tempfile
from statistics import median
FIELDS="load input rows words otherParsing check plans encode publish".split()
def summarize(rows):
    result={}
    for case in ("numbers","assembler"):
        result[case]={}
        for v in VERSIONS:
            group=[r for r in rows if r["host"]==v and r["case"]==case]
            assert len(group)==6 and sorted(r["order"]for r in group)==[0]*3+[1]*3
            result[case][v]={name:round(median(row["times"][name]for row in group),3)for name in FIELDS}
    return result
def run(w):
    ref=read(OPER/"performance.json")["files"]
    rows=[];probes={}
    for v,folder in VERSIONS.items():
        exe=PROBE/v/"clock.exe"
        assert json.loads(checked(exe,"builtins").stdout)==read(folder/"ordinary.json")["builtins"]
        probes[v]=digest(exe)
    for i in range(6):
        for j,case in enumerate(("numbers","assembler")):
            src=dict(perf.jobs())[case]
            assert digest(src)==ref[case]["source"]
            order=list(VERSIONS)
            if (i+j)%2:order.reverse()
            for pos,v in enumerate(order):
                target=w/f"p{len(rows)}.obc"
                o=json.loads(checked(PROBE/v/"clock.exe","build",src,target,"--stats").stdout)
                assert digest(target)==ref[case]["image"] and all(d>=0 for d in o["ms"])
                rows.append(dict(case=case,host=v,round=i,order=pos,times=dict(zip(FIELDS,o["ms"],strict=True)),
                      words=o["wordReads"],reuses=o["wordReuses"],cells=o["writerCells"]))
    return dict(probes=probes,rows=rows,summary=summarize(rows))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=run(Path(d))
    if "--record"in sys.argv:
        with (OUT/"probes.json").open("x",encoding="utf8")as f:json.dump(result,f,indent=2)
    print(result["summary"])
