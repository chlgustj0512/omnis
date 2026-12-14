"""Compare identical bytecode and alternate pair order twelve times, including negative controls."""
from test_truth_demand import programs,rel,read,tools,digest,PRIOR,ROOT,save,Path,tempfile
from review_reread import measure

def main():
    cases=read("demand")["cases"]
    rows={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=rel.previous(w)
        for k,text,*_ in programs():
            if k in ("wide9","wide16","all9","equal9","needed9","alias16","tri2","deadInside","effectand","backEdge"):
                rows[k]=measure(w,old,k,text,cases[k])
                print(k,[(v["states"],v["ms"],v["peakWorkingSet"]) for v in rows[k].values()])
    save("timings",dict(toolSha256=tools(),prior=digest(PRIOR),cases=rows))
if __name__=="__main__":main()
