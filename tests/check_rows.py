"""Exercise native Omnis row operations. SQLite and Python are test oracles only."""
import argparse
from collections import Counter
from contextlib import closing
from itertools import product
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from check_relations import ROOT, digest, invoke, literal, structure

SRC = ROOT/"src/stdlib/rows/행관리.omni"
LIB = SRC.with_suffix(".ons")
APP = ROOT/"examples/data/주문장부.omni"
LOCK = APP.with_name("장부.lock")
LINK = ("--lock", LOCK, "--library", LIB)
NAMES = {"열기":"openLedger", "검사":"checkLedger", "쓰기":"writeRows",
         "지우기":"deleteRows", "조회":"readRow"}


def seq(items):
    return "[" + ", ".join(items) + "]"


def rec(kind, **fields):
    return "행관리::" + kind + "(" + ", ".join(f"{k}: {v}" for k,v in fields.items()) + ")"


def opt(v):
    return "없음" if v is None else f"있음({v})"


def ok(v):
    return f"성공({v})"


def err(code, t=None, k=None, c=None):
    p = rec("문제", 코드=literal("E_"+code), 표번호=opt(t), 행번호=opt(k), 칸번호=opt(c))
    return f"실패({p})"


def ver(rev=0, schema=1, name="가게"):
    return rec("판본", 장부명=literal(name), 구조판=schema, 자료판=rev)


def key(t,k):
    return rec("행키", 표번호=t, 행번호=k)


def col(c, required=False, unique=False, lo=None, hi=None, ref=None):
    link = None if ref is None else rec("연결", 대상표=ref[0], 삭제방식=literal(ref[1]))
    return rec("열", 칸번호=c, 필수="참" if required else "거짓", 유일="참" if unique else "거짓",
               하한=opt(lo), 상한=opt(hi), 참조=opt(link))


def table(t,*cols):
    return rec("표", 표번호=t, 칸들=seq(cols))


def cell(c,n=None,target=None):
    return rec("칸값", 칸번호=c, 수치=opt(n), 참조키=opt(target))


def row(t,k,*values):
    return rec("행", 키=key(t,k), 값들=seq(values))


def book(tables, rows=(), revision=0, retired=()):
    return rec("장부", 기준=ver(revision), 표들=seq(tables), 행들=seq(rows), 폐기=seq(retired))


def contracts(send):
    # Test empty tables too, before any input can exercise their rules.
    for tables,problem in [
        ([table(0),table(0)],err("TABLE_DUPLICATE",0)),
        ([table(2,col(5),col(5))],err("COLUMN_DUPLICATE",2,c=5)),
        ([table(2,col(5,lo=1,hi=0))],err("RANGE_SCHEMA",2,c=5)),
        ([table(2,col(5,ref=(1,"거부")))],err("REF_SCHEMA",2,c=5)),
        ([table(2,col(5,ref=(2,"거부함")))],err("DELETE_POLICY",2,c=5)),
        ([table(2,col(5,True,ref=(2,"비우기")))],err("CLEAR_REQUIRED",2,c=5)),
        ([table(2,col(5,lo=0,ref=(2,"거부")))],err("REF_BOUND",2,c=5)),
        ([table(2,col(5,hi=10,ref=(2,"거부")))],err("REF_BOUND",2,c=5)),
    ]:
        send("열기", [literal("가게"),"1",seq(tables)],problem)
    for name,v in [("",1),("가게",-1)]:
        send("열기",[literal(name),str(v),"[]"],err("ROW_VERSION"))

    huge = 10**52+7
    # All multiples of 1397 collided in the first partitioning scheme.
    prefix = [table(-1397*i) for i in range(260)] + [table(-huge),table(huge)]
    bad = table(7,col(1,lo=2,hi=1))
    send("검사",[book(prefix+[bad,table(huge)])],err("RANGE_SCHEMA",7,c=1))
    send("검사",[book(prefix+[table(huge),bad])],err("TABLE_DUPLICATE",huge))

    # Check the first failing item, even when later numbers repeat.
    wide = [table(-huge,col(0),col(-huge,True),col(huge)),
            table(0,col(-huge)),table(huge)]
    send("열기",[literal("가게"),"1",seq(wide+[table(-huge)])],err("TABLE_DUPLICATE",-huge))
    send("열기",[literal("가게"),"1",seq([table(1,col(3,lo=2,hi=1)),table(1)])],
         err("RANGE_SCHEMA",1,c=3))
    send("열기",[literal("가게"),"1",seq([table(0,col(huge),col(-huge),col(huge,lo=2,hi=1))])],
         err("COLUMN_DUPLICATE",0,c=huge))
    filled = row(-huge,1,cell(huge,5),cell(-huge,3))
    for values,want in [
        ((cell(-huge,0),),ok("참")),
        ((cell(huge,1),),err("CELL_REQUIRED",-huge,2,-huge)),
        ((cell(-huge,1),cell(0,2),cell(-huge)),err("CELL_DUPLICATE",-huge,2,-huge)),
        ((cell(0),cell(0,2)),err("CELL_TYPE",-huge,2,0)),
    ]:
        send("검사",[book(wide,[filled,row(-huge,2,*values)])],want)

    tables = [table(1,col(7,True,True,-5,huge),col(9,unique=True)),
              table(2,col(7,True,True,ref=(1,"거부"))),table(3)]
    a = row(1,10,cell(7,0))
    b = row(1,20,cell(7,huge))
    c = row(3,10)
    d = row(2,10,cell(7,target=key(1,10)))
    initial = [d,a,c,b]  # Forward reference and three equal row numbers.
    empty = book(tables)
    current = book(tables,initial,1)
    send("열기",[literal("가게"),"1",seq(tables)],ok(empty))
    send("쓰기",[empty,ver(),seq(initial),"[]"],ok(current))
    send("검사",[current],ok("참"))
    for r,t in [(a,1),(c,3),(d,2),(None,1)]:
        send("조회",[current,ver(1),key(t,10 if r else 999)],ok(opt(r)))
    send("조회",[current,ver(1),key(9,10)],err("TABLE_UNKNOWN",9,10))
    send("쓰기",[current,ver(1),"[]","[]"],err("ROW_EMPTY"))
    swap = [row(1,20,cell(7,0)),row(1,10,cell(7,huge))]
    send("쓰기",[current,ver(1),"[]",seq(swap)],ok(book(tables,[d,swap[1],c,swap[0]],2)))
    for addition,problem in [
        (a,err("ROW_DUPLICATE",1,10)),
        (row(7,0),err("TABLE_UNKNOWN",7,0)),
        (row(1,4),err("CELL_REQUIRED",1,4,7)),
        (row(1,4,cell(42,2)),err("COLUMN_UNKNOWN",1,4,42)),
        (row(1,4,cell(7,1),cell(7,2)),err("CELL_DUPLICATE",1,4,7)),
        (row(1,4,cell(7)),err("CELL_TYPE",1,4,7)),
        (row(1,4,cell(7,target=key(1,10))),err("CELL_TYPE",1,4,7)),
        (row(1,4,cell(7,huge+1)),err("CELL_RANGE",1,4,7)),
        (row(1,4,cell(7,-6)),err("CELL_RANGE",1,4,7)),
        (row(1,4,cell(7,0)),err("CELL_UNIQUE",1,4,7)),
        (row(2,4,cell(7,10)),err("CELL_TYPE",2,4,7)),
        (row(2,4,cell(7,10,key(1,10))),err("CELL_TYPE",2,4,7)),
        (row(2,4,cell(7,target=key(3,10))),err("REF_TABLE",2,4,7)),
        (row(2,4,cell(7,target=key(1,40))),err("REF_MISSING",2,4,7)),
        (row(2,4,cell(7,target=key(1,10))),err("CELL_UNIQUE",2,4,7)),
    ]:
        send("쓰기",[current,ver(1),seq([row(3,11),addition]),"[]"],problem)
    for edits,problem in [([c,c],err("ROW_DUPLICATE",3,10)),([row(3,22)],err("ROW_MISSING",3,22)),
                          ([swap[0]],err("CELL_UNIQUE",1,20,7))]:
        send("쓰기",[current,ver(1),"[]",seq(edits)],problem)

    # A second writer on the latest state must refresh, then still satisfy uniqueness.
    for version,problem in [(ver(),err("DATA_STALE")),(ver(1,2),err("SCHEMA_MISMATCH")),
                            (ver(1,1,"창고"),err("LEDGER_MISMATCH"))]:
        send("쓰기",[current,version,seq([a]),"[]"],problem)
        send("지우기",[current,version,seq([key(3,10)])],problem)
        send("조회",[current,version,key(1,10)],problem)
    for targets,problem in [([],err("ROW_EMPTY")),([key(3,10)]*2,err("ROW_DUPLICATE",3,10)),
                            ([key(3,10),key(3,11)],err("ROW_MISSING",3,11)),
                            ([key(3,10),key(1,10)],err("DELETE_RESTRICT",2,10,7))]:
        send("지우기",[current,ver(1),seq(targets)],problem)
    retired = [key(2,10),key(1,10)]
    after = book(tables,[c,b],2,retired)
    send("지우기",[current,ver(1),seq(reversed(retired))],ok(after))
    send("쓰기",[after,ver(2),seq([a]),"[]"],err("ROW_RETIRED",1,10))
    send("조회",[after,ver(2),key(1,10)],ok("없음"))
    send("조회",[after,ver(2),key(3,10)],ok(opt(c)))
    send("조회",[current,ver(1),key(1,10)],ok(opt(a)))
    send("검사",[book(tables,[],0,[key(7,10)])],err("TABLE_UNKNOWN",7,10))
    send("검사",[book(tables,[],0,[key(1,10)]*2)],err("RETIRED_DUPLICATE",1,10))
    send("검사",[book(tables,[], -1)],err("ROW_VERSION"))
    broken = book(tables,[a,a],1)
    send("지우기",[broken,ver(1),seq([key(1,10)])],err("ROW_DUPLICATE",1,10))
    low = row(1,-1,cell(7,-5))
    send("쓰기",[after,ver(2),seq([low]),"[]"],ok(book(tables,[c,b,low],3,retired)))


def graphs(send, full):
    """Compare one-parent deletion with SQLite, then mixed rules with a set oracle."""
    counts = Counter()
    policies = {"함께삭제":"CASCADE", "비우기":"SET NULL", "거부":"RESTRICT"}
    for policy,sql in policies.items():
        tables = [table(7,col(3,ref=(7,policy)))]
        def as_row(k,parent):
            return row(7,k) if parent is None else row(7,k,cell(3,target=key(7,parent)))
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("PRAGMA foreign_keys=ON")
            assert db.execute("PRAGMA foreign_keys").fetchone()==(1,)
            db.execute(f"CREATE TABLE r(k INTEGER PRIMARY KEY, parent INTEGER REFERENCES r(k) "
                       f"ON DELETE {sql} DEFERRABLE INITIALLY DEFERRED)")
            samples = product((None,1,2,3),repeat=3) if full else [
                (2,1,2),(1,None,1),(None,1,2),(None,None,None)]
            for links in samples:
                # Roll back the entire fixture. A cleanup DELETE could itself hit RESTRICT.
                db.executemany("INSERT INTO r VALUES(?,?)",enumerate(links,1))
                assert not db.execute("PRAGMA foreign_key_check").fetchall()
                before = book(tables,[as_row(k,p) for k,p in enumerate(links,1)])
                try:
                    db.execute("DELETE FROM r WHERE k=1")
                except sqlite3.IntegrityError as exc:
                    assert policy=="거부" and "FOREIGN KEY" in str(exc)
                    culprit = next(k for k,p in enumerate(links,1) if k!=1 and p==1)
                    expected = err("DELETE_RESTRICT",7,culprit,3)
                    counts["sqlBlocked"]+=1
                else:
                    assert not db.execute("PRAGMA foreign_key_check").fetchall()
                    saved = list(db.execute("SELECT k,parent FROM r ORDER BY k"))
                    gone = sorted({1,2,3}-{k for k,_ in saved})
                    expected = ok(book(tables,[as_row(k,p) for k,p in saved],1,[key(7,k) for k in gone]))
                    counts["sqlAllowed"]+=1
                db.rollback()
                send("지우기",[before,ver(),seq([key(7,1)])],expected)
    for order in [(1,2,3,4),(4,3,2,1)]:
        for links in [(2,1,2,3),(None,1,2,None),(None,None,1,3),(None,1,None,3)]:
            for hard in ([None,1,2,3,4] if full else [1,2]):
                # Restrict is deliberately traversed before cascade. Row 3 may itself go.
                tables = [table(5,col(1,ref=(5,"거부")),col(2,ref=(5,"함께삭제")),col(3,ref=(5,"비우기")))]
                gone = {1}
                while True:
                    more = {i for i,p in enumerate(links,1) if p in gone} - gone
                    if not more: break
                    gone |= more

                def record(i,removed):
                    refs = [(1,hard if i==3 else None),(2,links[i-1]),(3,2)]
                    return row(5,i,*(cell(c,target=key(5,p)) for c,p in refs if p and p not in removed))
                before = book(tables,[record(i,set()) for i in order])
                if hard in gone and 3 not in gone:
                    expected = err("DELETE_RESTRICT",5,3,1)
                    counts["mixedBlocked"]+=1
                else:
                    expected = ok(book(tables,[record(i,gone) for i in order if i not in gone],1,
                                       [key(5,i) for i in order if i in gone]))
                    counts["mixedAllowed"]+=1
                send("지우기",[before,ver(),seq([key(5,1)])],expected)
    return dict(counts)


def number_cases(exe,home,transactions=None):
    # Generate the records inside Omnis. Passing 1,024 records in a literal
    # would test input token limits before reaching duplicate detection.
    src,image = home/"번호.omni",home/"번호.obc"
    if transactions:
        kind,item = "거래::계획","거래번호:번호,읽기전용:참,단계들:[]"
        operation = f"거래::제어(원본:{book([])},계획들:항목들,신호들:[])"
        size,duplicate = "목록.길이(항목들)+목록.길이(출력값.기록들)","E_TX_ID_DUPLICATE"
    else:
        kind,item = "행관리::표","표번호:번호,칸들:[]"
        operation = '행관리::열기(장부명:"예약",구조판:1,표들:항목들)'
        size,duplicate = "목록.길이(출력값.표들)","E_TABLE_DUPLICATE"
    src.write_bytes(f"""1 함수 확인
1-1 입력 개수 종류:정수
1-2 입력 간격 종류:정수
1-3 출력 결과<정수,글자>
1-4 변수 항목들 종류:목록<{kind}> 값:[]
1-5 변수 번호 종류:정수 값:1
1-6 반복 방식:정해진횟수 횟수:개수
1-6-1 바꾸기 대상:항목들 값:목록.추가(항목들,{kind}({item}))
1-6-2 조건 값:간격<1024
1-6-2-1 참일때
1-6-2-1-1 바꾸기 대상:번호 값:1+(번호-1+간격)%1024
1-6-2-2 거짓일때
1-6-2-2-1 바꾸기 대상:번호 값:번호+간격
1-7 대조 값:{operation}
1-7-1 경우 패턴:실패(오류)
1-7-1-1 반환 실패(오류.코드)
1-7-2 경우 패턴:성공(출력값)
1-7-2-1 반환 성공({size})
""".encode())
    extra = ("--source",transactions) if transactions else ()
    invoke(exe,"build",src,image,"--source",SRC,*extra)
    for n,stride,limit in [(1,367,8736 if transactions else "5KiB"),
                           (622,1397,"1MiB"), (768,367,"512KiB" if transactions else "256KiB"),
                           (1024,1,"1MiB"),(1024,1023,"1MiB"),(1025,367,"1MiB")]:
        distinct = len({i*stride % 1024 for i in range(n)}) if stride < 1024 else n
        want = ok(n) if distinct==n else f'실패("{duplicate}")'
        got = invoke(exe,"--run-memory",limit,"run",image,"확인","--arg",n,"--arg",stride)
        assert got==want,(n,stride,limit,got,want)


def batch(exe,image,full):
    fingerprint = digest(image)
    queue = []
    counts = Counter()
    def flush():
        if not queue: return
        args = []
        for entry,values,_ in queue:
            args.extend(["--case",entry])
            for arg in values: args.extend(["--arg",arg])
        result = json.loads(invoke(exe,"run-many",image,"--expect",fingerprint,*args))
        assert result["imageSha256"]==fingerprint
        for i,(actual,(name,args,expected)) in enumerate(zip(result["results"],queue,strict=True)):
            assert (actual["entry"],actual["args"])==(name,args)
            assert actual["value"]==expected,(name,args,expected,actual["value"])
            if i%2:
                prev = result["results"][i-1]
                assert (prev["type"],prev["state"])==(actual["type"],actual["state"])
        queue.clear()

    def send(name,args,expected):
        for alias in [name,NAMES[name]]:
            queue.append(("행관리::"+alias,args,expected))
        counts["scenarios"]+=1
        counts["calls"]+=2
        if expected.startswith("실패("): counts["refused"]+=1
        if len(queue)>=16 or sum(sum(map(len,v)) for _,v,_ in queue)>13000: flush()

    contracts(send)
    counts["contracts"] = counts["scenarios"]
    counts.update(graphs(send,full))
    flush()
    # An odd stride visits distinct residues modulo 1024 before wrapping.
    wide = book([table(1 + i*367 % 1024) for i in range(512)])
    assert invoke(exe,"--run-memory","192KiB","run",image,"행관리::검사","--arg",wide)==ok("참")
    for number in (0,-4,42):
        found = invoke(exe,"run",image,"행관리::번호찾기","--arg","[7,0,-4]","--arg",number)
        assert found==opt(number if number in (7,0,-4) else None)
    return dict(counts)

def identity(exe,home,full):
    package = json.loads(LIB.read_bytes())
    assert json.loads(LOCK.read_bytes())==dict(formatVersion=1,imports=[
        dict(module="행관리",alias="행관리",packageId=package["packageId"],revision=package["revision"])])
    fresh = home/"원문.ons"
    invoke(exe,"pack",fresh,SRC)
    assert structure(fresh)==structure(LIB)
    styles = list(product(("ko","en","both"),("compact","explicit"))) if full else [("both","compact")]
    for lang,style in styles:
        doc = home/f"{lang}-{style}.omni"
        back = doc.with_suffix(".ons")
        invoke(exe,"unpack",LIB,doc,"--lang",lang,"--"+style)
        invoke(exe,"pack",back,doc)
        assert back.read_bytes()==LIB.read_bytes()

    # Change one display name. Every other node, including all references, must match.
    nodes = {n["id"]:n for n in package["nodes"]}
    root, = [nodes[uid] for uid in package["roots"] if nodes[uid]["attributes"]["name"]=="행키"]
    uid, = [c["id"] for c in root["children"] if nodes[c["id"]]["attributes"]["name"]=="행번호"]
    changed = home/"새표시.ons"
    invoke(exe,"patch",LIB,package["revision"],changed,uid,"name","고유번호")
    new = json.loads(changed.read_bytes())
    assert new["packageId"]==package["packageId"] and new["revision"]!=package["revision"]
    nodes[uid]["attributes"]["name"]="고유번호"
    package["revision"]=new["revision"]
    assert package==new
    before = book([table(1)],[row(1,10)])
    def lookup(file,label):
        return invoke(exe,"run",file,"행관리::조회","--arg",before.replace("행번호",label),
                      "--arg",ver(),"--arg",key(1,10).replace("행번호",label))
    expected = ok(opt(row(1,10)))
    assert lookup(LIB,"행번호")==expected
    assert lookup(changed,"고유번호")==expected.replace("행번호","고유번호")
    invoke(exe,"run",APP,"--lock",LOCK,"--library",changed,error="E_REVISION")
    return dict(roundTrips=len(styles),stableNodes=len(nodes),renamedField=uid,oldLockRefused=True)


def example(exe,home,full):
    bad = home/"바꿔치기.omni"
    source = APP.read_text("utf8")
    assert source.count("한건(고객:고객번호")==1
    bad.write_bytes(source.replace("한건(고객:고객번호","한건(고객:상품번호").encode())
    invoke(exe,"build",bad,bad.with_suffix(".obc"),*LINK,error="E_TYPE")
    assert not bad.with_suffix(".obc").exists()
    image = home/"주문장부.obc"
    invoke(exe,"build",APP,image,*LINK)
    one = seq([row(1,1,cell(1,42))])
    cases = [
        ("주함수",ok(opt(row(3,71,cell(2,target=key(2,10)))))),
        ("상품삭제",err("DELETE_RESTRICT",3,71,2)),
        ("주문취소",ok(seq([key(4,5),key(3,71)]))),
        ("중복접수",ok('접수기록(먼저쓴판: 1, 늦은접수: "E_DATA_STALE", 재접수: "E_CELL_UNIQUE", 남은행들: '+one+')')),
    ]
    for entry,want in cases:
        assert invoke(exe,"run",image,entry)==want
        if full: assert invoke(exe,"run",APP,entry,*LINK)==want
    return dict(staticWrongTypeRefused=True,examples=len(cases),alsoFromSource=full)


def check(exe,full=False):
    if not __debug__: raise ValueError("Assertions required")
    exe = Path(exe).resolve(strict=True)
    files = (SRC,LIB,APP,LOCK)
    hashes = {p.name:digest(p) for p in files}
    with TemporaryDirectory(prefix="행 검사 ") as tmp:
        home = Path(tmp)
        links = identity(exe,home,full)
        app = example(exe,home,full)
        number_cases(exe,home)
        source_image = home/"원문.obc"
        invoke(exe,"build",SRC,source_image)
        counts = batch(exe,source_image,full)
        if full:
            package_image = home/"패키지.obc"
            invoke(exe,"build",LIB,package_image)
            assert batch(exe,package_image,full)==counts
        assert hashes=={p.name:digest(p) for p in files}
    return dict(compiler=digest(exe),sources=hashes,links=links,app=app,
                batch=counts,imagesCompared=2 if full else 1)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description="표별 행키, 제약과 삭제 정책을 검증합니다.")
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
