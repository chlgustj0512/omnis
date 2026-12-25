"""Compare Omnis filtering, exact aggregates and linked orders with independent checks."""
import argparse
from collections import Counter
from contextlib import closing
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import random
import sqlite3
from tempfile import TemporaryDirectory

from check_relations import ROOT, LIB as REL, digest, invoke, literal, structure
from check_refactor import run

SRC = ROOT/"src/stdlib/aggregate/집계.omni"
LIB = SRC.with_suffix(".ons")
APP = ROOT/"examples/data/결제요약.omni"
REPORT = APP.with_name("결제표.omni")
ORDERS = APP.with_name("주문표.omni")
CUSTOMERS = APP.with_name("고객표.omni")
INDEX_APP = APP.with_name("고객색인.omni")
INDEX = ROOT/"src/stdlib/groups/정수색인.omni"
INPUTS = ROOT/"고객표.omapp"
WRITE = ROOT/"src/stdlib/numbers/정수쓰기.omni"
READ = ROOT/"src/tools/수읽기.omni"
LOCK = APP.with_name("결제.lock")
LINK = ("--lock", LOCK, "--library", REL, "--library", LIB)
PREVIEW = ("성공([내역(고객: 10, 합계: 있음(0), 결제모름수: 0, 주문수: 1, 결제수: 1, 금액수: 1), "
           "내역(고객: 20, 합계: 없음, 결제모름수: 0, 주문수: 0, 결제수: 0, 금액수: 0), "
           "내역(고객: 30, 합계: 있음(4701), 결제모름수: 1, 주문수: 4, 결제수: 2, 금액수: 2), "
           "내역(고객: 40, 합계: 없음, 결제모름수: 0, 주문수: 1, 결제수: 1, 금액수: 0)])")
TRUTH = {True:"참", False:"거짓", None:"논리.모름"}
UNKNOWN = "조건이 모름입니다"
EMPTY = "빈 그룹 표시는 한 번만 단독으로 씁니다"


def problem(code, index, reason):
    return f'실패(집계::문제(코드: "{code}", 위치: {index}, 사유: "{reason}"))'


def option(x):
    return "없음" if x is None else f"있음({x})"


def measured(x):
    # None = confirmed absence. A string is the reason for an unknown value.
    return f"미확인({literal(x)})" if isinstance(x,str) else f"확인({option(x)})"


def sample(row):
    pred,value = row
    return f"집계::표본(조건값:{TRUTH[pred]},수치:{measured(value)})"


def vector(items):
    return "["+",".join(items)+"]"


def keyed(groups):
    rows = []
    for key,items in groups:
        if not items:
            rows.append(f"집계::키행(키:{key})")
        rows.extend(f"집계::키행(키:{key},내용:있음({sample(x)}))" for x in items)
    return vector(rows)


def positions(rows, exclude):
    yes = [i for i,(p,_) in enumerate(rows,1) if p is True]
    unknown = [i for i,(p,_) in enumerate(rows,1) if p is None]
    if unknown and not exclude:
        return problem("E_FILTER_UNKNOWN",unknown[0],UNKNOWN)
    return f"성공(집계::선별(선택행들: {yes}, 모름행들: {unknown}))"


def summary(rows, exclude, offset=0):
    unknown = []
    for i,(p,v) in enumerate(rows,offset+1):
        if p is None:
            if not exclude: return problem("E_FILTER_UNKNOWN",i,UNKNOWN)
            unknown.append(i)
        if p is True and isinstance(v,str):
            return problem("E_VALUE_UNKNOWN",i,v)
    selected = [x for p,x in rows if p is True]
    nums = [x for x in selected if x is not None]
    total = sum(nums) if nums else None
    avg = Fraction(total,len(nums)) if nums else None
    return (f"집계::통계(전체수: {len(rows)}, 선택수: {len(selected)}, 모름행들: {unknown}, "
            f"값수: {len(nums)}, 합계: {option(total)}, 평균: {option(avg)}, "
            f"최솟값: {option(min(nums,default=None))}, 최댓값: {option(max(nums,default=None))})")


def grouped(groups, exclude):
    result = []
    offset = 0
    for key,rows in groups:
        s = summary(rows,exclude,offset)
        if s.startswith("실패("): return s
        result.append(f"집계::그룹(키: {key}, 통계값: {s})")
        offset += max(1,len(rows))  # the joined table includes empty anchors
    return "성공(["+", ".join(result)+"])"


def check_sql(db,groups):
    # A second oracle only for known measurements and small integers.
    # Keep an anchor per group so a group with no orders survives the query.
    db.execute("DELETE FROM customers")
    db.execute("DELETE FROM orders")
    db.executemany("INSERT INTO customers VALUES (?)",[(key,) for key,_ in groups])
    db.executemany("INSERT INTO orders VALUES (?,?,?)",
                   [(key,p,x) for key,rows in groups for p,x in rows])
    query = """SELECT c.k, COUNT(o.k), COUNT(CASE WHEN p THEN 1 END),
               COUNT(CASE WHEN p THEN v END), SUM(CASE WHEN p THEN v END),
               MIN(CASE WHEN p THEN v END), MAX(CASE WHEN p THEN v END),
               COUNT(CASE WHEN o.k IS NOT NULL AND p IS NULL THEN 1 END)
               FROM customers c LEFT JOIN orders o ON o.k=c.k GROUP BY c.k ORDER BY c.k"""
    rows = db.execute(query).fetchall()
    for (key,items),actual in zip(groups,rows,strict=True):
        values = [x for p,x in items if p is True and x is not None]
        assert actual==(key,len(items),sum(p is True for p,_ in items),len(values),
                        sum(values) if values else None,min(values,default=None),
                        max(values,default=None),sum(p is None for p,_ in items))
    return len(rows)


def check_link(exe,home,full):
    fresh = home/"새묶음.ons"
    invoke(exe,"pack",fresh,SRC)
    assert structure(fresh)==structure(LIB)
    pin = json.loads(LOCK.read_bytes())
    expected = []
    for name,path in (("관계",REL),("집계",LIB)):
        doc = json.loads(path.read_bytes())
        expected.append(dict(alias=name,module=name,packageId=doc["packageId"],revision=doc["revision"]))
    assert sorted(pin["imports"],key=lambda x:x["alias"])==expected
    styles = list(product(("ko","en","both"),("compact","explicit"))) if full else [("both","compact")]
    for lang,style in styles:
        src = home/f"{lang}-{style}.omni"
        back = src.with_suffix(".ons")
        invoke(exe,"unpack",LIB,src,"--lang",lang,"--"+style)
        invoke(exe,"pack",back,src)
        assert back.read_bytes()==LIB.read_bytes()
    image = home/"결제.obc"
    invoke(exe,"build",APP,image,*LINK)
    example = [(10,[(True,0)]),(20,[]),(30,[(True,3500),(False,"취소 거래"),
               (None,"승인 대기"),(True,1201)]),(40,[(True,None)])]
    for args,want in [([],PREVIEW),(["오늘","--arg","참"],grouped(example,True)),
                      (["오늘","--arg","거짓"],grouped(example,False))]:
        assert invoke(exe,"run",APP,*args,*LINK)==invoke(exe,"run",image,*args)==want
    for keys,limit,code in [([4,4],3,"E_KEY_DUPLICATE"),([1],3,"E_KEY_MISSING"),([4],0,"E_JOIN_ROWS")]:
        assert invoke(exe,"run",image,"결제집계","--arg",literal(keys),
                      "--arg","[주문(구매자:4,결제됨:참,금액:확인(있음(2)))]","--arg",limit,
                      "--arg","참")==problem(code,0,"고객과 주문을 연결할 수 없습니다")
    stale = home/"이전.lock"
    next(x for x in pin["imports"] if x["alias"]=="집계")["revision"] = "0"*64
    stale.write_text(literal(pin),encoding="utf8")
    invoke(exe,"run",APP,"--lock",stale,"--library",REL,"--library",LIB,error="E_REVISION")
    invoke(exe,"run",APP,"--lock",LOCK,"--library",REL,"--library",fresh,error="E_IMPORT")
    return image,len(styles)


def vectors(full):
    yield []
    yield [(True,0),(True,0),(False,-2),(None,"무응답"),(True,None)]
    yield [(True,None)]
    yield [(True,"승인 증빙 없음"),(None,0)]
    yield [(None,2),(True,"읽기 실패")]
    yield [(True,10**100),(True,10**100+1),(True,-10**100)]
    yield [(True,-7),(True,-3),(True,-1)]
    if full:
        states = list(product((True,False,None),(None,-1,0,2,"응답 없음")))
        for n in (1,2):
            yield from product(states,repeat=n)


def random_groups(full):
    rng = random.Random(120114)
    yield []
    yield [(-9,[]),(0,[(None,None),(True,None)]),(1,[]),(2,[(True,2),(True,2)])]
    for _ in range(48 if full else 3):
        keys = sorted(rng.sample(range(-8,9),rng.randrange(1,7)))
        yield [(k,[(rng.choice([True,True,None,False]),rng.choice([None,0,-70,3,3,11]))
                    for _ in range(rng.randrange(6))]) for k in keys]


def batch(exe,image,full):
    counts = Counter()
    queue = []
    fingerprint = digest(image)
    def flush():
        if not queue: return
        args = []
        for entry,values,_,_ in queue:
            args.extend(["--case",entry,"--arg",values[0],"--arg",values[1]])
        result = json.loads(invoke(exe,"run-many",image,"--expect",fingerprint,*args))
        assert result["imageSha256"]==fingerprint
        for i,(row,(entry,values,want,kind)) in enumerate(zip(result["results"],queue,strict=True)):
            assert (row["entry"],row["args"])==(entry,values)
            assert row["type"]==f"result<{kind},집계::문제>"
            assert row["value"]==want,(entry,values,want,row["value"])
            if i%2: assert row["state"]==result["results"][i-1]["state"]
            counts["calls"]+=1
        queue.clear()

    def send(names,kind,items,exclude,want):
        for n in names:
            queue.append(("집계::"+n,[items,TRUTH[exclude]],want,kind))
        if len(queue)>=16 or sum(len(row[1][0]) for row in queue)>14000:
            flush()

    def group_test(groups):
        counts["groupTables"]+=1
        for exclude in (False,True):
            send(("키별","groupSorted"),"list<집계::그룹>",keyed(groups),exclude,grouped(groups,exclude))

    for rows in vectors(full):
        counts["sampleVectors"]+=1
        for exclude in (False,True):
            send(("조건위치","filterPositions"),"집계::선별",
                 vector(TRUTH[p] for p,_ in rows),exclude,positions(rows,exclude))
            s = summary(rows,exclude)
            send(("요약","summarize"),"집계::통계",vector(map(sample,rows)),exclude,
                 s if s.startswith("실패(") else f"성공({s})")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE customers(k INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE orders(k INTEGER NOT NULL,p INTEGER,v INTEGER)")
        for groups in random_groups(full):
            counts["sqlGroups"]+=check_sql(db,groups)
            counts["sqlTables"]+=1
            group_test(groups)
    group_test([(-10**90,[]),(10**90,[(True,10**100),(True,10**100+1)])])
    group_test([(0,[]),(1,[(False,"취소"),(None,0)]),(3,[(True,"내역 누락")])])
    marked = [(True,0)]
    for groups in ([(1,[]),(1,[])],[(1,marked),(1,[])],[(1,[]),(1,marked)]):
        send(("키별","groupSorted"),"list<집계::그룹>",keyed(groups),True,problem("E_GROUP_EMPTY",2,EMPTY))
    send(("키별","groupSorted"),"list<집계::그룹>",keyed([(1,marked),(-1,[])]),False,
         problem("E_GROUP_ORDER",2,"키가 오름차순이 아닙니다"))
    flush()
    return dict(counts)


def linked_cases(exe,image,full):
    # Feed unsorted customers and interleaved orders to the actual linked app.
    rng = random.Random(141204)
    total = 0
    for groups in random_groups(full):
        keys = [key for key,_ in groups]
        orders = [(key,p,x) for key,items in groups for p,x in items]
        rng.shuffle(keys)
        rng.shuffle(orders)
        expected = [(key,[(p,v) for k,p,v in orders if k==key]) for key in sorted(keys)]
        spec = vector(f"주문(구매자:{k},결제됨:{TRUTH[p]},금액:{measured(v)})" for k,p,v in orders)
        for exclude in (False,True):
            result = invoke(exe,"run",image,"결제집계","--arg",literal(keys),"--arg",spec,
                            "--arg",len(keys)+len(orders),"--arg",TRUTH[exclude])
            assert result==grouped(expected,exclude),(orders,result)
            total+=1
    return total


def stress(exe,home):
    # Generate native data inside the program, independent of the shell's argument length.
    src = home/"긴목록.omni"
    src.write_text("""1 함수 주함수
1-1 입력 크기 종류:정수
1-2 입력 나누기 종류:판정
1-3 출력 결과<목록<집계::그룹>,집계::문제>
1-4 변수 행들 종류:목록<집계::키행> 값:[]
1-5 변수 번호 종류:정수 값:0
1-6 변수 키 종류:정수 값:0
1-7 반복 방식:동안 조건값:번호<크기
1-7-1 조건 값:나누기
1-7-1-1 참일때
1-7-1-1-1 바꾸기 대상:키 값:번호
1-7-1-2 거짓일때
1-7-2 상수 표본값 값:집계::표본(조건값:참,수치:확인(있음(번호)))
1-7-3 바꾸기 대상:행들 값:목록.추가(행들,집계::키행(키:키,내용:있음(표본값)))
1-7-4 바꾸기 대상:번호 값:번호+1
1-8 반환 집계::키별(행들:행들,모름제외:거짓)
""",encoding="utf8")
    image = home/"긴목록.obc"
    invoke(exe,"build",src,image,*LINK)
    for n,split in [(2048,False),(512,True)]:
        groups = [(i,[(True,i)]) for i in range(n)] if split else [(0,[(True,i) for i in range(n)])]
        assert invoke(exe,"run",image,"주함수","--arg",n,"--arg",TRUTH[split])==grouped(groups,False)
    return dict(singleGroupRows=2048,singletonGroups=512)


def decimal_report(exe, home):
    number = home/"수.obc"
    invoke(exe, "build", WRITE, number, "--source", READ)
    # Compute the expected spelling outside both Omnis readers and writers.
    values = [0, -1, 9, 10, 9999, -10000, 10001, 10**20, -(2**127), 10**80+7,
              10**4095, -(10**4096-1)]
    for n, value in enumerate(values):
        entry = "수표기::정수쓰기" if n % 2 else "수표기::format_integer"
        text = invoke(exe, "run", number, entry, "--arg", value)
        assert text == f'성공("{value}")'
        assert invoke(exe, "run", number, "수읽기::정수읽기", "--arg", text[3:-1]) == f"성공(있음({value}))"
    for bad in ("1/2", '"12"'):
        invoke(exe, "run", number, "수표기::정수쓰기", "--arg", bad, error="E_TYPE")
    invoke(exe, "run", number, "수표기::정수쓰기", "--arg", "9"*4097, error="E_RESOURCE")
    image = home/"결제표.obc"
    options = ["--source", REPORT, "--source", WRITE, *LINK]
    invoke(exe, "build", APP, image, *options)
    header = "고객,합계,결제모름수,주문수,결제수,금액수\r\n"
    rows = "10,0,0,1,1,1\r\n20,,0,0,0,0\r\n30,4701,1,4,2,2\r\n40,,0,1,1,0\r\n"
    for source, flags in [(APP, options), (image, [])]:
        assert invoke(exe, "run", source, "오늘표", *flags) == f"성공({literal(header+rows)})"
    dest = home/"오늘 결제.csv"
    export = [image, "--result", "오늘표", "--out", dest]
    receipt = json.loads(invoke(exe, "plan-stream", *export))
    assert not dest.exists() and receipt["plan"]["preview"] == header+rows
    for action in ("save", "verify"):
        reply = json.loads(invoke(exe, action+"-stream", *export, "--expect", receipt["ticket"]))
        assert reply == dict(receipt, action=action)
        assert dest.read_bytes() == (header+rows).encode()
    assert invoke(exe, "run", image, "결제표", "--arg", "[]") == f"성공({literal(header)})"
    refund = -(10**64+35)
    data = f"[내역(고객:99,합계:있음({refund}),결제모름수:0,주문수:1,결제수:1,금액수:1)]"
    want = header + f"99,{refund},0,1,1,1\r\n"
    assert invoke(exe, "run", image, "결제표", "--arg", data) == f"성공({literal(want)})"
    # Build rows inside the program so the command line is independent of size.
    batch = home/"행만들기.omni"
    batch.write_text("""104 함수 내역표
104-1 입력 수 종류:정수
104-2 출력 결과<글자,집계::문제>
104-3 변수 모음 종류:목록<내역> 값:[]
104-4 반복 방식:정해진횟수 횟수:수
104-4-1 바꾸기 대상:모음 값:목록.추가(모음,내역(고객:목록.길이(모음)+1,합계:있음(-35),결제모름수:0,주문수:1,결제수:1,금액수:1))
104-5 반환 결제표(모음)
""", encoding="utf8")
    bulk = home/"환불.obc"
    invoke(exe, "build", APP, bulk, "--source", batch, *options)
    for count in (1024,4096):
        dest = home/f"환불{count}.csv"
        export = [bulk, "--result", "내역표", "--out", dest]
        receipt = json.loads(invoke(exe, "plan-stream", *export, "--arg", count))
        assert not dest.exists() and "preview" not in receipt["plan"]
        invoke(exe, "save-stream", *export, "--expect", receipt["ticket"], "--arg", count)
        assert dest.read_bytes() == (header + "".join(f"{i},-35,0,1,1,1\r\n" for i in range(1,count+1))).encode()
    return len(values)


def order_report(exe,home):
    image,source,dest = home/"주문표.obc",home/"주문.csv",home/"주문 내역.csv"
    invoke(exe,"build",APP,image,"--source",ORDERS,"--source",READ,"--source",REPORT,"--source",WRITE,*LINK)
    args = [image,"--csv","주문시작","주문처리","주문완료","--read-file",source,"--out",dest]
    cli = [exe,"--run-memory","64KiB"]
    head = "고객,결제,금액\r\n"
    header = "고객,합계,결제모름수,주문수,결제수,금액수\r\n"
    count = 4096
    data = (head+"".join(f"{i},승인,-35\r\n" for i in range(1,count+1))).encode()
    expected = (header+"".join(f"{i},-35,0,1,1,1\r\n" for i in range(1,count+1))).encode()
    source.write_bytes(data)
    receipt = json.loads(run(*cli,"plan-stream",*args))
    plan = receipt["plan"]
    assert plan["format"]=="omnis-rows/1" and plan["separator"]=="csv"
    assert (plan["rows"],plan["columns"],plan["summary"])==(count,3,str(count))
    assert plan["inputSha256"]==digest(source) and not dest.exists()
    tail = [*args,"--expect",receipt["ticket"]]
    before = set(home.iterdir())
    for bad,error in [
        (data.removesuffix(b"-35\r\n")+b"oops\r\n","E_STREAM_RESULT: 표의 4097번째 기록. E_NUM_SYNTAX"),
        (data.removesuffix(b",-35\r\n"),"<표 기록>:4097 [-] E_ROWS_WIDTH"),
        (b"\xef\xbb\xbf"+data,"<표 저장>:1 [-] E_STREAM_STALE"),
        (b"","E_ROWS_HEADER"),
        ((head+",승인,1").encode(),"E_CUSTOMER"),
        ((head+"1,오타,0").encode(),"E_STATUS")]:
        source.write_bytes(bad)
        run(*cli,"save-stream",*tail,error=error)
        assert source.read_bytes()==bad and set(home.iterdir())==before
    source.write_bytes(data)
    run(exe,"--run-memory","4KiB","save-stream",*tail,error="E_RESOURCE")
    assert set(home.iterdir())==before
    for action in ("save","verify"):
        assert json.loads(run(*cli,action+"-stream",*tail))==dict(receipt,action=action)
        assert source.read_bytes()==data and dest.read_bytes()==expected and plan["outputSha256"]==digest(dest)
    run(*cli,"save-stream",*tail,error="E_STREAM_EXISTS")
    assert dest.read_bytes()==expected
    dest.write_bytes(expected[:-3]+b"0\r\n")
    run(*cli,"verify-stream",*tail,error="<표 기록>:4097 [-] E_STREAM_MISMATCH")
    # Repeated customers remain separate orders. Zero, no price, pending and cancelled differ.
    source.write_bytes((head+'7,승인,0\n7,승인,\n7,대기,\n7,취소,25\n"8",승인,"-35"').encode())
    args[-1] = home/"상태.csv"
    ticket = json.loads(run(*cli,"plan-stream",*args))["ticket"]
    run(*cli,"save-stream",*args,"--expect",ticket)
    assert args[-1].read_bytes()==(header+"7,0,0,1,1,1\r\n7,,0,1,1,0\r\n7,,1,1,0,0\r\n7,,0,1,0,0\r\n8,-35,0,1,1,1\r\n").encode()
    return count


def customer_report(exe,home):
    from check_stream_bytes import check as publish
    image,source = home/"고객표.obc",home/"고객 주문.csv"
    explicit = home/"고객표-직접.obc"
    invoke(exe,"build",APP,explicit,"--source",ORDERS,"--source",CUSTOMERS,"--source",READ,
           "--source",REPORT,"--source",WRITE,"--source",INDEX_APP,"--source",INDEX,*LINK)
    invoke(exe,"build","--inputs",INPUTS,image,"--recheck-libraries")
    assert explicit.read_bytes() == image.read_bytes()
    entries = ["--csv","고객시작","고객처리","고객완료"]
    head = "고객,결제,금액\r\n"
    header = "고객,합계,결제모름수,주문수,결제수,금액수\r\n"
    # Empty input after the header, one long group, then transitions to the last group.
    cases = [([],0,""), (["7,승인,1"]*4096,1,"7,4096,0,4096,4096,4096\r\n"),
             (["-1,대기,","-1,취소,5","0,승인,","1,승인,5","1,승인,-5","2,승인,0",
               "30,승인,3500","30,취소,88","30,대기,","30,승인,1201","40,승인,"],6,
              "-1,,1,2,0,0\r\n0,,0,1,1,0\r\n1,0,0,2,2,2\r\n2,0,0,1,1,1\r\n30,4701,1,4,2,2\r\n40,,0,1,1,0\r\n")]
    count = 4096
    orders = [f"{n},{payment}" for n in range(1,count+1)
              for payment in ("승인,3500","취소,9","대기,","승인,-35")]
    for i,(rows,groups,expected) in enumerate(cases):
        source.write_bytes((head+"\r\n".join(rows)).encode())
        publish(exe,image,source,home/f"고객{i}.csv",(header+expected).encode(),entries,
                limit="64KiB",summary=(len(rows),str(groups)))
    data = (head+"\r\n".join(orders)).encode()  # No line terminator on the final order.
    expected = (header+"".join(f"{i},3465,1,4,2,2\r\n" for i in range(1,count+1))).encode()
    source.write_bytes(data)
    out = home/"고객별.csv"
    args = [image,*entries,"--read-file",source,"--out",out]
    ticket = json.loads(run(exe,"--run-memory","64KiB","plan-stream",*args))["ticket"]
    # Even a late order violation after thousands of emitted rows must not publish a prefix.
    bad = data+b"\r\n"+'1,승인,1'.encode()
    source.write_bytes(bad)
    before = set(home.iterdir())
    run(exe,"--run-memory","64KiB","save-stream",*args,"--expect",ticket,
        error=f"E_STREAM_RESULT: 표의 {len(orders)+2}번째 기록. E_GROUP_ORDER")
    assert source.read_bytes()==bad and set(home.iterdir())==before
    source.write_bytes(data)
    assert publish(exe,image,source,out,expected,entries,limit="64KiB",summary=(len(orders),str(count)))==ticket
    out.write_bytes(expected[:-3]+b"9\r\n")
    run(exe,"verify-stream",*args,"--expect",ticket,error="<표 마감>:1 [-] E_STREAM_MISMATCH")
    mixed = ["--csv","미정렬시작","미정렬처리","미정렬완료"]
    indexed = ["--csv","색인시작","색인처리","색인완료"]
    modes = [("미정렬",mixed),("색인",indexed)]
    for i,(rows,groups,body) in enumerate(cases):
        source.write_bytes((head+"\r\n".join(reversed(rows))).encode())
        for mode,functions in modes:
            publish(exe,image,source,home/f"{mode}{i}.csv",(header+body).encode(),functions,
                    limit="1MiB",summary=(len(rows),str(groups)))

    # Give each customer signed keys, refunds and an extra pending payment on some keys.
    rows, lines = [], [header]
    for key in range(-256,256):
        payments = ["승인,3500","취소,9","대기,","승인,-35","승인,","취소,","승인,0","대기,100"]
        if key%3 == 0:
            payments[0] = f"승인,{key}"
        if key%5 == 0:
            payments[1] = "대기,"
        rows.extend(f"{key},{payment}" for payment in payments)
        total = (key if key%3 == 0 else 3500)-35
        lines.append(f"{key},{total},{3 if key%5 == 0 else 2},8,4,3\r\n")
    random.Random(1701).shuffle(rows)
    source.write_bytes((head+"\r\n".join(rows)).encode())
    for mode,functions in modes:
        out = home/f"{mode}-섞인주문.csv"
        args = [image,*functions,"--read-file",source,"--out",out]
        before = set(home.iterdir())
        original = source.read_bytes()
        ticket = json.loads(run(exe,"--run-memory","1MiB","plan-stream",*args))["ticket"]
        run(exe,"--run-memory","256KiB","save-stream",*args,"--expect",ticket,error="E_RESOURCE")
        assert source.read_bytes()==original and set(home.iterdir())==before
        bad = original+"\r\n1,없는상태,1".encode()
        source.write_bytes(bad)
        run(exe,"--run-memory","1MiB","save-stream",*args,"--expect",ticket,
            error=f"E_STREAM_RESULT: 표의 {len(rows)+2}번째 기록. E_STATUS")
        assert source.read_bytes()==bad and set(home.iterdir())==before
        source.write_bytes(original)
        assert publish(exe,image,source,out,"".join(lines).encode(),functions,limit="1MiB",
                       summary=(len(rows),"512"))==ticket

    # Distinct amounts expose a row that moved to the wrong key when a page split.
    distinct = [f"{k},승인,{k-count//2}" for k in range(count)]
    expected = (header+"".join(f"{k},{k-count//2},0,1,1,1\r\n" for k in range(count))).encode()
    for name,functions,ordered,limit in [("고객순",entries,distinct,"64KiB"),
                                          ("역순",indexed,reversed(distinct),"8MiB")]:
        source.write_bytes((head+"\r\n".join(ordered)).encode())
        publish(exe,image,source,home/f"{name}-개별.csv",expected,functions,
                limit=limit,summary=(count,str(count)))
    return dict(orders=len(orders),customers=count,mixedOrders=len(rows),mixedCustomers=len(lines)-1,
                indexedCustomers=len(distinct))


def selected_customers(exe, home):
    from check_stream_bytes import check as publish
    image, source = home/"선별.obc", home/"결제.csv"
    inputs = ["--inputs", ROOT/"선별고객.omapp"]
    run(exe, "build", *inputs, image, "--recheck-libraries")
    assert run(exe, "run", image) == PREVIEW
    # The original query still finds exact row numbers under its qualified name.
    query = ["--arg", '["고객","결제"]', "--arg", '[["3","대기"],["2","승인"]]',
             "--arg", '[검색::정확히(개수:1,조건들:[검색::일치(열:"결제",내용:"승인")])]']
    assert run(exe, "run", *inputs, "검색::주함수", *query) == "성공([2])"
    entries = ["--csv", "선별시작", "선별처리", "선별완료"]
    prefix = "고객,합계,결제모름수,주문수,결제수,금액수\r\n"
    rows = ("고객,결제,금액\r\n3,대기,\r\n2,승인,0\r\n1,승인,7\r\n4,승인,\r\n"
            "3,승인,-7\r\n2,취소,300\r\n1,승인,-8\r\n")
    source.write_bytes(rows.encode())
    paid = '검색::일치(열:"결제",내용:"승인")'
    absent = '검색::일치(열:"금액",내용:"")'
    for i, (terms, count, body) in enumerate([
            ([paid], 4, "1,-1,0,2,2,2\r\n2,0,0,1,1,1\r\n3,-7,0,1,1,1\r\n4,,0,1,1,0\r\n"),
            ([absent], 2, "3,,1,1,0,0\r\n4,,0,1,1,0\r\n"),
            ([paid, absent], 1, "4,,0,1,1,0\r\n"),
            ([paid.replace("승인", "취소"), absent], 0, "")]):
        publish(exe, image, source, home/f"선별{i}.csv", (prefix+body).encode(), entries,
                ["--arg", vector(terms)], limit="64KiB", summary=(7, str(count)))
    out = home/"미저장.csv"
    args = [image, *entries, "--read-file", source, "--out", out]
    for invalid, code in [([], "EMPTY"), ([paid, paid], "REPEAT"), ([paid.replace("결제", "상태")], "COLUMN")]:
        run(exe, "plan-stream", *args, "--arg", vector(invalid), error="E_QUERY_"+code)
    # These two conditions return identical rows. The user's selection still matters.
    customer = '검색::일치(열:"고객",내용:"4")'
    ticket = json.loads(run(exe, "plan-stream", *args, "--arg", vector([customer])))["ticket"]
    run(exe, "save-stream", *args, "--expect", ticket, "--arg", vector([paid, absent]), error="E_STREAM_STALE")
    assert source.read_bytes() == rows.encode() and not out.exists()
    bad = (rows+"4,오타,1\r\n").encode()
    source.write_bytes(bad)
    run(exe, "save-stream", *args, "--expect", ticket, "--arg", vector([customer]),
        error="표의 9번째 기록. E_STATUS")
    assert source.read_bytes() == bad and not out.exists()
    print("조건별 고객 집계 · 같은 앱의 두 진입점, 환불·대기·빈칸·0원 구분과 원래 오류 위치 확인")


def check(exe,full=False):
    if not __debug__: raise ValueError("Assertions required")
    exe = Path(exe).resolve(strict=True)
    files = (SRC,LIB,REL,LOCK,APP,REPORT,ORDERS,CUSTOMERS,INDEX_APP,INDEX,WRITE,READ,INPUTS)
    hashes = {p.name:digest(p) for p in files}
    with TemporaryDirectory(prefix="집계 검사 ") as tmp:
        home = Path(tmp)
        linked,styles = check_link(exe,home,full)
        images = []
        for src in (SRC,LIB):
            image = home/(src.suffix[1:]+".obc")
            invoke(exe,"build",src,image)
            images.append(image)
        samples = [(True,None),(False,"취소"),(None,1),(True,1),(True,2)]
        for source in (SRC,LIB,*images):
            for name in ("요약","summarize"):
                assert invoke(exe,"run",source,"집계::"+name,"--arg",vector(map(sample,samples)),
                              "--arg","참")==f"성공({summary(samples,True)})"
        for args,error in [([], "E_ENTRY"),(["--arg","논리.모름"],"E_TYPE")]:
            invoke(exe,"run",images[0],"집계::요약","--arg","[]",*args,error=error)
        for v in ("1/3",'"20"'):
            invoke(exe,"run",images[0],"집계::요약","--arg",
                   f"[집계::표본(조건값:참,수치:확인(있음({v})))]","--arg","참",error="E_TYPE")
        counts = batch(exe,images[0],full)
        if full: assert batch(exe,images[1],True)==counts
        info = dict(compiler=digest(exe),sources=hashes,projections=styles,
                    linkedExamples=6,linkedJoinErrors=3,linkedCases=linked_cases(exe,linked,full),
                    importErrors=2,argumentErrors=4,directChecks=8,batch=counts,
                    batchBuilds=2 if full else 1,sqlite=sqlite3.sqlite_version)
        info["integerRoundTrips"]=decimal_report(exe,home)
        info["orders"]=order_report(exe,home)
        info["groupedReport"]=customer_report(exe,home)
        selected_customers(exe,home)
        if full: info["stress"]=stress(exe,home)
        assert hashes=={p.name:digest(p) for p in files}
        return info


if __name__=="__main__":
    parser = argparse.ArgumentParser(description="조건 선택과 고객별 결제 집계를 대조합니다.")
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
