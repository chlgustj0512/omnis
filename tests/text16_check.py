"""Recheck the pinned module without fetching data, relying on the working directory, or loading AI."""
from text16_vectors import ROOT,OUT,EXE,digest,read,check as vectors
import text16_regression,text16_stream,text16_view,text16_kit

def main():
    if not __debug__:raise ValueError("Assertions required")
    assert digest(EXE)=="a1f6f73e9de49b9540b57704b2295e1f842dfe5eddde02c3fbe0ff28497e1da8"
    (ROOT/"tmp").mkdir(exist_ok=True)
    for name,probe in [("vectors",vectors),("regression",text16_regression.check),
                       ("stream",text16_stream.check),("kit",text16_kit.kit)]:
        assert probe()==read(OUT/(name+".json")),name
        print("PASS",name,flush=True)
    view=text16_view.VIEW
    assert view.read_bytes()==text16_view.render(text16_view.data())
    assert digest(view)==read(OUT/"screen.json")["sha256"]
    print("PASS viewer data",flush=True)
if __name__=="__main__":main()
