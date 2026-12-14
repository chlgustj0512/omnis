"""Build all editor dependencies from a Git checkout. No model, archive or prior fixture."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src/tools"))
from where_review import WhereReview, fingerprint

def check(exe):
    def invoke(*args):
        p=subprocess.run([exe,*map(str,args)],capture_output=True,timeout=60)
        if p.returncode or p.stderr:raise RuntimeError(p.stderr.decode())
        return p.stdout.decode().strip()
    with TemporaryDirectory() as folder:
        home=Path(folder)
        rule=home/"갈림.omni"
        rule.write_bytes((ROOT/"src/bootstrap/구별입력.omni").read_bytes().rstrip()+b"\n\n"+
                         (ROOT/"src/stdlib/evidence/갈림.omni").read_bytes())
        libraries=[]
        for src in (ROOT/"src/stdlib/aim/목표.omni",rule,ROOT/"src/stdlib/filters/조건선택.omni"):
            dest=home/(src.stem+".obc")
            invoke("build",src,dest)
            libraries.append(dest)
        aim,reference,filter_image=libraries
        source=ROOT/"src/trace/식당요금.omni"
        package=home/"식당.ons"; examples=home/"공개.examples"
        invoke("pack",package,source)
        before=fingerprint(package)
        data=json.loads(package.read_bytes())
        names=["안쪽좌석요금","테라스요금"]
        permitted={n["id"] for n in data["nodes"] if n["kind"]=="function" and n["attributes"]["name"] in names}
        args=[]
        for i in ("0","1","8"):
            for target in names:args.extend(["--case",target,"--arg",i])
        invoke("pin-examples",package,data["revision"],examples,*args)
        copies=[]
        for mode in (False,True):
            work=home/str(mode);work.mkdir()
            editor=WhereReview(exe,aim,reference,package,data["revision"],examples,fingerprint(examples),
                               work,image=filter_image,by_condition=mode,writable=permitted)
            editor.act({"tool":"list"})
            goal=(dict(entry=names[1],op=">=",bound="1",value="500") if mode
                  else dict(cases=[4,6],value="500"))
            offer=editor.act(dict(tool="seek",goals=[goal]))
            assert offer["선택예시"]==[[4,6]] and len(offer["후보"])==1
            assert not editor.destination.exists()
            receipt=editor.act(dict(tool="apply",candidate=offer["후보"][0]["candidate"]))
            assert fingerprint(editor.destination)==receipt["proof"] and fingerprint(package)==before
            copies.append(receipt["proof"])
            for number in (-1,0,1,2,8,21):
                for target in names:
                    amount=invoke("run",editor.destination,target,"--arg",number)
                    assert amount==("500" if target==names[1] and number>0 else "0")
        assert copies[0]==copies[1]
        return dict(compiler=fingerprint(exe),image=fingerprint(filter_image),copies=2,observations=24,
                    sameCopy=True,originalPreserved=True)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    print(json.dumps(check(Path(sys.argv[1]).resolve(strict=True)),ensure_ascii=False))
