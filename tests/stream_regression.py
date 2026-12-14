"""Run the original tests on the new host, with the original evidence kept read-only."""
from functools import partial
from unittest.mock import patch
import json
import text16_vectors as v
import text16_stream as counts
import text16_regression as library
import native_diagnostics as diagnostic
from text16_vectors import ROOT,OUT as PREVIOUS,PARENT,digest,read,save

OUT=ROOT/"output/stream-0.23"
EXE=OUT/"omnis.exe"

def check():
    cli=partial(v.cli,exe=EXE)
    with patch.multiple(diagnostic,EXE=EXE,OLD=diagnostic.EXE,cli=cli,run=partial(diagnostic.run,exe=EXE)):
        answer=diagnostic.check()
        assert json.loads(json.dumps(answer))==read(PARENT/"native.json")
    print("diagnostics",len(answer["errors"]),flush=True)
    with patch.multiple(v,EXE=EXE,cli=cli),patch.multiple(counts,EXE=EXE,cli=cli),patch.multiple(library,EXE=EXE,cli=cli):
        vectors=v.check()
        assert vectors==dict(read(PREVIOUS/"vectors.json"),executable=digest(EXE))
        print("vectors",vectors["official"],vectors["extra"],flush=True)
        normal=library.check()
        assert normal==read(PREVIOUS/"regression.json")
        print("library",normal["ranges"],flush=True)
        counted=counts.check()
        assert counted==read(PREVIOUS/"stream.json")
    return dict(executable=digest(EXE),comparedTo=digest(PARENT/"omnis.exe"),
                previousErrors=len(answer["errors"]),oldTickets=True,
                vectors=vectors["officialChecks"]+vectors["extraChecks"],
                library=normal,foldFiles=counted)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check()
    save(OUT/"regression.json",result)
    print("PASS",result["vectors"],result["foldFiles"]["crossings"])
