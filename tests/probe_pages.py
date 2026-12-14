"""Inject test data before compilation. Never modify any released executable."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,os,sys,subprocess
from clean_pages import ZIG
from build_pages import ROOT,INPUT,BIN,BASE,DEST,digest
from check_frames import driver,read


def broken(w):
    port=ROOT/"src/bootstrap/portable"
    flags=[ZIG,"cc","-target","x86_64-windows-gnu","-mcpu=x86_64","-Wall","-Wextra","-Werror",
           "-pedantic","-O2","-g0"]
    env=dict(os.environ,ZIG_GLOBAL_CACHE_DIR=str(ROOT/".tools/zig-cache/global"),
             ZIG_LOCAL_CACHE_DIR=str(ROOT/".tools/zig-cache/local"))
    obj=w/"embedded.o"
    assembly=ROOT/"src/assembly"
    manifest=read(DEST/"doctor.json")
    for n,row in enumerate(manifest["items"]):
        data=bytearray((DEST/row["file"]).read_bytes())
        if n==2:
            data=data[:-1]
        else:
            data[-1]^=1
        (w/row["file"]).write_bytes(data)
    subprocess.run([*flags,"-std=c23",f"--embed-dir={w}",f"-I{ROOT/'src'}",f"-I{port}","-c",assembly/"data.c","-o",obj],
                   check=True,env=env,timeout=300)
    includes=[f"-I{d}" for d in (DEST,ROOT/"src/pages",ROOT/"src/dense",ROOT/"src/rom",ROOT/"src/states",assembly,INPUT,port,ROOT/"src/seed",ROOT/"src/bootstrap/lower",ROOT/"src")]
    out=w/"omnis.exe"
    subprocess.run([*flags,"-s","-std=c11",*includes,"-DOMNIS_PORTABLE=1",DEST/"compiler.c",
                    *[port/(n+".c") for n in ("checker","checker_number","generator_number")],
                    DEST/"address_vm.c",ROOT/"src/seed/number.c",obj,"-municode","-lnormaliz","-lbcrypt","-o",out],
                   check=True,env=env,timeout=300)
    assert digest(out)!=digest(BIN)
    return out


def check():
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="부품 검증 ") as folder:
        work=Path(folder)
        exe=broken(work)
        sample=ROOT/"src/targets/frames/전달예제.omni"
        output=work/"실행.obc"
        cases=[["--version"],["build",sample,output],["run",sample,"순서"],["doctor","--json"],
               ["doctor","--dir",DEST,"--json"]]
        result=[]
        for args in cases:
            call=subprocess.run([exe,*args],capture_output=True,timeout=30)
            assert call.returncode and b"E_COMPONENT" in call.stderr and not output.exists(),call
            if args[0]=="doctor":
                info=json.loads(call.stdout)
                assert not info["ok"] and info["engine"]=="native" and info["mode"]=="embedded"
                assert len(info["items"])==9
                for i,item in enumerate(info["items"]):
                    assert item["state"]==("size" if i==2 else "changed")
                    assert item["expectedSha256"]==digest(DEST/item["file"])
                    assert item["actualSha256"]==(None if i==2 else digest(work/item["file"]))
            else:
                assert not call.stdout,call
            result.append(dict(command=args[0],external="--dir" in args,published=False,error="E_COMPONENT"))
        return dict(original=digest(BIN),testBuild=digest(exe),results=result,diagnosis=info)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    record=check()
    if "--record" in sys.argv:
        driver.sealed(BASE/"probe.json",record)
    assert read(BASE/"probe.json")==record
    print("PASS",len(record["results"]),record["diagnosis"]["engine"])
