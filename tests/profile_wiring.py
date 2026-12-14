"""Make two temporary profiling binaries. Do not alter either distributed program."""
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from unittest.mock import patch

import time_logic
from check_wiring import ROOT, BUILD, EXE, PARENT, OUT, digest, driver, read
from check_logic import prepare, BOARD, LINK, PROFILE

SRC = ROOT/"src/bootstrap/portable"
SEED = ROOT/"src/seed"
LOWER = ROOT/"src/bootstrap/lower"
STAGES = {"before": ROOT/"build/logic", "after": BUILD}
FIELDS = "open route table pack decimal otherVM collect".split()
HEADER = r"""
static int measure_decimal=-1;
static long long open_ticks,route_ticks,table_ticks,pack_ticks,decimal_ticks,vm_ticks,copy_ticks,decimal_start;
static int decimal_count;
static long long tick_now(void) {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return t.QuadPart;
}
static void emit_ticks(void) {
    LARGE_INTEGER f;
    QueryPerformanceFrequency(&f);
    fprintf(stderr,"TIME %lld %d %lld %lld %lld %lld %lld %lld %lld\n",f.QuadPart,decimal_count,
            open_ticks,route_ticks,table_ticks,pack_ticks,decimal_ticks,vm_ticks-decimal_ticks,copy_ticks);
}
"""


def replace(s, marker, new):
    assert s.count(marker) == 1, marker
    return s.replace(marker, new)


def build(arm):
    stage = STAGES[arm]
    new = arm == "after"
    folder = BUILD/"profile"/arm
    folder.mkdir(parents=True, exist_ok=True)
    code = (SEED/"core_execute.inc").read_text("utf8")
    call = "core_enter(m,i->a,stack+sp,i->arg_slots);"
    code = replace(code, call, "if(i->a==measure_decimal) decimal_start=tick_now();\n                " + call)
    code = replace(code, "finish_frame:", """finish_frame:
    if(frame->fn==measure_decimal) { decimal_ticks+=tick_now()-decimal_start; ++decimal_count; }""")
    main = (SEED/"main.c").read_text("utf8")
    main = replace(main, '#include "core_execute.inc"', HEADER + code)
    vm = replace((LOWER/"generator_vm.c").read_text("utf8"), '#include "../../seed/main.c"', main)
    gen = replace((SRC/"generator.c").read_text("utf8"), '#include "../lower/generator_vm.c"', vm)
    source = (SRC/("wiring_generator.c" if new else "logic_generator.c")).read_text("utf8")
    source = replace(source, "    reset_document();", "    long long started=tick_now();\n    reset_document();")
    first = source.index("    gc_begin();") + len("    gc_begin();")
    source = source[:first] + """
    open_ticks=tick_now()-started;
    for(int j=0;j<function_count;j++) if(equal(functions[j].name,"십진")) measure_decimal=j;
    require_generator(measure_decimal>=0);
    atexit(emit_ticks);
""" + source[first:]
    if new:
        marker = "    require_generator(logic_fn>=0 && !number_table.length &&"
        source = replace(source, marker, "    long long started=tick_now();\n"+marker)
        source = replace(source, "    return used;", "    route_ticks+=tick_now()-started;\n    return used;")
        marker = "    Value arg=logic_index(table_limit);"
        source = replace(source, marker, "    long long started=tick_now();\n"+marker)
        marker = "    gc_begin();\n}"
        source = replace(source, marker, "    gc_begin();\n    table_ticks+=tick_now()-started;\n}")
    pos = source.index("{", source.index("void om_logic_lines("))+1
    source = source[:pos] + "\n    long long start=tick_now();"+source[pos:]
    marker = "    Value reply=run_core_args(logic_fn,"
    source = replace(source, marker, "    long long packed=tick_now();\n"+marker)
    marker = "    Value lines=unwrap(reply);"
    source = replace(source, marker, "    long long done=tick_now();\n"+marker)
    pos = source.rindex("}")
    source = source[:pos] + """    pack_ticks+=packed-start;
    vm_ticks+=done-packed;
    copy_ticks+=tick_now()-done;
}\n"""
    unit = folder/"profile.c"
    unit.write_text(replace(source, '#include "generator.c"', gen), "utf8", newline="\n")
    zig = ROOT/".tools/zig-x86_64-windows-0.17.0/zig.exe"
    env = dict(os.environ, ZIG_LOCAL_CACHE_DIR=str(ROOT/".tools/zig-cache/local"),
               ZIG_GLOBAL_CACHE_DIR=str(ROOT/".tools/zig-cache/global"))
    units = [SRC/(k+".c") for k in ("logic", "checker", "checker_number", "generator_number")]
    subprocess.run([zig, "cc", "-target", "x86_64-windows-gnu", "-mcpu=x86_64", "-O2", "-g0", "-s",
                    "-Wall", "-Wextra", "-Werror", "-pedantic", "-std=c11", "-DOMNIS_PORTABLE=1",
                    *["-I"+str(d) for d in [stage, SRC, LOWER, ROOT/"src", SEED]],
                    unit, *units, SEED/"number.c", stage/"embedded.o", "-municode", "-lnormaliz", "-lbcrypt",
                    "-o", folder/"measure.exe"], check=True, env=env)


def profile(w, timings):
    tools = {k: BUILD/"profile"/k/"measure.exe" for k in STAGES}
    report = dict(binaries={k:digest(v) for k,v in tools.items()}, fields=FIELDS, cases={})
    for name, mode, src, target, flags in [("single","circuit",BOARD,"한쪽",LINK),
            ("clock","clock",BOARD,PROFILE,LINK), ("signed64","circuit","add.omni","calc",[])]:
        ref = timings["cases"][name]["sha256"]
        measurements = {k:[] for k in tools}
        for i in range(12):
            for k in list(tools)[::1 if i%2 else -1]:
                result = w/f"profile-{name}-{k}-{i}.v"
                run = subprocess.run([tools[k], "build-"+mode, src, target, result.name, *flags], cwd=w,
                                     capture_output=True, timeout=90, check=True, env=dict(os.environ, PATH=""))
                assert digest(result) == ref and run.stderr.startswith(b"TIME "), run.stderr
                hz, count, *ticks = map(int, run.stderr.split()[1:])
                assert count>0 and len(ticks)==len(FIELDS) and min(ticks)>=0
                if i:
                    measurements[k].append(dict(hz=hz, decimals=count, ticks=ticks))
        row = dict(sha256=ref, samples=measurements, medianMs=medians(measurements))
        report["cases"][name] = row
        print(name, row["medianMs"], flush=True)
    return report


def medians(measurements):
    metrics = {}
    for arm, rows in measurements.items():
        assert len(rows)==11 and len({r["decimals"] for r in rows})==1 and rows[0]["decimals"]>0
        assert all(r["hz"]>0 and len(r["ticks"])==len(FIELDS) and min(r["ticks"])>=0 for r in rows)
        assert all((r["ticks"][1]>0 and r["ticks"][2]>0) if arm=="after"
                   else r["ticks"][1:3]==[0,0] for r in rows)
        metrics[arm] = {key:statistics.median(r["ticks"][i]*1000/r["hz"] for r in rows)
                        for i,key in enumerate(FIELDS)}
    return metrics


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--build" in sys.argv:
        for arm in STAGES:
            build(arm)
        print("PASS instrumented builds")
    else:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d, patch.multiple(time_logic, EXE=EXE, PARENT=PARENT):
            times = time_logic.measure(Path(d))
            print({k:v["medianMs"] for k,v in times["cases"].items()})
            detail = profile(Path(d), times)
        driver.sealed(OUT/"timings.json",times)
        driver.sealed(OUT/"profile.json",detail)
