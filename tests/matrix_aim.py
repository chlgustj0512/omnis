"""Independent column oracle for both entry points, including invalid inputs."""
from collections import Counter
from random import Random
from tempfile import TemporaryDirectory
from pathlib import Path
import json,sys
import trial_aim as t
from native_echo import run,rows_args

def cases():
    rng=Random(721476)
    for width in range(2,17):
        for height in (1,2,4,9):
            for variant in range(4):
                rows=[]
                for _ in range(height):
                    row=[0]
                    while len(row)<width:
                        row.append(rng.randrange(max(row)+2))
                    rows.append(row)
                j=rng.randrange(1,width)
                if variant==0:
                    rows[0][1:]=[1]*(width-1)
                    want=[row[j] for row in rows]
                elif variant==1:
                    want=[max(rows[0])+1]+[0]*(height-1)
                elif variant==2:
                    want=[rng.choice(row) for row in rows]
                    want[0]=1
                else:
                    rows[0][1:]=[1]*(width-1)
                    want=[1]+[0]*(height-1)
                yield 'normal',want,rows
    yield 'boundary',[15]*128,[list(range(16))]*128
    yield 'boundary',[16]*128,[list(range(16))]*128
    for code,want,rows in [
        ("ROWS",[],[]),("ROWS",[1]*129,[[0,1]]*129),("ROWS",[1,2],[[0,1]]),
        ("WIDTH",[1],[[0]]),("WIDTH",[1],[[0]*17]),("WIDTH",[1,0],[[0,1],[0,1,1]]),
        ("CODE",[-1],[[0,1]]),("CODE",[3],[[0,0,1]]),("CODE",[3],[[0,1]]),
        ("LABEL",[1],[[1,1]]),("LABEL",[1],[[0,-1]]),("LABEL",[1,1],[[0,0],[0,2]]),
        ("NO_CHANGE",[0,0],[[0,1],[0,1]])]:
        yield 'E_AIM_'+code,want,rows

def check():
    with TemporaryDirectory(dir=t.ROOT/"tmp") as tmp:
        target=Path(tmp)/"목표.obc"
        run("build",t.RULE,target)
        assert target.read_bytes()==t.LIB.read_bytes()
    totals=Counter()
    pending=[]
    def flush():
        if not pending:return
        doc=json.loads(run("run-many",t.LIB,*rows_args([a for a,b in pending])))
        assert doc["imageSha256"]==t.digest(t.LIB)
        for ((name,args),want),res in zip(pending,doc["results"],strict=True):
            assert (res["entry"],res["args"],res["value"])==(name,args,want),(name,want,res)
        pending.clear()
    for tag,want,rows in cases():
        totals[tag]+=1
        if tag.startswith("E_"):expected=f'실패("{tag}")'
        else:
            ids=[i for i,col in enumerate(zip(*rows,strict=True)) if i and list(col)==want]
            expected=f"성공({ids})"
        args=[json.dumps(v,separators=(",",":")) for v in (want,rows)]
        for name in ("목표::일치","목표::matchingPlans"):
            if len(pending)>=20 or sum(len(x)for (n,a),b in pending for x in a)+sum(map(len,args))>9000:flush()
            pending.append(((name,args),expected))
    flush()
    return dict(inputs=sum(totals.values()),calls=2*sum(totals.values()),counts=dict(totals),
                compiler=t.digest(t.EXE),image=t.digest(t.LIB),source=t.digest(t.RULE))
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check()
    path=t.OUT/"matrix.json"
    if "--record" in sys.argv:t.seal(path,result)
    assert t.read(path)==result
    print(result)
