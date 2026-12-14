"""Separate repeated timings from the long regression run. Keep both sets."""
import json
from pathlib import Path
import tempfile
from statistics import median
from review_build_cases import OUT,ROOT,STAGE,FILES,EXAMPLE,TOOL,Counts,MODES,previous,one,fixture,digest,sample

def main():
    costs=json.loads((OUT/"cost.json").read_bytes())
    count=Counts()
    info={"toolSha256":{n:digest(STAGE/n) for n in FILES},"edits":{},"builds":{}}
    assert info["toolSha256"]==costs["toolSha256"]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d);old=previous(work)
        for n in (3,24,97):
            sub=work/str(n);sub.mkdir()
            src,tag,order,_=fixture(sub,n)
            case=costs["cases"][str(n)]
            rows={k:[] for k in MODES}
            for i in range(6):
                for mode in MODES if i%2==0 else MODES[::-1]:
                    r=one(sub/(mode+str(i)),src,tag,order,mode,old,i%3,count)
                    assert r.pop("events")==case[str(i)][mode]["events"] and r["images"]==case[str(i)][mode]["images"]
                    rows[mode].append(r)
            info["edits"][str(n)]={"samples":rows,"medians":{m:{k:median(x[k] for x in v) for k in ("ms","peak")} for m,v in rows.items()}}
            print(n,info["edits"][str(n)]["medians"],flush=True)
        repeat=work/"대조97.omni"
        repeat.write_bytes("".join(f"{i} function f{i}\n{i}-1 input a type:option<integer>\n{i}-2 output integer\n"
            f"{i}-3 대조 값:a\n{i}-3-1 경우 패턴:있음(x)\n{i}-3-1-1 반환 x\n{i}-3-2 경우 패턴:없음\n{i}-3-2-1 반환 0\n"
            for i in range(1,98)).encode())
        for src in (EXAMPLE,repeat):
            base=costs["builds"][src.name]
            assert digest(src)==base["sourceSha256"]
            samples={"previous":[],"current":[]}
            for i in range(12):
                pair=(("previous",old),("current",TOOL))
                for mode,exe in pair if i%2==0 else pair[::-1]:
                    dst=work/f"{src.stem}-{mode}-{i}.obc"
                    rc,out,err,row=sample([exe,"build",src,dst])
                    assert not rc and not err and digest(dst)==base["obcSha256"]
                    samples[mode].append(row)
            info["builds"][src.name]={"samples":samples,"medians":{m:{k:median(x[k] for x in v) for k in ("ms","peakWorkingSet")} for m,v in samples.items()}}
            print(src.name,info["builds"][src.name]["medians"],flush=True)
    (OUT/"timings.json").write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__":main()
