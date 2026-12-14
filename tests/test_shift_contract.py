"""Signed offsets in the checker. Compare against repeated simultaneous assignments."""
import shifts_release as rel
from test_build_shifts import *
from random import Random
from unittest.mock import patch
import test_transfer_contract as prior
RULE=ROOT/"src/bootstrap/bind/반복증감.omni"

def addcase(n=128,initial=0,calc="total + 1",test="total = 16384"):
 return BAD+entry(simple,[start,f"var total type:integer value:{initial}",f"loop mode:times count:128\n3-4-1 loop mode:times count:{n}\n3-4-1-1 set target:total value:{calc}","조건 값:("+test+")\n3-5-1 참일때\n3-5-1-1 "+walk("x","3-5-1-1")+"\n3-5-2 거짓일때","return ok(total)"])

def oracle(links,shifts,n):
    state=[0]*len(links)
    for _ in range(n):state=[d+(state[k-1] if k<=len(links) else 0) for k,d in zip(links,shifts)]
    return state

def run_vectors(w,old):
    rand=Random(3262)
    vectors=[]
    for n in range(129):
        width=rand.randrange(1,12)
        links=[rand.randint(1,width+2) for _ in range(width)]
        vectors.append((links,[rand.randint(-2**45,2**45) for _ in links],n))
    vectors.extend((list(range(2,33))+[1],[(-1)**j*2**45 for j in range(32)],n) for n in (1,2,31,32,33,127,128))
    vectors.extend([([],[],0),([],[],128),([1],[2**45],128),([1],[-2**45],128),([1,4,2],[-3,7,2],8)])
    outcomes=[]
    for pos in range(0,len(vectors),20):
        bunch=vectors[pos:pos+20]
        items=",".join(f"전파(누적(links:{json.dumps(links)},shifts:{json.dumps(shifts)},rounds:{n}))" for links,shifts,n in bunch)
        code=RULE.read_text(encoding="utf8")+f"""
47 함수 시험 모듈:반복증감 범위:공개
47-1 출력 결과<목록<목록<정수>>,글자>
47-2 반환 성공([{items}])
"""
        p=w/f"vector{pos}.omni";p.write_bytes(code.encode())
        images=[]
        for j,tool in enumerate((EXE,old,TOOL,FRESH,STRESS)):
            b=w/f"v{pos}-{j}.obc";ok(tool,"build",p,b);images.append(digest(b))
            value=ok(tool,"run",b,"반복증감::시험").decode().strip()
            assert value.startswith("성공(") and value.endswith(")")
            result=json.loads(value[3:-1])
            assert result==[oracle(links,shifts,n) for links,shifts,n in bunch]
        assert len(set(images))==1
        outcomes.append(dict(source=digest(p),image=images[0],vectors=bunch,answers=result))
    failures={}
    for j,(places,shifts,num,err) in enumerate([([1],[1],129,"REPEAT_RANGE"),([1],[1],-1,"REPEAT_RANGE"),
        ([0],[1],3,"REPEAT_PLACE"),([-1],[1],1,"REPEAT_PLACE"),([1],[],1,"SHIFT_WIDTH"),
        ([],[1],0,"SHIFT_WIDTH"),([1]*33,[1]*33,2,"SHIFT_WIDTH")]):
        p=w/f"bad{j}.omni"
        code=RULE.read_text(encoding="utf8")+f"""
47 함수 시험 모듈:반복증감 범위:공개
47-1 출력 결과<목록<정수>,글자>
47-2 반환 누적(links:{places},shifts:{shifts},rounds:{num})
"""
        p.write_bytes(code.encode())
        b=w/f"invalid-{j}.obc";ok(TOOL,"build",p,b)
        v=ok(TOOL,"run",b,"반복증감::시험").decode().strip()
        assert v.startswith("실패(") and "E_"+err in v
        failures[str(j)]=v
    return dict(source=digest(RULE),total=len(vectors),outcomes=outcomes,failures=failures)


def mutations(w,old):
    base=(STAGE/"contracts.omni").read_text(encoding="utf8")
    folder=w/"fault";folder.mkdir()
    for f in FILES:
        if f!="contracts.obc":(folder/f).write_bytes((STAGE/f).read_bytes())
    exe=folder/FILES[0]
    p=packed(w,"check",addcase())
    b=w/"normal.obc";ok(TOOL,"build",p,b)
    saved=w/"saved.obc";saved.write_bytes(b.read_bytes())
    expected=json.loads(ok(TOOL,"check-tasks",b))
    # A checker explicitly supplied from the last release can use the seed fallback.
    z=w/"legacy.obc"
    assert json.loads(ok(TOOL,"build",p,z,"--checker",old.parent/"contracts.obc","--review-tasks"))["taskFlow"]==expected
    assert digest(b)==digest(z)
    result={}
    for name,change in (("identity","성공(shifts)"),("wrong","성공(zeros)"),("short","성공([1])"),
                        ("big","성공([9999999999999999999999])"),("refused",'실패("no")')):
        key="646-14 반환 성공(accumulated.shifts)"
        assert base.count(key)==1
        code=base.replace(key,"646-14 반환 "+change)
        spec=w/f"{name}.omni";spec.write_bytes(code.encode())
        image=w/f"{name}.obc";ok(FRESH,"build",spec,image)
        (folder/"contracts.obc").write_bytes(image.read_bytes())
        for args in (["check-tasks",b],["build",p,saved,"--review-tasks"]):
            r=execute(exe,*args)
            assert r.returncode and b"E_BIND_PROFILE" in r.stderr and not r.stdout and digest(saved)==digest(b),(name,r.stderr)
        result[name]=digest(image)
    return result


def legacy(w):
    # Preserve the #31 improvement check relative to its original #30 control.
    with patch.object(prior.rel,"setup",rel.setup),patch.multiple(prior,FRESH=FRESH,STRESS=STRESS):
        v=prior.collect(w)
        assert v["programs"]==rel.prior("contract")["programs"]
        return v

if __name__=="__main__":
    rel.setup()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        if __import__("sys").argv[1:]==["prior"]:save("contract",legacy(w))
        else:
            old=rel.previous(w)
            save("vectors",dict(toolSha256=tools(),vectors=run_vectors(w,old),mutations=mutations(w,old)))
