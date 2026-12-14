"""Run just the published stream tests offline in a fresh extraction."""
from pathlib import Path
from tempfile import TemporaryDirectory
import stream_edit as edit
import stream_guards as guards
import stream_kit as bundle
from stream_edit import ROOT,OUT,EXE,digest
from text16_vectors import read

def main():
    if not __debug__:raise ValueError("Assertions required")
    for name,expected in read(ROOT/"files.json").items():
        assert digest(ROOT/name)==expected,name
    assert digest(EXE)=="6119e9c7c13ac544d83827a7536b7ca0bacbea077c02d9603c06a4f9a230df83"
    (ROOT/"tmp").mkdir(exist_ok=True)
    for name,probe in (("edits",edit.success_cases),("guards",guards.check)):
        with TemporaryDirectory(dir=ROOT/"tmp",prefix="독립 시험 ") as tmp:
            assert probe(Path(tmp))==read(OUT/(name+".json"))
            print("PASS",name,flush=True)
    assert bundle.kit()==read(OUT/"kit.json")
    print("PASS kit")
if __name__=="__main__":main()
