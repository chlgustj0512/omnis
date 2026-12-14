"""Compare cold user paths on exactly the same linked input. Separate a prebuilt run."""
from test_instruction import ROOT,EXE,BEFORE,Path,save,get,checked,tempfile,sys,digest,trace
from test_instruction_links import SAMPLE
from review_fold_file import sample
from statistics import median

def summarize(trials):
    data={}
    for key in ("previous","current","go","prebuilt"):
        rows=[r for r in trials if r["mode"]==key]
        assert len(rows)==8 and {r["order"] for r in rows}==set(range(4))
        data[key]=dict(ms=round(median(sum(cmd["ms"]for cmd in row["calls"])for row in rows),3),
                      maxBytes=max(cmd["peakWorkingSet"]for row in rows for cmd in row["calls"]))
    return data
def measure(w):
    args=trace.example()[1:]
    ref=w/"already.obc"
    checked(BEFORE,"build",SAMPLE,ref,*args)
    assert digest(ref)==get("games")["variants"][2]["artifact"]
    def invoke(exe,*args):
        code,raw,err,usage=sample([exe,*args])
        assert not code and not err
        if args[0]!="build":assert raw.strip()==b"39"
        return dict(operation=args[0],**usage)
    trials=[]
    names=["previous","current","go","prebuilt"]
    for round_id in range(8):
        order=names[round_id%4:]+names[:round_id%4]
        for j,key in enumerate(order):
            if key=="go":calls=[invoke(EXE,"go",SAMPLE,*args)]
            elif key=="prebuilt":calls=[invoke(EXE,"run",ref)]
            else:
                target=w/f"{round_id}-{key}.obc"
                tool=BEFORE if key=="previous"else EXE
                calls=[invoke(tool,"build",SAMPLE,target,*args),invoke(tool,"run",target)]
                assert digest(target)==digest(ref)
            trials.append(dict(mode=key,round=round_id,order=j,calls=calls))
    return dict(binary=digest(EXE),before=digest(BEFORE),image=digest(ref),score=39,
                trials=trials,results=summarize(trials))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=measure(Path(d))
    save("linked-times",r)
    print("PASS",r["results"])
