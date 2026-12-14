"""One offline replay. Measurements and older source releases are read only."""
from review_restore_columns import (ROOT, OUT, ARMS, MODELS, QUESTIONS, SEEDS, get, save, metrics, tools,
                                    wire, evaluate, digest, Path, tempfile, json, median, Counts, request)
from test_restore_columns import compare,older
from export_restore_columns import data,render,PAGE,TEMPLATE
from pypdf import PdfReader
from benchmark import summarize_model
import sys,re
from itertools import product

PRE=ROOT/"output/row-stream-0.23"
CTRL=ROOT/"output/ai-view-0.22"
TESTS=ROOT/"tests"
PDF=ROOT/"output/pdf/OMNIS_AI검토표_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/RESTORE-COLUMNS.md"
FILES=[PDF,DOC,TEMPLATE,ROOT/"tmp/pdfs/review_restore_columns.py",
       *(ROOT/"experiments/ai_view"/(k+".py") for k in
         ("restore_columns","restore_query","restore_trace","restore_selection","benchmark","model_trials")),
       *(TESTS/(k+".py") for k in ("trial_restore_columns","review_restore_columns","test_restore_columns",
         "export_restore_columns","verify_restore_columns","check_restore_columns","restore_expected",
         "trial_restore","trial_restore_query","review_restore","review_restore_query","review_field_model")),
       CTRL/"comparison.json",*(CTRL/"surfaces"/k for k in ("model-trials.jsonl","model-summary.json","model-config.json"))]

def controls(folder):
    sub=CTRL/"surfaces";count=Counts()
    for f in ("model-config.json","model-trials.jsonl"):
        (folder/f).write_bytes((sub/f).read_bytes())
    summarize_model(folder,count)
    summary=json.loads((folder/"model-summary.json").read_bytes())
    assert summary==json.loads((sub/"model-summary.json").read_bytes())
    assert len(summary)==8 and sum(v["trials"] for v in summary.values())==48
    cases=json.loads((CTRL/"comparison.json").read_bytes())["cases"]
    total=0
    for case in cases.values():
        for v in case["views"].values():
            assert count(v["text"])==v["tokens"] and len(v["text"].encode())==v["bytes"]
            total+=1
    assert total==52
    return dict(views=total,inputs=list(cases),priorTasks=48,
                functions97={k:v["tokens"] for k,v in cases["97-functions"]["views"].items()},
                arms={k:{q:v[q] for q in ("trials","verified","retry_count","serialized_per_verified")}
                      for k,v in summary.items()})

def check_prior():
    previous=json.loads((PRE/"verification.json").read_bytes())
    assert previous["tools"]==tools()
    assert all(digest(ROOT/f)==h for f,h in previous["sourceSha256"].items())
    assert all(digest(PRE/f)==h for f,h in previous["outputSha256"].items())
    prior=ROOT/"output/restore-query-0.23"
    assert digest(prior/"verification.json")==previous["priorReceipt"]
    assert all(digest(prior/f)==h for f,h in older("verification")["output"].items())

def verify(w):
    check_prior()
    source=controls(w)
    print("PASS 52 views, three tokenizers, 48 prior tasks",flush=True)
    scores=get("scores");timing=get("timing")
    assert scores==evaluate(w)[0] and timing==metrics(scores,timing["calls"])
    for i,m,s in product(range(len(QUESTIONS)),MODELS,SEEDS):
        a,b=[request(i,arm,m,s) for arm in ARMS]
        panels=[json.loads(t["messages"][1].pop("content")) for t in (a,b)]
        assert a==b and panels[0]["request"]==panels[1]["request"]==QUESTIONS[i][1]
        assert panels[0]["menu"]["key"]==panels[1]["menu"]["key"]
    for arm,outcomes in zip(ARMS,[(12,3,29,4),(10,4,26,8)]):
        g=scores["summary"][arm]["both"]
        assert tuple(g[k] for k in ("edited","hold","wrong","missed"))==outcomes
        assert g["invalid"]==0 and g["responses"]==48
    for t in scores["trials"]:
        assert (t["candidate"] is not None)==bool(t["expected"] and t["picked"]==t["expected"])
        if not t["candidate"]:assert all(v["command"][0] in ("diff-args","plan-undo") for v in t["commands"])
    print("PASS 96 local replies, native diff/preview/restore/verify/build",flush=True)
    projection=get("projection")
    assert projection==compare()
    perf=get("cost")
    for mode,x in perf["summary"].items():
        rows=[r for r in perf["runs"] if r["mode"]==mode]
        assert len(rows)==3 and all(r["rows"]==144 for r in rows)
        assert all(x[k]==median(r[k] for r in rows) for k in x)
    assert render(data())==PAGE.read_bytes()
    assert get("screen")==dict(widths=[375,1120],pairs=96,comparisonsPerWidth=48,sha256=digest(PAGE),externalRequests=0)
    pdf=PdfReader(PDF)
    assert len(pdf.pages)==2
    for i,p in enumerate(pdf.pages):
        assert p["/Annots"][0].get_object()["/Dest"][0].idnum==pdf.pages[1-i].indirect_reference.idnum
        assert all(s in p.extract_text() for s in (["복구","6,535.25","7,327.50"] if not i else ["135,410","26.41%","144"]))
    for ref in re.findall(r"\]\(([^)]+)\)",DOC.read_text(encoding="utf8")):
        p=(DOC.parent/ref).resolve()
        assert p.is_relative_to(ROOT) and (p.is_file() or p==OUT/"verification.json"),ref
    return dict(format="omnis-restore-columns-check/1",tools=tools(),prior=digest(PRE/"verification.json"),
        newTrials=96,priorControls=source,restored=projection["records"],refusals=projection["refused"],
        archiveTokens=projection["totals"],screen=get("screen"),
        sha256={p.relative_to(ROOT).as_posix():digest(p) for p in FILES},
        output={p.relative_to(OUT).as_posix():digest(p) for p in sorted(OUT.rglob("*"))
                if p.is_file() and p!=OUT/"verification.json"})

if __name__=="__main__":
    if not __debug__:raise SystemExit("Run without -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        result=verify(Path(folder))
    if sys.argv[1:]==["--record"]:save("verification",result)
    assert result==get("verification")
    print("PASS",digest(OUT/"verification.json"))
