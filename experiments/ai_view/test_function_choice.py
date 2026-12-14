"""Exercise a live, revision-bound read-only selection through the documented CLI."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from export_contract import FunctionChoice, expand
from omnis_view import ROOT


def exchange(package, action, replacement=None, expect=0, shared=False):
    cmd = [sys.executable, "-X", "utf8", str(Path(__file__).with_name("export_contract.py")), str(package),
           "SHA256", "--select", *(["--shared-result"] if shared else [])]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        menu = json.loads(p.stdout.readline())
        if replacement is not None:
            package.write_bytes(replacement)
        payload = action if isinstance(action,bytes) else json.dumps(action,ensure_ascii=False).encode()
        out, err = p.communicate(payload + b"\n", timeout=30)
        assert p.returncode == expect, (p.returncode, err)
        if expect:
            assert not out and err
            return err.decode("utf8")
        ans = json.loads(out)
        assert not err and ans["review"] == menu["view"]["review"] and ans["packageId"] == menu["view"]["packageId"]
        return menu, ans["selection"]


def main():
    original = (ROOT/"output/bootstrap-hash-0.23/파일지문.ons").read_bytes()
    newer = (ROOT/"output/fold-file-0.23/파일지문.ons").read_bytes()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        package = Path(tmp)/"copy.ons"
        package.write_bytes(original)
        for shared in (False,True):
            menu, stop = exchange(package, {"action":"skip"}, shared=shared)
            assert stop == {"kind":"skip"}
            rows = expand(menu["view"]["contract"])
            allowed = menu["schema"]["properties"]["action"]["enum"]
            assert allowed == ["skip", *["call:"+r["name"] for r in rows]]
            for row in rows:
                _, res = exchange(package, {"action":"call:"+row["name"]}, shared=shared)
                assert res == {"kind":"function","name":row["name"],"id":row["id"],"inputs":len(row["inputs"])}
        for bad in ({"action":"call:없는함수"}, {"action":True}, {"action":"skip","inputs":0}, {}, [],
                    b'{"action":"call:x","action":"skip"}'):
            exchange(package,bad,expect=2)
        assert package.read_bytes() == original
        assert "revision changed" in exchange(package, {"action":"skip"}, newer, expect=2)
        assert package.read_bytes() == newer
    # A function named skip is callable separately from the protocol's skip action.
    view = {"packageId":"p","review":"r","contract":{"entries":[
        {"kind":"function","name":"skip","id":"f","inputs":[]},{"kind":"record","name":"T","id":"t"}]}}
    choice = FunctionChoice(view)
    assert choice.resolve({"action":"call:skip"},view)["id"] == "f"
    assert choice.schema()["properties"]["action"]["enum"] == ["skip","call:skip"]
    try:
        choice.resolve({"action":"skip"},{**view,"packageId":"q"})
    except ValueError:
        pass
    else:
        raise AssertionError("A different package was accepted")
    print("PASS live CLI selection, both projections, exact input counts and IDs, alternate revision, package, invalid replies and skip collision")


if __name__ == "__main__":
    main()
