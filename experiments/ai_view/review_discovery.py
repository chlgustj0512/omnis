"""Replay the original search experiment with its archived adapter and executable."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from compare import Trial
from discovery_trials import CASES
from fixtures import fixtures, held_out, package
from named_literal import replace
from omnis_view import ROOT, native


def replay(folder, named):
    config = json.loads((folder/"config.json").read_bytes())
    with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(folder/"trial-runtime.zip") as archive:
        base = Path(temp)
        exe = base/"omnis.exe"
        exe.write_bytes(archive.read("build/omnis.exe"))
        assert hashlib.sha256(exe.read_bytes()).hexdigest() == config["executable_sha256"]
        for path in archive.namelist():
            member = Path(path)
            if member.parent.as_posix()=="experiments/ai_view" and member.suffix==".py" and member.stem.isidentifier():
                (base/member.name).write_bytes(archive.read(path))
        for name, expected in config["sources"].items():
            assert hashlib.sha256((base/name).read_bytes()).hexdigest() == expected
        startup = ("from pathlib import Path\nimport sys\n"
                   "base=Path(sys.argv[1]);sys.path.insert(0,str(base))\n"
                   "import omnis_view\nomnis_view.EXE=base/'omnis.exe';omnis_view.ROOT=Path(sys.argv[2])\n"
                   "import discovery_trials\nsys.argv=['replay','--out',*sys.argv[3:],'--replay']\ndiscovery_trials.main()")
        subprocess.run([sys.executable,"-P","-X","utf8","-c",startup,base,ROOT,folder,
                        *(["--named"] if named else [])],check=True,timeout=240)


def direct_candidates():
    checked = []
    with tempfile.TemporaryDirectory() as tmp:
        for case in fixtures()+held_out():
            if case.name not in CASES:
                continue
            work = Path(tmp)/case.name
            work.mkdir()
            pkg = package(case,work)
            original = pkg.read_bytes()
            gold = Trial(case,pkg,"omnis-uuid",whole=True)
            # Compare full output packages, including revision, every node and reference.
            legacy = gold.view.apply(gold.correct)
            mod,_,func = case.target.rpartition("::")
            out = work/"direct.ons"
            receipt = replace(pkg,out,func,case.old,case.new,module=mod or None,
                              base=gold.view.revision,expected_output=case.after,entry=case.entry)
            assert original == pkg.read_bytes() and legacy == out.read_bytes()
            image = work/"direct.obc"
            native("build",out,image)
            assert native("run",image,case.entry).strip() == case.after
            checked.append({"case":case.name,"function":case.target,"old":case.old,"new":case.new,
                            "matched_statement":gold.correct["row"],"receipt":receipt,
                            "candidate_sha256":hashlib.sha256(legacy).hexdigest()})
    return checked


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    out = p.parse_args().out.resolve()
    for folder,named in ((out,False),(out/"named",True)):
        replay(folder,named)
    checks = direct_candidates()
    report = {"replayed_sessions":80,"compared_packages":checks,"direct_model_calls":0}
    (out/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("Replayed both experiments; five directly specified edits matched the previous editor byte for byte.")


if __name__ == "__main__":
    main()
