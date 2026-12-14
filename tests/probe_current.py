"""Break the table and separate conversion recipes in disposable copies only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import subprocess,os,sys
from clean_current import ARCHIVE,ZIG,PWSH,archive
from build_current import ROOT,BASE,DEST,INPUT,BIN,execute,digest
from check_current import driver,read,program

FAULTS=[
    ("unsignedGuard","반환 성공([1])","반환 성공([0])","integer.widen(unsigned<64>.of(18446744073709551615))","integer"),
    ("sign","1024*부호+이동","이동","signed<8>.reinterpret(0b11111111)","signed<8>"),
    ("copy","성공([0,7,0,5,0])","성공([0,7,0,6,0])","signed<4>.wrap(17)","signed<4>"),
    ("upper","10,5,5,1087","10,5,5,63","unsigned<8>.checked(-1)","result<unsigned<8>,text>"),
    ("negative","6,0,5,0,5,0,0,0","6,0,5,0,5,0,5,0","-signed<8>.of(1)","result<signed<8>,text>")]


def compile_bad(w,combined):
    # Recompile the target component only. Keep the actual host-side verifier
    # and all other embedded programs equal to the published build.
    source=w/"변경.omni"
    source.write_bytes(combined.encode())
    execute(BIN,"build",source,w/"relocation.obc")
    h=digest(w/"relocation.obc")
    (w/"address_id.h").write_bytes(f'#define RV_ADDRESS_ID "{h}"\n'.encode())
    port=ROOT/"src/bootstrap/portable"
    flags=[ZIG,"cc","-target","x86_64-windows-gnu","-mcpu=x86_64","-Wall","-Wextra","-Werror",
           "-pedantic","-O2","-g0"]
    env=dict(os.environ,ZIG_GLOBAL_CACHE_DIR=str(ROOT/".tools/zig-cache/global"),
             ZIG_LOCAL_CACHE_DIR=str(ROOT/".tools/zig-cache/local"))
    obj=w/"embedded.o"
    for name in ("contracts","generator","profile","logic","spans","contrast","quantities"):
        (w/(name+".obc")).write_bytes((DEST/(name+".obc")).read_bytes())
    subprocess.run([*flags,"-std=c23",f"--embed-dir={w}",f"-I{port}","-c",INPUT/"data.c","-o",obj],
                   check=True,env=env,timeout=300)
    includes=[f"-I{d}" for d in (w,DEST,INPUT,port,ROOT/"src/seed",ROOT/"src/bootstrap/lower",ROOT/"src")]
    out=w/"omnis.exe"
    subprocess.run([*flags,"-s","-std=c11",*includes,"-DOMNIS_PORTABLE=1",INPUT/"compiler.c",
                    *[port/(n+".c") for n in ("checker","checker_number","generator_number")],
                    INPUT/"address_vm.c",ROOT/"src/seed/number.c",obj,"-municode","-lnormaliz","-lbcrypt","-o",out],
                   check=True,env=env,timeout=300)
    assert digest(out)!=digest(BIN)
    return out


def probe():
    archive()
    with TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        base=(DEST/"전체주소.omni").read_text("utf8")
        for kind,old,new,expr,ty in FAULTS:
            assert base.count(old)==1,(kind,base.count(old))
            base=base.replace(old,new)
        binary=compile_bad(w,base)
        errors=[]
        for kind,_,_,expr,ty in FAULTS:
            sample=w/(kind+".omni")
            sample.write_bytes(program(expr,ty).encode())
            valid=w/(kind+".ref.bin")
            execute(BIN,"build",sample,valid,"--rv64")
            dest=w/(kind+".bin")
            execute(binary,"build",sample,dest,"--rv64",fail="E_RV_CONVERSION")
            assert not dest.exists()
            errors.append(dict(kind=kind,valid=digest(valid),error="E_RV_CONVERSION",published=False))
        assert execute(binary,"run-rv64",DEST/"호출.bin")=="성공(7)"
        result=dict(original=digest(BIN),changed=digest(binary),errors=errors)
    with TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        with ZipFile(ARCHIVE) as z:
            z.extractall(w)
        p=w/"src/bootstrap/gates/회로규칙.omni"
        text=p.read_text("utf8")
        assert text.count("2-16 반환 5")==1
        p.write_bytes(text.replace("2-16 반환 5","2-16 반환 4").encode())
        dest=w/"invalid"
        r=subprocess.run([PWSH,"-NoProfile","-NonInteractive","-File",w/"build-current.ps1",
                          "-ZigPath",ZIG,"-Destination",dest],cwd=w,capture_output=True,timeout=600)
        assert r.returncode and b"E_BOARD_TABLE" in r.stderr, r.stderr[-700:]
        assert not (dest/"omnis.exe").exists() and not (dest/"rebuild.json").exists()
        result["gate"]=dict(changed=digest(p),published=False,error="E_BOARD_TABLE")
    return result


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    path=BASE/"probe.json"
    data=probe()
    if "--record" in sys.argv:
        driver.sealed(path,data)
    assert read(path)==data
    print("PASS",len(data["errors"]),data["gate"])
