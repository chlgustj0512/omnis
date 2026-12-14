"""Development examples only. The sealed task sets are kept out of these tests."""
from trial_spans import *
import check_batch as batch
from functools import partial
from unicodedata import normalize
def tests(w):
    p=w/"old"
    shutil.copytree(before.BASE/"0",p)
    q=read(before.SUITE)["cases"][0]["steps"][0]["request"]
    def invoke(*args):return decode(call(*map(str,args),exe=EXE))
    def review(text,**opts):return anchor.review(p,text,IMAGE,invoke,**opts)
    result=review(q)
    assert result["status"]=="review"
    doc=result["evidence"]
    quotes=[h["text"]for h in doc["request"]["results"]]
    assert quotes==["오후","화분 하나에","201ml","185ml"]
    assert result["review"]["plan"]["changes"][0]["position"]==6
    assert doc["source"]["results"][0]["byteRange"]==read(OUT/"checks.json")["scoped"][5]["byteRange"]
    bad=[]
    for text in (q+" 말고 그대로 둬.",q.replace("오후","오후반"),q.replace("오후","새벽 오후"),
                 q.replace("하나","두 개"),q.replace("줄여","늘려"),q.replace("185ml","185m"),
                 q.replace("화분","화분 말고 시간"),q.replace("화분 하나에","화분당 말고"),
                 q.replace("하나에","하나에 주지 말고"),normalize("NFD",q),q.replace("오후에는 ","")):
        obj=review(text)
        assert obj["status"]in ("ask","held") and "proof" not in obj,text
        bad.append(obj["reason"])
    ticket=result["proof"]
    def reject(text,key):
        try:r=review(text,proof=key,out=w/"fail")
        except ValueError as err:bad.append(str(err))
        else:
            assert r["status"]!="saved"
            bad.append(r["reason"])
        assert not (w/"fail").exists()
    reject(q,dict(key="0"*64))
    reject(q.replace("줘.","주세요."),ticket)
    reject(q.replace("185","182"),ticket)
    f=p/"unit1.units"
    f.write_bytes(f.read_bytes()+b"\n")
    reject(q,ticket)
    # Exercise old batch checks through the new executable, including its error path.
    with patch.multiple(batch,BATCH=EXE,invoke=partial(batch.invoke,exe=EXE),many=partial(batch.many,exe=EXE)):
        old_checks=batch.checks(w)
    assert old_checks==dict(read(ROOT/"output/batch-0.23/checks.json"),binary=digest(EXE))
    return dict(binary=digest(EXE),quotes=quotes,refused=bad,batch=old_checks)
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=tests(Path(d))
    if "--record" in sys.argv:driver.sealed(OUT/"anchors.json",r)
    assert read(OUT/"anchors.json")==r
    print("PASS",len(r["refused"]),r["quotes"])
