"""Check native Omnis joins against independent row enumeration and SQLite.

SQLite is used only in this test. It never builds a program or executes a query
on behalf of Omnis. All input/output comparisons include duplicates and order.
"""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import random
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT/"src/stdlib/relations/관계.omni"
LIB = SRC.with_suffix(".ons")
APP = ROOT/"examples/data/주문명단.omni"
LOCK = APP.with_name("관계.lock")
LINK = ("--lock", LOCK, "--library", LIB)
EXPECTED = "성공([있음(0), 없음, 있음(3500), 있음(1200)])"
DETAIL = ('성공([주문내역(성명: "가람", 내역: 있음(주문(번호: 주문번호(숫자: 11), 구매자: 고객번호(숫자: 10), 금액: 0))), '
          '주문내역(성명: "나래", 내역: 없음), '
          '주문내역(성명: "다온", 내역: 있음(주문(번호: 주문번호(숫자: 31), 구매자: 고객번호(숫자: 30), 금액: 3500))), '
          '주문내역(성명: "다온", 내역: 있음(주문(번호: 주문번호(숫자: 32), 구매자: 고객번호(숫자: 30), 금액: 1200)))])')


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def literal(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"))


def invoke(exe,*args,error=None):
    p = subprocess.run([exe,*map(str,args)],capture_output=True,timeout=60)
    if error:
        assert p.returncode!=0 and error+":" in p.stderr.decode(),(args,p.returncode,p.stderr)
        return
    if p.returncode or p.stderr:
        raise RuntimeError((args[0],p.returncode,p.stderr.decode()))
    return p.stdout.decode().strip()


def structure(file):
    # Fresh packs receive fresh IDs. Assign the same symbolic path to each
    # declaration and position, then compare all edges, types and expressions.
    doc = json.loads(file.read_bytes())
    nodes = {n["id"]:n for n in doc["nodes"]}
    paths = {}
    def visit(node,path):
        assert node["id"] not in paths
        paths[node["id"]] = path
        for child in node["children"]:
            visit(nodes[child["id"]],path+"/"+child["positionKey"])
    for uid in doc["roots"]:
        r = nodes[uid]
        visit(r,r["kind"]+"/"+r["attributes"]["module"]+"/"+r["attributes"]["name"])
    assert len(set(paths.values()))==len(paths)==len(nodes)==len(doc["nodes"])
    def normalize(x):
        if isinstance(x,str): return paths.get(x,x)
        if isinstance(x,list): return [normalize(v) for v in x]
        if isinstance(x,dict): return {k:normalize(v) for k,v in x.items()}
        return x
    return {paths[k]:normalize(v) for k,v in nodes.items()}


def check_link(exe,home,full):
    def run(*args,**opts): return invoke(exe,*args,**opts)
    packed = home/"새묶음.ons"
    run("pack",packed,SRC)
    assert structure(packed)==structure(LIB)
    lib = json.loads(LIB.read_bytes())
    pin = json.loads(LOCK.read_bytes())
    assert pin["imports"]==[dict(alias="관계",module="관계",packageId=lib["packageId"],revision=lib["revision"])]
    styles = list(product(("ko","en","both"),("compact","explicit"))) if full else [("both","compact")]
    for lang,style in styles:
        src = home/f"{lang}-{style}.omni"
        back = src.with_suffix(".ons")
        run("unpack",LIB,src,"--lang",lang,"--"+style)
        run("pack",back,src)
        assert back.read_bytes()==LIB.read_bytes()
    app_image = home/"주문.obc"
    run("build",APP,app_image,*LINK)
    for entry,expected in (([],EXPECTED),(["오늘"],DETAIL)):
        assert run("run",APP,*entry,*LINK)==run("run",app_image,*entry)==expected
    # Correct identity, deliberately stale revision.
    stale = home/"예전.lock"
    pin["imports"][0]["revision"]="0"*64
    stale.write_text(literal(pin),encoding="utf8")
    run("run",APP,"--lock",stale,"--library",LIB,error="E_REVISION")
    run("run",APP,"--lock",LOCK,"--library",packed,error="E_IMPORT")
    cases = [("구매자:가","구매자:주문번호(숫자:10)","E_TYPE"),
             ("관계::참조결합","관계::정렬하기","E_VISIBILITY")]
    for i,(before,after,code) in enumerate(cases):
        bad = home/f"bad{i}.omni"
        image = bad.with_suffix(".obc")
        source = APP.read_text("utf8")
        assert source.count(before)==1
        bad.write_text(source.replace(before,after),encoding="utf8")
        run("build",bad,image,*LINK,error=code)
        assert not image.exists()
    return len(styles)


def pairs(left,right,keep_left,keep_right):
    # Plain nested comparisons, independent of the native merge implementation.
    out = []
    for i,key in enumerate(left,1):
        matches = [(key,i,j) for j,v in enumerate(right,1) if key==v]
        out.extend(matches or ([(key,i,None)] if keep_left else []))
    if keep_right:
        out.extend((k,None,j) for j,k in enumerate(right,1) if k not in left)
    return [(i,j) for k,i,j in sorted(out,key=lambda x:x[0])]


def sql_cases(db,left,right):
    for name,items in (("a",left),("b",right)):
        db.execute(f"DELETE FROM {name}")
        db.executemany(f"INSERT INTO {name} VALUES (?,?)",enumerate(items,1))
    for x,y,op in ((False,False,"JOIN"),(True,False,"LEFT JOIN"),
                   (False,True,"RIGHT JOIN"),(True,True,"FULL JOIN")):
        query = f"SELECT a.p,b.p FROM a {op} b ON a.k=b.k ORDER BY COALESCE(a.k,b.k), a.p, b.p"
        yield x,y,db.execute(query).fetchall()


def show(rows,reference=False):
    def opt(v): return "없음" if v is None else f"있음({v})"
    if reference:
        items = [f"관계::연결행(기준행: {a}, 관련행: {opt(b)})" for a,b in rows]
    else:
        items = [f"관계::행쌍(왼행: {opt(a)}, 오른행: {opt(b)})" for a,b in rows]
    return "성공(["+", ".join(items)+"])"


def vectors(full):
    yield [],[]
    yield [2,1,2,4],[2,2,3]
    yield [1,3,6],[1,1,6]
    yield [0],[-1]
    yield [1],list(range(-3,5))
    yield [2,2],[1]
    if not full: return
    small = [list(seq) for n in range(3) for seq in product((-1,1),repeat=n)]
    yield from product(small,repeat=2)
    rng = random.Random(12011)
    for _ in range(40):
        yield [rng.randrange(-6,7) for _ in range(rng.randrange(15))],[
            rng.randrange(-6,7) for _ in range(rng.randrange(15))]
    yield [-(2**63),0,2**63-1],[2**63-1,-(2**63)]
    huge = 10**100
    yield [huge+1,huge,-huge,0],[-huge,huge+1,huge+1,huge]
    yield [0,-huge,0],[-huge,-huge+1]


def batch(exe,image,full):
    counts = Counter()
    queued = []
    fingerprint = digest(image)
    def flush():
        if not queued: return
        args = []
        for name,values,expected,kind in queued:
            args.extend(["--case",name])
            for v in values: args.extend(["--arg",v])
        result = json.loads(invoke(exe,"run-many",image,"--expect",fingerprint,*args))
        assert result["imageSha256"]==fingerprint
        for idx,(row,(name,values,expected,kind)) in enumerate(zip(result["results"],queued,strict=True)):
            assert (row["entry"],row["args"])==(name,values)
            assert row["type"]==f"result<list<{kind}>,text>"
            assert row["value"]==expected,(name,values,expected,row["value"])
            if idx%2: assert row["state"]==result["results"][idx-1]["state"]
            counts["nativeCalls"]+=1
        queued.clear()
    def send(names,items,expected,kind):
        for name in names:
            queued.append(("관계::"+name,list(map(literal,items)),expected,kind))
        if len(queued)>=16: flush()
    join = ("결합","joinRows")
    check = ("참조결합","joinReferences")
    pair_type,ref_type = "관계::행쌍","관계::연결행"
    with closing(sqlite3.connect(":memory:")) as db:
        for table in ("a","b"):
            db.execute(f"CREATE TABLE {table}(p INTEGER PRIMARY KEY,k INTEGER NOT NULL)")
        for left,right in vectors(full):
            counts["vectors"]+=1
            order = sorted(range(1,len(left)+1),key=lambda i:left[i-1])
            send(("정렬위치","orderByKey"),[left],f"성공({order})","integer")
            sql = all(-(2**63)<=k<2**63 for k in left+right)
            if sql:
                results = sql_cases(db,left,right)
            else:
                results = ((x,y,None) for x,y in product((False,True),repeat=2))
            for x,y,observed in results:
                rows = pairs(left,right,x,y)
                if sql:
                    assert observed==rows
                    counts["sqlComparisons"]+=1
                else:
                    counts["bigintJoins"]+=1
                send(join,[left,right,x,y,len(rows)],show(rows),pair_type)
                if rows and not x and not y:
                    send(join,[left,right,x,y,len(rows)-1],'실패("E_JOIN_ROWS")',pair_type)
            if len(set(left))!=len(left): want = '실패("E_KEY_DUPLICATE")'
            elif set(right)-set(left): want = '실패("E_KEY_MISSING")'
            else: want = show(pairs(left,right,True,False),True)
            send(check,[left,right,len(left)+len(right)],want,ref_type)
    for limit,err in ((-1,"E_JOIN_LIMIT"),(1,"E_JOIN_ROWS")):
        send(join,[[4,5],[],True,False,limit],f'실패("{err}")',pair_type)
        send(check,[[4,5],[],limit],f'실패("{err}")',ref_type)
    flush()
    return dict(counts)


def stress(exe,image):
    def run(name,*args):
        return invoke(exe,"run",image,"관계::"+name,
                      *(arg for value in args for arg in ("--arg",literal(value))))
    hashes = {}
    for name,n in (("ascending",3072),("descending",1024),("shuffled",1024)):
        left = list(range(n))
        right = left.copy()
        if name=="descending":
            left.reverse()
            right.reverse()
        if name=="shuffled":
            rng = random.Random(14)
            rng.shuffle(left)
            rng.shuffle(right)
        a = {v:i for i,v in enumerate(left,1)}
        b = {v:i for i,v in enumerate(right,1)}
        expected = show([(a[k],b[k]) for k in range(n)],True)
        for entry in ("참조결합","joinReferences"):
            actual = run(entry,left,right,n)
            assert actual==expected,(name,entry)
        hashes[name+str(n)] = sha256(expected.encode()).hexdigest()
    repeat = [1]*3000
    assert run("결합",repeat,repeat,True,True,8999999)=='실패("E_JOIN_ROWS")'
    assert run("joinRows",repeat,repeat,False,False,0)=='실패("E_JOIN_ROWS")'
    return hashes


def check(exe,full=False):
    if not __debug__: raise ValueError("Assertions required")
    exe = Path(exe).resolve(strict=True)
    before = [digest(p) for p in (SRC,LIB,LOCK,APP)]
    with TemporaryDirectory(prefix="결합 검사 ") as tmp:
        home = Path(tmp)
        projections = check_link(exe,home,full)
        images = []
        for src in (SRC,LIB):
            image = home/(src.suffix[1:]+".obc")
            invoke(exe,"build",src,image)
            images.append(image)
        for name in ("결합","joinRows"):
            for file in (SRC,LIB,*images):
                out = invoke(exe,"run",file,"관계::"+name,
                             "--arg","[2,1,2,4]","--arg","[2,2,3]","--arg","true","--arg","true","--arg","7")
                assert out==show([(2,None),(1,1),(1,2),(3,1),(3,2),(None,3),(4,None)])
        for key,flag in [('["5"]',"true"),("[1]","모름"),("[없음]","false")]:
            invoke(exe,"run",SRC,"관계::결합","--arg",key,"--arg","[1]",
                   "--arg",flag,"--arg","true","--arg",2,error="E_TYPE")
        counters = batch(exe,images[0],full)
        if full: assert batch(exe,images[1],True)==counters
        info = dict(compiler=digest(exe),sources=dict(zip([p.name for p in (SRC,LIB,LOCK,APP)],before)),
                    projections=projections,linkedOutputs=4,negativeChecks=7,
                    directChecks=8,batch=counters,batchBuilds=2 if full else 1,
                    sqlite=sqlite3.sqlite_version)
        if full: info["stress"]=stress(exe,images[0])
        assert before==[digest(p) for p in (SRC,LIB,LOCK,APP)]
        return info


if __name__=="__main__":
    parser = argparse.ArgumentParser(description="정렬, 표 결합, 참조 검사와 주문 예제를 실행합니다.")
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/first/omnis.exe")
    parser.add_argument("--full",action="store_true",help="한영 표기 왕복과 대규모 입력을 함께 검사합니다.")
    parser.add_argument("--record",type=Path,help="전체 검증 결과를 새 JSON 파일에 기록합니다.")
    args = parser.parse_args()
    if args.record and not args.full: parser.error("--record requires --full")
    data = check(args.exe,args.full)
    data["testSource"] = digest(Path(__file__))
    message = json.dumps(data,ensure_ascii=False,indent=2)
    if args.record:
        with args.record.open("x",encoding="utf8",newline="\n") as report:
            print(message,file=report)
    print(message)
