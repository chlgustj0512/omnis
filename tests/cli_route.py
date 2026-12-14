"""Run the packaged alternative-review CLI, including UTF-8 and empty values."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json,sys,subprocess
from kit_route import KIT,ROOT,OUT,ITEMS,read,seal,digest
from alternatives_route import designs
from native_echo import command

def check(record=False):
    counts={}
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="공개 비교 ") as tmp:
        home=Path(tmp)
        with ZipFile(KIT) as package:package.extractall(home)
        adapter=home/"도구/alternative_review.py"
        def call(p,request):
            return subprocess.run([sys.executable,"-B","-X","utf8",adapter,home/"omnis.exe",home/"갈림.obc",
                *command(p,p.with_suffix(".examples")),request],cwd=home,capture_output=True,timeout=120)
        files={p:digest(p) for p in home.rglob("*") if p.is_file()}
        for name,p,labels,plans in designs():
            request=OUT/f"{name}수정안.json"
            if record and not request.exists():seal(request,plans)
            assert read(request)==plans
            result=call(home/p.name,request)
            assert not result.returncode and not result.stderr,result.stderr.decode()[:500]
            report=json.loads(result.stdout)
            assert report==read(ITEMS)[name]["report"]
            counts[name]=len(plans)
        assert files=={p:digest(p) for p in home.rglob("*") if p.is_file()}
        bad=home/"duplicate.json"
        bad.write_text('[[{"site":2,"old":"0","new":"5","site":3}]]',encoding="utf8")
        failed=call(home/"식당요금.ons",bad)
        assert failed.returncode==1 and not failed.stdout and "E_DUPLICATE_KEY" in failed.stderr.decode()
    return dict(counts=counts,kit=digest(KIT),duplicateKeysRejected=True,changedFiles=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=check(record)
    path=OUT/"cli.json"
    if record and not path.exists():seal(path,doc)
    assert read(path)==doc
    print("PASS",doc)
