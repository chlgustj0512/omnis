"""Pagination contracts for the Omnis relation module, no database at runtime."""
import argparse
from collections import Counter
from contextlib import closing
from itertools import permutations, product
import json
from pathlib import Path
import random
import sqlite3
from tempfile import TemporaryDirectory

from check_relations import ROOT, LIB as BASE, LOCK as BASE_LOCK, APP as BASE_APP
from check_relations import EXPECTED as BASE_OUTPUT, digest, invoke, literal, structure

SRC = BASE.with_name("쪽조회.omni")
LIB = BASE.with_name("관계-쪽조회.ons")
APP = ROOT/"examples/data/주문쪽.omni"
LOCK = APP.with_suffix(".lock")
LINK = ("--lock", LOCK, "--library", LIB)
BASE_LINK = ("--lock", BASE_LOCK, "--library", BASE)
PREVIEW = "성공([[41, 31], [32, 33], [51, 11]])"
REFRESH = "성공(화면비교(첫쪽: [41, 31], 이어보기: [32, 33], 새로고침: [35, 11]))"
CHUNK = "쪽조회::한쪽"
ALL = "list<list<쪽조회::항목>>"


def items(rows):
    return "["+", ".join(f"쪽조회::항목(행키: {k}, 정렬값들: {list(values)})" for k,values in rows)+"]"


def cursor(rows, used, *, length=None, key=None):
    count = len(rows) if length is None else length
    last = rows[used-1][0] if key is None else key
    return f"쪽조회::책갈피(고정목록: {items(rows)}, 전체수: {count}, 읽은수: {used}, 마지막키: {last})"


def one_page(rows, start, size):
    end = min(len(rows),start+size)
    mark = "없음" if end==len(rows) else f"있음({cursor(rows,end)})"
    return f"성공(쪽조회::한쪽(행들: {items(rows[start:end])}, 다음: {mark}))"


def all_pages(rows, size):
    chunks = [items(rows[i:i+size]) for i in range(0,len(rows),size)]
    return "성공(["+", ".join(chunks)+"])"


def ordered(rows, desc):
    # Tuple order is independent of the module's stable, column-by-column passes.
    def key(row):
        return tuple(-v if d else v for v,d in zip(row[1],desc,strict=True))+(row[0],)
    return sorted(rows,key=key)


def sql_pages(db, rows, desc, size):
    # SQLite sees the real column directions and different physical row order.
    db.execute("DROP TABLE IF EXISTS t")
    cols = [f"c{i}" for i in range(len(desc))]
    schema = ["k INTEGER UNIQUE NOT NULL"]+[f"{c} INTEGER NOT NULL" for c in cols]
    db.execute("CREATE TABLE t("+",".join(schema)+")")
    insert = "INSERT INTO t VALUES ("+",".join("?" for _ in schema)+")"
    db.executemany(insert, [(k,*values) for k,values in reversed(rows)])
    order = [c+(" DESC" if d else " ASC") for c,d in zip(cols,desc,strict=True)]
    query = "SELECT * FROM t ORDER BY "+",".join(order+["k ASC"])+" LIMIT ? OFFSET ?"
    output = []
    for start in range(0,len(rows)+1,size):
        output.extend((r[0],tuple(r[1:])) for r in db.execute(query,(size,start)))
    return output


def vectors(full):
    yield [],[True],2
    yield [(0,())],[],1
    yield [(0,()),(-1,()),(3,())],[],2
    yield [(4,(1,2)),(5,(1,1)),(-1,(1,2)),(2,(2,1))],[False,True],2
    yield [(0,(-2**63,)),(-2**63,(2**63-1,)),(2**63-1,(-2**63,))],[True],1
    tied = [(9,(7,)),(-4,(7,)),(0,(7,)),(1,(7,))]
    for rows in (permutations(tied) if full else [tied]):
        for size in ([1,2,3,4,5] if full else [3]):
            yield list(rows),[True],size
    rng = random.Random(120115)
    for width in range(1,5):
        for desc in product((False,True),repeat=width):
            keys = rng.sample(range(-30,31),rng.randint(4,13))
            yield [(k,tuple(rng.randint(-2,2) for _ in desc)) for k in keys],list(desc),rng.randint(1,6)
            if not full: break


def batch(exe,image,full):
    fingerprint = digest(image)
    counts = Counter()
    queue = []
    def flush():
        if not queue: return
        args = []
        for entry,values,_,_ in queue:
            args.extend(["--case",entry])
            for arg in values: args.extend(["--arg",arg])
        result = json.loads(invoke(exe,"run-many",image,"--expect",fingerprint,*args))
        assert result["imageSha256"]==fingerprint
        for i,(actual,(name,args,expected,kind)) in enumerate(zip(result["results"],queue,strict=True)):
            assert (actual["entry"],actual["args"])==(name,args)
            assert actual["type"]==f"result<{kind},text>"
            assert actual["value"]==expected,(name,args,expected,actual["value"])
            if i%2: assert actual["state"]==result["results"][i-1]["state"]
            counts["calls"]+=1
        queue.clear()
    def send(names,kind,args,want):
        for name in names: queue.append(("쪽조회::"+name,args,want,kind))
        if len(queue)>=16 or sum(len(x[1][0]) for x in queue)>12500:
            flush()

    first = ("첫쪽","firstPage")
    after = ("다음쪽","nextPage")
    split = ("나누기","paginate")

    def trial(rows,desc,size):
        expected = ordered(rows,desc)
        args = [items(rows),literal(desc),str(size)]
        send(split,ALL,args,all_pages(expected,size))
        send(first,CHUNK,args,one_page(expected,0,size))
        # Each real continuation is exercised via split. Also feed independently
        # constructed cursors to both public entry points, changing page sizes.
        start = size
        while start<len(rows):
            width = 1+(start+size)%4
            send(after,CHUNK,[cursor(expected,start),str(width)],one_page(expected,start,width))
            counts["resumeSteps"]+=1
            start+=width
        counts["vectors"]+=1

    with closing(sqlite3.connect(":memory:")) as db:
        for rows,desc,size in vectors(full):
            observed = sql_pages(db,rows,desc,size)
            assert observed==ordered(rows,desc)
            assert len({k for k,_ in observed})==len(rows)
            counts["sqlTables"]+=1
            counts["sqlRows"]+=len(rows)
            trial(rows,desc,size)
    huge = 10**100
    for size in (1,huge):
        trial([(huge,(huge,-huge)),(-huge,(huge,-huge)),(0,(huge+1,-1))],[True,False],size)

    rows = [(1,(1,)),(3,(1,)),(5,(2,))]
    for data,desc,size,code in [
            (rows,[False],0,"E_PAGE_SIZE"),([],[],-1,"E_PAGE_SIZE"),
            ([(1,(1,)),(3,(1,)),(1,(2,))],[True],1,"E_KEY_DUPLICATE"),
            ([(1,()),(1,())],[],1,"E_KEY_DUPLICATE"),
            ([(1,(3,))],[],1,"E_PAGE_COLUMNS"),
            ([(1,(1,)),(2,())],[True],1,"E_PAGE_COLUMNS")]:
        for names,kind in [(split,ALL),(first,CHUNK)]:
            send(names,kind,[items(data),literal(desc),str(size)],f'실패("{code}")')
        counts["badInputs"]+=1
    for mark in [cursor(rows,1,key=3),cursor(rows,1,length=4),cursor(rows,0,key=1),
                 cursor(rows,-1,key=1),cursor(rows,3),cursor(rows,huge,key=1),cursor([],1,key=0)]:
        send(after,CHUNK,[mark,"1"],'실패("E_PAGE_CURSOR")')
        counts["badCursors"]+=1
    for size in ("0","-1"):
        send(after,CHUNK,[cursor(rows,1),size],'실패("E_PAGE_SIZE")')
    flush()
    return dict(counts)


def identity(exe,home,full):
    old,new = (json.loads(path.read_bytes()) for path in (BASE,LIB))
    assert old["packageId"]==new["packageId"] and old["revision"]!=new["revision"]
    assert set(old["roots"])<set(new["roots"])
    nodes = {x["id"]:x for x in new["nodes"]}
    assert all(nodes[x["id"]]==x for x in old["nodes"])
    assert json.loads(LOCK.read_bytes())==dict(formatVersion=1,imports=[
        dict(module="쪽조회",alias="쪽조회",packageId=new["packageId"],revision=new["revision"])])
    base = home/"기존.omni"
    fresh = home/"조립.ons"
    invoke(exe,"unpack",BASE,base,"--lang","ko","--compact")
    invoke(exe,"pack",fresh,base,SRC)
    assert structure(fresh)==structure(LIB)
    styles = list(product(("ko","en","both"),("compact","explicit"))) if full else [("both","compact")]
    for lang,style in styles:
        doc = home/f"{lang}-{style}.omni"
        back = doc.with_suffix(".ons")
        invoke(exe,"unpack",LIB,doc,"--lang",lang,"--"+style)
        invoke(exe,"pack",back,doc)
        assert back.read_bytes()==LIB.read_bytes()
    image = home/"주문쪽.obc"
    invoke(exe,"build",APP,image,*LINK)
    for args,want in [([],PREVIEW),(["도중변경"],REFRESH)]:
        assert invoke(exe,"run",APP,*args,*LINK)==invoke(exe,"run",image,*args)==want
    invoke(exe,"run",APP,"--lock",LOCK,"--library",BASE,error="E_REVISION")
    invoke(exe,"run",BASE_APP,"--lock",BASE_LOCK,"--library",LIB,error="E_REVISION")
    # The old contract can be deliberately upgraded without any source edit.
    upgraded = home/"교체.lock"
    invoke(exe,"lock",upgraded,LIB,"관계","관계")
    assert invoke(exe,"run",BASE_APP,"--lock",upgraded,"--library",LIB)==BASE_OUTPUT
    assert invoke(exe,"run",BASE_APP,*BASE_LINK)==BASE_OUTPUT
    return dict(stableNodes=len(old["nodes"]),addedNodes=len(new["nodes"])-len(old["nodes"]),
                projections=len(styles),staleLocks=2,priorAppChecks=2,exampleChecks=4)


def stress(exe,home):
    source = home/"묶음검사.omni"
    source.write_text("""1 함수 주함수
1-1 입력 개수 종류:정수
1-2 입력 한도 종류:정수
1-3 입력 동률 종류:판정
1-4 출력 결과<목록<목록<정수>>,글자>
1-5 변수 자료 종류:목록<쪽조회::항목> 값:[]
1-6 변수 차례 종류:정수 값:0
1-7 반복 방식:동안 조건값:차례<개수
1-7-1 변수 키 종류:정수 값:차례
1-7-2 변수 점수 종류:정수 값:0
1-7-3 조건 값:아님 동률
1-7-3-1 참일때
1-7-3-1-1 바꾸기 대상:키 값:개수-차례
1-7-3-1-2 바꾸기 대상:점수 값:키
1-7-3-2 거짓일때
1-7-4 바꾸기 대상:자료 값:목록.추가(자료,쪽조회::항목(행키:키,정렬값들:[점수]))
1-7-5 바꾸기 대상:차례 값:차례+1
1-8 상수 쪽들 값:전파(쪽조회::나누기(자료:자료,내림차순들:[참],크기:한도))
1-9 변수 답 종류:목록<목록<정수>> 값:[]
1-10 반복 방식:각각 모음:쪽들 이름:쪽
1-10-1 변수 번호들 종류:목록<정수> 값:[]
1-10-2 반복 방식:각각 모음:쪽 이름:행
1-10-2-1 바꾸기 대상:번호들 값:목록.추가(번호들,행.행키)
1-10-3 바꾸기 대상:답 값:목록.추가(답,번호들)
1-11 반환 성공(답)
""",encoding="utf8")
    image = home/"묶음검사.obc"
    invoke(exe,"build",source,image,*LINK)
    result = []
    for n,size,tied in [(2048,31,True),(512,1,False)]:
        order = list(range(n)) if tied else list(range(n,0,-1))
        expected = [order[i:i+size] for i in range(0,n,size)]
        observed = invoke(exe,"run",image,"주함수","--arg",n,"--arg",size,"--arg",literal(tied))
        assert observed==f"성공({expected})",(n,size,tied)
        result.append(dict(rows=n,pageSize=size,tied=tied,pages=len(expected)))
    return result


def check(exe,full=False):
    if not __debug__: raise ValueError("Assertions required")
    exe = Path(exe).resolve(strict=True)
    files = (SRC,LIB,BASE,BASE_APP,BASE_LOCK,LOCK,APP)
    hashes = {p.name:digest(p) for p in files}
    with TemporaryDirectory(prefix="쪽 조회 검사 ") as tmp:
        home = Path(tmp)
        links = identity(exe,home,full)
        src_image = home/"원문.obc"
        pkg_image = home/"패키지.obc"
        invoke(exe,"build",SRC,src_image,*BASE_LINK)
        invoke(exe,"build",LIB,pkg_image)
        rows = [(2,(1,2)),(-1,(4,0)),(4,(1,2)),(3,(1,0))]
        args = ["--arg",items(rows),"--arg","[참,거짓]","--arg","3"]
        for file,link in [(SRC,BASE_LINK),(LIB,()),(src_image,()),(pkg_image,())]:
            assert invoke(exe,"run",file,"쪽조회::나누기",*args,*link)==all_pages(ordered(rows,[True,False]),3)
        for data,directions,code in [
                (items(rows),"[논리.모름,참]","E_TYPE"),
                ("[쪽조회::항목(정렬값들:[2])]","[참]","E_ARGUMENT"),
                ("[쪽조회::항목(행키:5,정렬값들:[3/2])]","[참]","E_TYPE")]:
            invoke(exe,"run",pkg_image,"쪽조회::첫쪽","--arg",data,"--arg",directions,"--arg",1,error=code)
        invoke(exe,"run",pkg_image,"쪽조회::다음쪽","--arg","없음","--arg",1,error="E_TYPE")
        counts = batch(exe,src_image,full)
        if full: assert batch(exe,pkg_image,True)==counts
        info = dict(compiler=digest(exe),sources=hashes,links=links,
                    directChecks=4,argumentErrors=4,batch=counts,
                    batchBuilds=2 if full else 1,sqlite=sqlite3.sqlite_version)
        if full: info["stress"]=stress(exe,home)
        assert hashes=={p.name:digest(p) for p in files}
        return info


if __name__=="__main__":
    parser = argparse.ArgumentParser(description="정렬 동률, 여러 열의 순서와 쪽 경계를 대조합니다.")
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/first/omnis.exe")
    parser.add_argument("--full",action="store_true")
    parser.add_argument("--record",type=Path)
    args = parser.parse_args()
    if args.record and not args.full: parser.error("--record requires --full")
    data = check(args.exe,args.full)
    data["testSource"] = digest(Path(__file__))
    data["testHelper"] = digest(ROOT/"tests/check_relations.py")
    message = json.dumps(data,ensure_ascii=False,indent=2)
    if args.record:
        with args.record.open("x",encoding="utf8",newline="\n") as report:
            print(message,file=report)
    print(message)
