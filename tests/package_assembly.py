"""Install from the portable archive in a fresh folder with spaces and Korean names."""
from test_assembly import (ROOT,OUT,STAGE,FILES,SOURCE,HOST,get,save,digest,Path,tempfile,run,
                           OUTPUTS,subprocess,ZipFile,ZipInfo,ZIP_DEFLATED)
NAME="OMNIS_원문조립_Windows-x64.zip"
ARCHIVE=OUT/NAME

def files():
    paths={k:STAGE/k for k in FILES}
    paths.update({k:OUT/k for k in OUTPUTS[:3]})
    for rel in [*get("assembly")["stage"]["source"],"lex/UNICODE-LICENSE.txt","lower/prepare_stage.ps1"]:
        paths["src/bootstrap/"+rel]=SOURCE/rel
    for name in ["다시조립.ps1","번호보존.omni","조립안내.txt"]:
        paths[name]=ROOT/"src/tools"/name
    return paths

def inspect(w):
    paths=files()
    dest=w/"옴니스 도구";dest.mkdir()
    with ZipFile(ARCHIVE) as z:
        assert z.testzip() is None and z.namelist()==sorted(paths)
        for name,path in paths.items():
            assert z.read(name)==path.read_bytes()
            f=dest/name;f.parent.mkdir(exist_ok=True,parents=True);f.write_bytes(z.read(name))
    created=set()
    for _ in range(2):
        p=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",dest/"다시조립.ps1"],
                         capture_output=True,cwd=w,timeout=160)
        assert p.returncode==0 and not p.stderr,(p.stdout,p.stderr)
        assert p.stdout.decode().count("일치")==2 and "계산값   -3" in p.stdout.decode()
        d,=set(dest.glob("다시만든도구-*"))-created
        created.add(d)
        assert {name:digest(d/name) for name in OUTPUTS[-4:]}==get("assembly")["former"]
    full=dest/"조립.obc"
    assert all((dest/name).read_bytes()==f.read_bytes()for name,f in paths.items())
    assert len(created)==2
    for label,rec in get("assembly")["stage"]["plan"].items():
        from json import loads
        assert loads(run(dest/FILES[0],"run",dest/"첫조립.obc" if label=="첫" else full,label+"목록"))==rec["inputs"]
    return dict(rebuilds=len(created),same=4,inputsUnchanged=len(paths),result=-3)

def report(w):
    return dict(sha256=digest(ARCHIVE),bytes=ARCHIVE.stat().st_size,
                files={k:digest(p)for k,p in files().items()},checks=inspect(w))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x") as z:
            for name,path in sorted(files().items()):
                z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),path.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as td:obs=report(Path(td))
    save("package",obs)
    print("PASS",obs["sha256"],obs["checks"])
