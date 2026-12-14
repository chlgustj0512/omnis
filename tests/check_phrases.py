"""Verify both address binding and refusal when even one quoted field is wrong."""
from phrases_lab import *
DEV="등반은 한 구간에 27m 대신 31m만 움직이게 해 줘."
QUOTES=["등반","한 구간에","27m","31m"]
def propose(v):
    return lambda msg,schema:wire(dict(zip(ph.FIELDS,v,strict=True)))
def tests():
    build()
    def verify(q,words1,words2,n=0):
        return ph.check(action,IMAGE,"판정하기",q,words1,words2,n)
    assert verify("1박 추가될 때마다",["방"],["박"])==3
    assert verify("1박 추가될 때마다",["방"],["박"],2)==-1
    assert verify("한 대에",["대"],["대"])==-1
    assert verify("두 대에",["대"],["일"])==0
    assert verify("박 수에 관계없이 방마다",["방"],["박"])==2
    assert verify("방당 1박마다",["방"],["박"])==4
    assert verify("방당 1박마다 빼고",["방"],["박"])==0
    assert ph.decode('{"대상":"등반","대상":"하산","기준":"당","이전":"27","이후":"31"}') is None
    assert ph.decode('{"대상":"등반","기준":"당","이전":"27","이후":"31","id":1}') is None
    assert ph.decode('{"대상":"등반","기준":"당","이전":27,"이후":"31"}') is None
    refused=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);p=w/"dev";c=old.example(p)
        for i,step in [(4,1),(6,0)]:
            q=read(old.SUITE)["cases"][i]["steps"][step]["request"]
            assert run(old.BASE/str(i),q,"original")["status"]=="ask"
            assert run(old.BASE/str(i),q)["status"]=="review"
        for m in range(4):
            wrong=QUOTES[:];wrong[m]=["하산","구간","31m","27m"][m]
            r=run(p,DEV,"always",propose(wrong))
            assert r["status"]=="held" and r["reason"]=="quote"
            refused.append(r["reason"])
        for q in ("등반은 한 구간에 27m 대신 30cm만 움직이게 해 줘.",
                  "등반은 한 구간에 27m에서 22m로 올려 줘.",
                  "등반은 두 구간에 27m 대신 31m만 움직이게 해 줘.",
                  "등반은 1시간마다 말고 한 구간에 27m 대신 31m만 움직이게 해 줘.",
                  "등반 하산은 한 구간에 27m 대신 31m만 움직이게 해 줘.",
                  "등반은 한 구간에 27m 대신 31m만 움직이게 해 줘. 하산도 바꿔.",
                  "등반은 한 구간에 27m 대신 31m만 움직이게 해 줘.\n",
                  "등반은 한 구간에 27m 대신 31m만 움직이게 해 주지 마."):
            r=run(p,q)
            assert "proof" not in r,q
            refused.append(r["reason"])
        assert run(p,old.DEV[0],"fallback")["proof"]["reader"]=="original"
        answers=[run(p,DEV,a,propose(QUOTES))for a in ("local","always","fallback")]
        assert answers[0]["review"]==answers[1]["review"]==answers[2]["review"]
        ticket=answers[2]["proof"]
        assert ticket["quote"]==QUOTES
        def reject(q,proof):
            try:r=run(p,q,"fallback",proof=proof,out=w/"fault")
            except ValueError as e:
                assert str(e)in ("E_EXPECT","E_REGISTRATION","E_READER"),e
                refused.append(str(e))
            else:
                assert r["status"]!="saved"
                refused.append(r["reason"])
            assert not (w/"fault").exists()
        reject(DEV.replace("31m","32m"),ticket)
        reject(DEV.replace("줘.","주세요."),ticket)
        reject(DEV,dict(ticket,quote=["등반","한 구간에","27","31"]))
        reject(DEV,dict(ticket,reader="always"))
        unit=p/"unit1.units";content=unit.read_bytes()
        unit.write_bytes(content+b"# stale\n")
        reject(DEV,ticket)
        unit.write_bytes(content)
        r=run(p,DEV,"fallback",proof=ticket,out=w/"result")
        assert r["status"]=="saved" and signature(p)==c["files"]
        assert run(w/"result",old.DEV[1].replace("33m","31m").replace("31m로","35m로"))["status"]=="review"
        return dict(compiler=digest(EXE),engine=digest(READER),files=c["files"],session=r["session"],refused=refused)
if __name__=="__main__":
    assert __debug__
    result=tests()
    if "--record" in sys.argv:driver.sealed(OUT/"checks.json",result)
    assert result==read(OUT/"checks.json");print("PASS",result["refused"])
