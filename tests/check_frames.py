"""Test receiver layouts, argument permutations and failure metadata independently."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from random import Random
import sys
from build_frames import ROOT,BASE,BIN,DEST,INPUT,previous,PARENT,digest,execute
import check_widths as prior
from check_widths import independent,driver,read,wire,many,SAMPLE,prev

EXAMPLE=INPUT/"전달예제.omni"
ENTRIES={"main":"성공(0)","순서":"성공(7)","입력실패":'실패("E_RANGE")',"계산실패":'실패("E_RANGE")'}


def plans():
    jobs=[]
    rng=Random(124)
    def add(kind,args,want):
        jobs.append(("주소::"+kind,list(map(wire,args)),
                     f'실패("E_RV_{want}")' if isinstance(want,str) else "성공("+str(want)+")"))
    def frame(loc,it,depth,inside,result,tags):
        cells=1+loc+it+depth
        base=cells if inside or result or any(tags) else 0
        plan=[1+loc+it,base,((cells+base+1)//2)*16,10,12*result]
        for j,tag in enumerate(tags):
            plan.extend([j+1,10+j,(base+j+1)*tag,(20+j)*tag])
        add("함수틀",[loc,it,depth,inside,result,tags],plan)
    def call(h,exact,result,order):
        left=h-len(order)
        keep=0 if exact else min(4,left)
        plan=[left,10,12*result,exact,keep,*range(28,28+keep)]
        for j,p in enumerate(order):
            dest=p&7
            plan.extend([left+j,10+dest,20+dest if p>=8 else 0])
        add("호출순서",[h,exact,result,order],plan)
    for n in range(9):
        for mask in range(1<<n):
            tags=[(mask>>j)&1 for j in range(n)]
            frame(n+2,mask%3,12,0,0,tags)
            order=[i+8*tag for i,tag in enumerate(tags)]
            rng.shuffle(order)
            call(n+mask%7,0,mask%2,order)
            call(n+4,1,1-mask%2,order[::-1])
    frame(0,0,0,0,0,[])
    frame(2,3,248,0,0,[0,0])
    frame(2,3,121,0,1,[0,0])
    frame(2,3,121,1,0,[])
    call(253,0,0,[])
    good=len(jobs)
    for args in [[0,0,0,0,0,[1]],[2,1,1,0,0,[-1]],[2,1,1,0,0,[2]],
                 [-1,1,1,0,0,[]],[1,-1,1,0,0,[]],[1,0,-1,0,0,[]],[1,1,1,2,0,[]],[1,1,1,0,2,[]]]:
        add("함수틀",args,"FRAME")
    for args in [[254,0,0,0,0,[]],[127,0,0,0,1,[]],[127,0,0,1,0,[]],[9,1,1,0,0,[0]*9],[10**50,0,0,0,0,[]]]:
        add("함수틀",args,"LIMIT")
    for args in [[1,0,0,[0,1]],[2,0,0,[0,8]],[2,0,0,[1,1]],[2,0,0,[0,2]],[2,0,0,[-1]],
                 [2,0,0,[16]],[1,2,0,[]],[1,0,-1,[]]]:
        add("호출순서",args,"CALL")
    for args in [[9,0,0,list(range(9))],[254,0,0,[]]]:
        add("호출순서",args,"LIMIT")
    for i in range(0,len(jobs),24):
        sub=jobs[i:i+24]
        got=many(DEST/"relocation.obc",[(n,a) for n,a,_ in sub],exe=BIN)
        assert [x["value"] for x in got]==[v for _,_,v in sub],(i,got)
    return dict(accepted=good,rejected=len(jobs)-good,digest=sha256(wire(jobs).encode()).hexdigest())


def bundle(n):
    source="1 function take\n"+"".join(f"1-{i} input p{i} type:integer\n" for i in range(1,n+1))
    source+=f"1-{n+1} output integer\n1-{n+2} return "+"+".join(f"{i}*p{i}" for i in range(1,n+1))
    source+="\n2 function one\n2-1 output integer\n2-2 return 1\n3 function main\n3-1 output integer\n"
    return source+"3-2 return 100+take("+",".join(f"p{i}:{i}*one()" for i in range(n,0,-1))+")\n"


def integration():
    out=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        def compare(p,want,entry="main"):
            images=[]
            for k,exe in enumerate([PARENT,BIN]):
                dst=w/f"{len(out)}-{k}.bin"
                execute(exe,"build",p,dst,"--rv64",entry)
                images.append(dst.read_bytes())
            assert images[0]==images[1] and independent(images[1])[0]==want
            assert execute(BIN,"run-rv64",dst)==execute(BIN,"run",p,entry)==want
            out.append(dict(result=want,entry=entry,image=digest(dst),source=digest(p)))
        for name,want in ENTRIES.items():
            compare(EXAMPLE,want,name)
        p=w/"전달.omni"
        for n in range(1,9):
            p.write_bytes(bundle(n).encode())
            compare(p,str(100+sum(i*i for i in range(1,n+1))))
        for a,b in [(255,255),(256,0),(1,0),(127,128),(254,1)]:
            p.write_bytes(EXAMPLE.read_text("utf8").replace("second:unsigned<8>.of(0),first:unsigned<8>.checked(0)",
                f"second:unsigned<8>.of({b}),first:unsigned<8>.checked({a})").encode())
            compare(p,f"성공({a-b})" if b<=a<=255 else '실패("E_RANGE")')
    return out


def inherit(fn):
    with patch.multiple(prior,BIN=BIN,PARENT=PARENT,DEST=DEST,BASE=BASE,previous=previous):
        return fn()


def legacy():
    return inherit(lambda:prior.inherit(lambda:prior.prior.inherit(prev.legacy)))


def checked():
    data=inherit(prior.checked)
    data["frames"]=dict(binary=digest(BIN),parent=digest(PARENT),plans=plans(),integration=integration())
    return data


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    BASE.mkdir(exist_ok=True)
    if "--smoke" in sys.argv:
        print(len(integration()))
        print(plans())
    else:
        data=legacy() if "--legacy" in sys.argv else checked()
        for key,result in data.items():
            path=BASE/(key+".json")
            if "--record" in sys.argv:
                driver.sealed(path,result)
            assert read(path)==result
            print("PASS",key,digest(path))
