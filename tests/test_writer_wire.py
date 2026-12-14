"""OBC boundaries with an independent oracle and fault injection in actual checker images."""
from test_writer import (ROOT, OUT, EXE, BEFORE, PRIOR, Path, tempfile, json, sys, checked, digest, get, save,
                         compile_stats, sha256, shutil, base)
from random import Random
from itertools import product
from collections import Counter

def oracle(form,n,aux,same):
    if form==0:
        data=[]
        while n>=128:
            n,r=divmod(n,128);data.append(r+128)
        return bytes([*data,n])
    if form==1:
        return bytes([min(n,31)+same*32+(not aux)*64])+ (bytes([n-31]) if n>=31 else b"")
    assert form==2
    return n.to_bytes(aux,'little')

def record(cell):
    kind,n,width,same=cell
    return f'실행기록::기록칸(form:{kind},value:{n},width:{width},same:{"참" if same else "거짓"})'

def direct():
    rnd=Random(47719)
    def run(entry,*args):
        a=[x for p in args for x in ("--arg",p)]
        return checked(EXE,"run",EXE.parent/"contracts.obc","실행기록::"+entry,*a).stdout.decode().strip()
    def serialize(sample):
        return run("직렬화","["+",".join(map(record,sample))+"]")
    def match(actual,expected):
        assert actual.startswith("성공(") and bytes(json.loads(actual[3:-1]))==expected,actual[:112]
    nums=[0,1,2**31-1]+[2**i+j for i in (7,14,21,28)for j in (-1,0,1)]
    cells=[(0,n,0,0)for n in nums+[rnd.randrange(2**31)for _ in range(160)]]
    cells.extend((1,op,t,s)for op,t,s in product(range(45),[0,32],[0,1]))
    cells.extend((2,n,k,0)for k in range(1,9) for n in [0,1,2**(k*8)-1]+[rnd.randrange(2**(k*8))for _ in range(15)])
    rnd.shuffle(cells)
    for i in range(0,len(cells),24):
        group=cells[i:i+24];match(serialize(group),b"".join(oracle(*x)for x in group))
    bad=[(0,-1,0,0),(0,2**31,0,0),(1,45,0,1),(1,1,-1,1),(2,-1,1,0),
         (2,2**64,8,0),(2,256,1,0),(2,0,0,0),(2,0,9,0),(3,0,0,0)]
    for cell in bad:assert serialize([cell]).startswith('실패("E_WIRE_')
    def flag(x):return "참" if x else "거짓"
    heads=0
    for v,m,cap in product(range(1,4),range(4),range(9)):
        tasks=int(cap>0);scope=max(0,cap-1);mask=heads%16
        args=[str(v),str(m),flag(tasks),str(scope),flag(mask&1),flag(mask&2),str(mask>>2)]
        tail=[8+scope if tasks else 7,v,m]if tasks or m&2 else [v+3*m]
        prefix=[16+i for i in reversed(range(4))if mask&(1<<i)]
        match(run("머리",*args),b"OBC1\r\n\x1a\n"+bytes(prefix+tail))
        heads+=1
    for j,val in ((0,"0"),(1,"4"),(3,"8"),(6,"4")):
        invalid=args[:];invalid[j]=val
        assert run("머리",*invalid)=='실패("E_WIRE_PROFILE")'
    return dict(fields=dict(Counter(["uint","op","bits"][x[0]]for x in cells)),profiles=heads,refused=len(bad)+4)

def faults(w):
    checker=(EXE.parent/"contracts.omni").read_text("utf8")
    bits=w/"전체비트.omni"
    bits.write_bytes(("1 함수 주함수\n1-1 출력 비트열<64>\n1-2 반환 0b"+"1"*64+"\n").encode())
    actual=w/"actual.obc";old=w/"old.obc"
    checked(BEFORE,"build",bits,old)
    assert compile_stats(EXE,bits,actual)["writerBits"]==1
    assert actual.read_bytes()==old.read_bytes()
    assert checked(EXE,"run",actual).stdout.strip()==b"0b"+b"1"*64
    src=ROOT/"src/tools/첫계산.omni"
    changes=[
        ("magic","[79,66,67,49","[78,66,67,49"),
        ("uint","901-4-2-1-3 바꾸기 대상:data 값:목록.추가(data,n)","901-4-2-1-3 바꾸기 대상:data 값:목록.추가(data,(n+1)%128)"),
        ("tag","대상:tag 값:tag+32","대상:tag 값:tag+16"),
        ("bits","목록.추가(data,n%256)","목록.추가(data,n%255)"),
        ("excess","901-5 반환 성공(data)","901-5 반환 성공(목록.추가(data,0))"),
        ("range","901-5 반환 성공(data)","901-5 반환 성공([256])"),
        ("refusal","901-5 반환 성공(data)",'901-5 반환 실패("bad")')]
    rejected={}
    for name,a,b in changes:
        assert checker.count(a)==1,a
        path=w/(name+".omni");image=w/(name+".obc")
        path.write_bytes(checker.replace(a,b).encode())
        checked(ROOT/"build/omnis.exe","build",path,image)
        target=w/"never.obc"
        checked(EXE,"build",bits if name=="bits" else src,target,"--checker",image,fail="E_WRITER")
        assert not target.exists() and not list(w.glob("*.omnis-*"))
        rejected[name]=digest(image)
    ordinary=w/"plain.obc";legacy=w/"prev.obc"
    compile_stats(EXE,src,ordinary)
    response=checked(EXE,"build",src,legacy,"--stats","--using",ROOT/"build/portable")
    assert json.loads(response.stdout)["writer"]=="legacy" and digest(legacy)==digest(ordinary)
    return dict(rejected=rejected,legacy=digest(legacy),bits=digest(actual))

def check(w):
    cases={}
    for i,(k,meta)in enumerate(base.get("corpus")["observations"]["byteIdentical"].items()):
        dest=w/f"program{i}.obc"
        cases[k]=compile_stats(EXE,ROOT/k,dest)
        assert meta["sha256"]==digest(dest)
    totals={k:sum(r[k] for r in cases.values()) for k in next(iter(cases.values())) if k!="writer"}
    return dict(binary=digest(EXE),direct=direct(),faults=faults(w),totals=totals,programs=cases)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:data=check(Path(d))
    save("wire",data)
    print("PASS",data["direct"],data["totals"])
