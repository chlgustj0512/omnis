"""Exercise list reader and GC roots with collection forced at each safe point."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,os,sys,subprocess
from clean_dense import ZIG
from build_dense import ROOT,INPUT,BIN,BASE,DEST,digest
from check_frames import driver,read


def stress_binary(w):
    port=ROOT/"src/bootstrap/portable"
    flags=[ZIG,"cc","-target","x86_64-windows-gnu","-mcpu=x86_64","-Wall","-Wextra","-Werror",
           "-pedantic","-O2","-g0"]
    env=dict(os.environ,ZIG_GLOBAL_CACHE_DIR=str(ROOT/".tools/zig-cache/global"),
             ZIG_LOCAL_CACHE_DIR=str(ROOT/".tools/zig-cache/local"))
    obj=DEST/"embedded.o"
    assembly=ROOT/"src/assembly"
    unit=w/"test.c"
    unit.write_bytes(b'#include "compiler.c"\n_Static_assert(sizeof(Value)==88,"value size");\n'
                     b'_Static_assert(sizeof(ListStorage)==8,"list header");\n')
    includes=[f"-I{d}" for d in (DEST,ROOT/"src/dense",ROOT/"src/rom",ROOT/"src/states",assembly,INPUT,port,ROOT/"src/seed",ROOT/"src/bootstrap/lower",ROOT/"src")]
    out=w/"omnis.exe"
    subprocess.run([*flags,"-s","-std=c11",*includes,"-DOMNIS_PORTABLE=1","-DOMNIS_GC_STRESS=1",unit,
                    *[port/(n+".c") for n in ("checker","checker_number","generator_number")],
                    DEST/"address_vm.c",ROOT/"src/seed/number.c",obj,"-municode","-lnormaliz","-lbcrypt","-o",out],
                   check=True,env=env,timeout=300)
    assert digest(out)!=digest(BIN)
    return out


def check():
    from lists_dense import program,forms
    from build_dense import execute
    text,wants=program()
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        home=Path(tmp)
        stress=stress_binary(home)
        _,_,obj=forms(BIN,home,"integer",text)
        assert digest(obj)==read(BASE/"list-cases.json")["object"]
        entries=["두갈래","바꾸기확인","끝교체","대조하기","글자복구","seq9","seq11","seq13"]
        entries.extend(f"test{i}" for i in range(17,25))
        for entry in entries:
            assert execute(stress,"run",obj,entry)==wants[entry],entry
        return dict(binary=digest(BIN),stress=digest(stress),object=digest(obj),
                    valueBytes=88,packedBytes=4,headerBytes=8,entries=entries)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=check()
    path=BASE/"stress.json"
    if "--record" in sys.argv:
        driver.sealed(path,data)
    assert data==read(path)
    print("PASS",len(data["entries"]))
