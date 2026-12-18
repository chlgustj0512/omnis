"""Probe private compiler copies. Never add clocks to the delivered binaries."""
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter_ns

from check_logic import ROOT, prepare, BOARD, LINK, digest, driver, read
from test_circuits import fn

SRC=ROOT/"src"
LOWER=SRC/"bootstrap/lower"
PORT=SRC/"bootstrap/portable"
SEED=SRC/"seed"
BUILD=ROOT/"build/readback"
OUT=ROOT/"output/readback-0.23"
STAGES=("wiring","gates","readback")
FIELDS="contracts generator source plan backend rows scans semantic libraries".split()
# Timings in columns 5..8 are nested in source, not additional costs.
HEADER=r"""
static long long perf_ticks[9],perf_start;
static int read_stats[3];
static long long perf_now(void) {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return t.QuadPart;
}
static void perf_finish(void) {
    LARGE_INTEGER hz;
    QueryPerformanceFrequency(&hz);
    perf_ticks[4]=perf_now()-perf_start;
    fprintf(stderr,"PHASE %lld",hz.QuadPart);
    for(int j=0;j<9;j++) fprintf(stderr," %lld",perf_ticks[j]);
    fprintf(stderr," %d %d %d\n",read_stats[0],read_stats[1],read_stats[2]);
}
static void perf_first(void) { perf_start=perf_now(); atexit(perf_finish); }
static void perf_mark(int n) {
    long long now=perf_now();
    perf_ticks[n]=now-perf_start;
    perf_start=now;
}
"""


def replace(s,a,b):
    assert s.count(a)==1, (a,s.count(a))
    return s.replace(a,b)


def source(p):
    return p.read_text("utf8")


def write(p,text):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(text,"utf8",newline="\n")


def stage_copy(name):
    older=name=="wiring"
    stage=ROOT/"build"/name
    dest=BUILD/"profile"/name
    host=dest/"stage/bootstrap/portable"
    # Keep the host, generator and checker separate as in the unmodified binary.
    for f in ("bootstrap/portable/board.c","bootstrap/lower/expr_link.c"):
        write(dest/"stage"/f,source((stage/"stage" if older else SRC)/f))
    main=source(SEED/"main.c")
    if older:
        seed=replace(source(stage/"stage/seed/main.c"),'#include "seed/main.c"','#include "timed.inc"')
        write(dest/"stage/seed/main.c",seed)
    else:
        write(host/"gates.c",source(PORT/"gates.c"))
        write(host/"gates_seed.h",source(PORT/"gates_seed.h"))
    main=replace(main,'#include "number.h"','#include "number.h"\n'+HEADER)
    words=source(LOWER/"statement_words.inc" if name!="readback" else PORT/"readback_words.inc")
    if name=="readback" and '#include "bootstrap/lower/statement_words.inc"' in words:
        words=replace(words,'#include "bootstrap/lower/statement_words.inc"',source(LOWER/"statement_words.inc"))
    words=replace(words,"    if(om_scan_planned(s,bytes,&entry->scan,om_alloc,prepare_commands)) {",
        """    long long t0=perf_now();
    int ok=om_scan_planned(s,bytes,&entry->scan,om_alloc,prepare_commands);
    perf_ticks[6]+=perf_now()-t0;
    read_stats[1]++;
    if(ok) {""")
    rows=source(LOWER/"source_rows.inc")
    marker, = (line for line in rows.splitlines() if line.startswith("    int count=om_source_rows("))
    rows=replace(rows,marker,"    long long t0=perf_now();\n"+marker+"\n    perf_ticks[5]+=perf_now()-t0;\n    read_stats[0]++;")
    main=replace(main,'#include "../bootstrap/lower/statement_words.inc"' if name!="readback" else '#include "../bootstrap/portable/readback_words.inc"',words)
    main=replace(main,'#include "../bootstrap/lower/source_rows.inc"',rows)
    marker="static void check_document(void) {"
    main=replace(main,marker,marker+"\n    long long check_started=perf_now();")
    pos=main.index("\n}",main.index(marker))
    main=main[:pos]+"\n    perf_ticks[7]+=perf_now()-check_started; read_stats[2]++;"+main[pos:]
    write(dest/("timed.inc" if older else "stage/seed/main.c"),main)
    standalone=source(LOWER/"standalone.inc")
    loc="    custom_generator=generator!=NULL;"
    standalone=replace(standalone,loc,"    perf_mark(0);\n"+loc)
    loc="    read_libraries(lock,count,libs);"
    standalone=replace(standalone,loc,"    long long t0=perf_now();\n"+loc+"\n    perf_ticks[8]+=perf_now()-t0;")
    write(dest/"stage/bootstrap/lower/standalone.inc",standalone)
    for file in ("go.inc","board.inc"):
        code=source(stage/"stage/bootstrap/portable"/file if older and file=="board.inc" else PORT/file)
        loc="    open_standalone_checker(NULL,NULL);"
        code=replace(code,loc,"    perf_first();\n"+loc+"\n    perf_mark(1);")
        loc="    (void)generate_program(source,&sites);"
        code=replace(code,loc,"    perf_mark(2);\n"+loc+"\n    perf_mark(3);")
        write(host/file,code)
    zig=ROOT/".tools/zig-x86_64-windows-0.17.0/zig.exe"
    env=dict(os.environ,ZIG_LOCAL_CACHE_DIR=str(ROOT/".tools/zig-cache/local"),
             ZIG_GLOBAL_CACHE_DIR=str(ROOT/".tools/zig-cache/global"))
    units=[PORT/"logic.c" if older else host/"gates.c"]
    units+=[PORT/(n+".c") for n in ("checker","wiring_generator","checker_number","generator_number")]
    subprocess.run([zig,"cc","-target","x86_64-windows-gnu","-mcpu=x86_64","-O2","-g0","-s",
                    "-Wall","-Wextra","-Werror","-pedantic","-std=c11","-DOMNIS_PORTABLE=1",
                    *(["-DOMNIS_READBACK_HOST=1"] if name=="readback" else []),
                    *["-I"+str(d) for d in [dest,dest/"stage",stage,PORT,SEED,LOWER,SRC]],*units,
                    SEED/"number.c",stage/"embedded.o","-municode","-lnormaliz","-lbcrypt",
                    "-o",dest/"measure.exe"],check=True,env=env)


def medians(rows):
    assert len(rows)==11 and all(r["hz"]>0 and r["elapsed"]>0 and len(r["ticks"])==9 and min(r["ticks"])>=0 for r in rows)
    assert len({tuple(r["counts"]) for r in rows})==1
    results={f:statistics.median(1000*r["ticks"][i]/r["hz"] for r in rows) for i,f in enumerate(FIELDS)}
    results["outside"]=statistics.median(r["elapsed"]/1e6-1000*sum(r["ticks"][:5])/r["hz"] for r in rows)
    results["wall"]=statistics.median(r["elapsed"]/1e6 for r in rows)
    return results


def measure(w,arms):
    prepare(w,ROOT/"output/gates-0.23/omnis.exe")
    (w/"add.omni").write_text(fn(["signed<64>"]*2,"result<signed<64>,text>","a + b"),"utf8")
    cases={}
    for label,cmd,src,target,flags in [
        ("ordinary","go",BOARD,None,LINK),("emit","build-circuit",BOARD,"한쪽",LINK),
        ("signed64","build-circuit","add.omni","calc",[]),("simple","go",ROOT/"src/tools/첫계산.omni",None,[])]:
        samples={a:[] for a in arms}
        outputs=set()
        for i in range(12):
            for a in arms[::1 if i%2 else -1]:
                file=f"{label}-{a}-{i}.v"
                args=[target,file] if target else []
                exe=BUILD/"profile"/a/"measure.exe"
                start=perf_counter_ns()
                run=subprocess.run([exe,cmd,src,*args,*flags],cwd=w,capture_output=True,timeout=60,
                                   env=dict(os.environ,PATH=""),stdin=subprocess.DEVNULL)
                elapsed=perf_counter_ns()-start
                assert not run.returncode and run.stderr.startswith(b"PHASE "),run.stderr[:320]
                outputs.add(digest(w/file) if target else run.stdout.decode().strip())
                hz,*rest=map(int,run.stderr.split()[1:])
                assert len(rest)==12
                if i:
                    samples[a].append(dict(hz=hz,elapsed=elapsed,ticks=rest[:9],counts=rest[9:]))
        assert len(outputs)==1
        cases[label]=dict(samples=samples,output=outputs.pop(),medianMs={a:medians(rows) for a,rows in samples.items()})
        for a,metrics in cases[label]["medianMs"].items():
            print(label,a,samples[a][0]["counts"],{k:round(v,2) for k,v in metrics.items()},flush=True)
    return dict(fields=FIELDS,tools={a:digest(BUILD/"profile"/a/"measure.exe") for a in arms},cases=cases)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    arms=STAGES[1:] if "--candidate" in sys.argv else STAGES[:2]
    if "--build" in sys.argv:
        for a in arms:
            if a=="gates" and "--candidate" in sys.argv:
                continue
            stage_copy(a)
            print("PASS instrumented",a)
    else:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            report=measure(Path(d),arms)
        OUT.mkdir(exist_ok=True)
        driver.sealed(OUT/("phases-after.json" if "--candidate" in sys.argv else "phases-before.json"),report)
