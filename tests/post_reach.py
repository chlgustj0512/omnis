"""No live inference, no substitution for the 116 results. Check veto costs on old proposals."""
import trial_reach as t
from trial_reach import f,ROOT,BASE,OUT,read,lines,digest,Path,tempfile,patch
veto=f.module("evidence_veto",ROOT/"src/tools/reach_evidence.py")
intent=f.prior.reader.core
original=f.Editor

class Guard(veto.Veto,original):
    signals=staticmethod(intent.signals)

def check():
    projects=read(t.PROJECTS)["projects"]
    cases=read(t.SUITE)["cases"]
    turns=lines(t.RESPONSES)
    result=[]
    with patch.object(f,"Editor",Guard):
        for row in lines(t.LOG):
            if not row["verdict"]["saved"]:
                continue
            i,arm=row["project"],row["arm"]
            raw=[q for q in turns if q["project"]==i and q["arm"]==arm]
            def fetch(m,s,j):
                assert raw[j]["messages"]==m and raw[j]["schema"]==s
                return raw[j]["reply"]
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                r=f.evaluate(BASE/str(i),Path(d),projects[i],cases[i],arm,fetch)
                assert len(r["turns"])==len(raw)
                if r["status"]=="ask":
                    assert "preview-literals" not in r["commands"] and "save-literals" not in r["commands"]
                    assert not (Path(d)/"result").exists()
                else:
                    assert r["verdict"]==row["verdict"]
            result.append(dict(case=i+1,arm=arm,wasCorrect=row["verdict"]["complete"],
                          question=r["turns"][-1]["result"].get("question"),saved=r["verdict"]["saved"]))
    assert all(not x["saved"] or x["wasCorrect"] for x in result)
    assert all(x["question"] for x in result if x["case"]==12)
    return dict(scope="saved-only-posthoc",inputs=digest(t.RESPONSES),trial=digest(t.LOG),
                source=digest(Path(veto.__file__)),signals=digest(Path(intent.__file__)),rows=result)

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=check()
    t.seal(OUT/"evidence.json",data)
    early=read(OUT/'post.json')
    for before,after in zip(early['rows'],data['rows'],strict=True):
        assert bool(before['question'])==bool(after['question']) and dict(before,question=after['question'])==after
    print(data["rows"])
