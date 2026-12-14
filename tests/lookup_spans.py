"""A separate held-out cohort for mandatory, model-directed project inspection."""
from run_spans import t
from trial_spans import *
import run_spans
import explore_spans as reader
from contextlib import contextmanager
OUT=t.OUT/"lookup"
BASE=OUT/"trial"
LOCK=BASE/"protocol.json";PROJECTS=BASE/"projects.json";SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl";RESPONSES=BASE/"responses.jsonl"
PLAN=t.PLAN.with_name("LOOKUP-SPANS-PLAN.md")

def protocol():
    cfg=run_spans.protocol()
    cfg.update(prompt=reader.PROMPT,prior=digest(t.EXE.parent/"trial.json"),order=10621)
    for p in (Path(__file__),Path(reader.__file__),Path(run_spans.__file__),PLAN):
        cfg["files"][p.relative_to(ROOT).as_posix()]=digest(p)
    return cfg

@contextmanager
def shared():
    import projects_lookup_spans as corpus,requests_lookup_spans as requests
    with patch.multiple(t,BASE=BASE,LOCK=LOCK,PROJECTS=PROJECTS,SUITE=SUITE,LOG=LOG,
                        RESPONSES=RESPONSES,OUT=OUT,PROMPT=reader.PROMPT,choose=reader.choose,protocol=protocol),\
         patch.dict(sys.modules,projects_spans=corpus,requests_spans=requests):
        yield
if __name__=="__main__":
    assert __debug__
    if "--freeze" in sys.argv:
        BASE.mkdir(parents=True,exist_ok=True)
        assert not PROJECTS.exists() and not SUITE.exists()
        driver.sealed(LOCK,protocol())
        print("FROZEN",digest(LOCK))
    else:
        with shared():
            print("PASS",digest(SUITE),len(t.data()[2]),flush=True)
            if "--live" in sys.argv:
                t.play(True)
                driver.sealed(OUT/"trial.json",t.report())
            if "--replay" in sys.argv:t.play(False)
            if (OUT/"trial.json").exists():
                assert t.report()==read(OUT/"trial.json")
                print("PASS",t.report()["actualModelCalls"])
