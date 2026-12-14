"""Instrument a private translation unit only. Requires the archived readback staging files."""
import os
from pathlib import Path
import shutil
import subprocess
from check_readback import ROOT, BUILD, OUT, digest, read

DEST=ROOT/"build/ownership"
AUDIT=DEST/"audit.exe"
SRC=ROOT/"src/bootstrap/portable"
CHECK=ROOT/"src/tools/ownership/bounds.inc"
BASE=ROOT/"output/ownership-0.23"


def splice(text,old,new):
    assert text.count(old)==1,old
    return text.replace(old,new)


def write(relative,text):
    f=DEST/relative
    f.parent.mkdir(parents=True,exist_ok=True)
    f.write_text(text,encoding="utf8",newline="\n")


def stage():
    assembly=read(OUT/"assembly.json")
    assert digest(BUILD/"omnis.exe")==assembly["binary"]
    for name,sha in assembly["files"].items():
        assert digest(BUILD/name)==sha
    for name in ["gates_front.inc","gates_net.inc","gate_words.h","readback_words.inc","readback_imports.inc",
                 *(p.relative_to(BUILD) for p in (BUILD/"stage").rglob("*") if p.is_file())]:
        f=BUILD/name
        assert digest(f)==digest(BUILD/"independent"/name),name
        write(name,f.read_text("utf8"))
    raw=(SRC/"readback.inc").read_text("utf8")
    raw=splice(raw,"} ReadbackSpan;","""} ReadbackSpan;
static unsigned own_visits[3],own_prepared;
static void own_span(const ReadbackSpan *,unsigned);
static int pressure(const char *mode) {
    const char *setting=getenv("OMNIS_OWNERSHIP_TEST");
    return setting && !strcmp(setting,mode);
}""")
    raw=splice(raw,"r->tail->next=NULL;","r->tail->next=NULL;\n        own_span(r,0);")
    raw=splice(raw,"r->tail->next=allocations;","own_span(r,1);\n            r->tail->next=allocations;")
    raw=splice(raw,"while(r->head) {","own_span(r,2);\n        while(r->head) {")
    raw=splice(raw,"readback_collect=0;",'readback_collect=0;\n    if(pressure("full")) (void)room_for(MEMORY_LIMIT);')
    raw=splice(raw,"readback_hits++;",'readback_hits++;\n            if(readback_hits==1 && pressure("partial")) (void)room_for(MEMORY_LIMIT);')
    write("readback.inc",raw)
    name="stage/bootstrap/lower/standalone.inc"
    raw=(DEST/name).read_text("utf8")
    mark="readback_hits,readback_freed,readback_peak);"
    write(name,splice(raw,mark,mark+r'''
    if(stats && lock_path)
        printf(",\"ownership\":[%u,%u,%u,%u]",own_visits[0],own_visits[1],own_visits[2],own_prepared);'''))
    write("audit.c",(SRC/"gates.c").read_text("utf8")+"\n"+CHECK.read_text("utf8"))


def build():
    stage()
    zig=ROOT/".tools/zig-x86_64-windows-0.17.0/zig.exe"
    env=dict(os.environ,ZIG_GLOBAL_CACHE_DIR=str(ROOT/".tools/zig-cache/global"),
             ZIG_LOCAL_CACHE_DIR=str(ROOT/".tools/zig-cache/local"))
    flags=[zig,"cc","-target","x86_64-windows-gnu","-mcpu=x86_64","-Wall","-Wextra","-Werror","-pedantic","-O2","-g0"]
    obj=DEST/"embedded.o"
    subprocess.run([*flags,"-std=c23","--embed-dir="+str(BUILD),"-c",SRC/"logic_data.c","-o",obj],env=env,check=True)
    includes=["-I"+str(x) for x in (DEST,SRC,ROOT/"src/seed",ROOT/"src/bootstrap/lower",ROOT/"src")]
    more=[SRC/(k+".c") for k in ("checker","wiring_generator","checker_number","generator_number")]
    subprocess.run([*flags,"-s","-std=c11",*includes,"-DOMNIS_PORTABLE=1",DEST/"audit.c",*more,
                    ROOT/"src/seed/number.c",obj,"-municode","-lnormaliz","-lbcrypt","-o",AUDIT],check=True,env=env)
    print(digest(AUDIT))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    build()
