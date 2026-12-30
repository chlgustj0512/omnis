"""Check the native ledger, its cooperative scheduler and the real task/channel path."""
import argparse
from collections import Counter
from contextlib import closing
from itertools import product
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from check_rows import ROOT, SRC as ROWS, LIB as BASE, LINK as BASE_LINK
from check_rows import book, cell, col, err, key, number_cases, ok, opt, row, seq, table, ver
from check_relations import digest, invoke, literal, structure

SRC = ROWS.with_name("거래.omni")
CHANNEL = SRC.with_name("거래연결.omni")
PURE = SRC.with_name("행관리-거래.ons")
LIVE = SRC.with_name("행관리-거래연결.ons")
APP = ROOT/"examples/data/이체.omni"
PIN = APP.with_name("거래.lock")
LOCK = APP.with_suffix(".lock")
LINK = ("--lock",LOCK,"--library",LIVE)
T = [table(1,col(1,True,lo=0))]
K = key(1,1)


def tx(name,**fields):
    return "거래::"+name+"("+", ".join(f"{k}: {v}" for k,v in fields.items())+")"


def account(n):
    return row(1,1,cell(1,n))


def ledger(value=10,rev=0):
    return book(T,[account(value)],rev)


def change(n,k=K):
    return tx("단계",조정=opt(tx("증감",대상=k,칸번호=1,변화량=n)))


def query(k=K):
    return tx("단계",읽기=opt(k))


def nest(action):
    return tx("단계",중첩=opt(literal(action)))


def put(value):
    return tx("단계",쓰기=opt(tx("행변경",추가="[]",교체=seq([account(value)]))))


def plan(i,steps,ro=False,expected=None):
    return tx("계획",거래번호=i,읽기전용="참" if ro else "거짓",단계들=seq(steps),예상=opt(expected))


def signal(action,i=0):
    return tx("신호",동작=literal(action),거래번호=i)


def receipt(i,rev,step,values=(),status="확정",problem=None):
    if problem:
        assert problem.startswith("실패(") and problem.endswith(")")
        status="실패"
    return tx("영수증",거래번호=i,상태=literal(status),자료판=rev,단계번호=step,
              읽은값들=seq(map(opt,values)),원인=opt(problem[3:-1] if problem else None))


def report(final,receipts,events):
    notices = [tx("통지",거래번호=i,상태=literal(state),자료판=rev) for i,state,rev in events]
    return tx("보고",최종=final,기록들=seq(receipts),통지들=seq(notices))


def cases(send):
    def run(plans,want,start=ledger(),signals=None):
        args = [start,seq(plans)]
        if signals is not None: args.append(seq(signals))
        send("실행" if signals is None else "제어",args,want)
    def one(steps,final=ledger(),reads=(),rev=0,failure=None,at=None,ro=False,expected=None):
        events = [(1,"접수",0),(1,"시작",0),(1,"실패" if failure else "확정",rev)]
        record = receipt(1,rev,at or len(steps),reads,problem=failure)
        run([plan(1,steps,ro,expected)],ok(report(final,[record],events)))

    run([],ok(report(ledger(),[],[])))
    run([plan(1,[query()]),plan(1,[change(1)])],err("TX_ID_DUPLICATE"))
    run([plan(0,[query()])],err("TX_ID"))
    huge = 10**52+7
    prefix = [plan(i*1397,[]) for i in range(1,261)] + [plan(huge,[])]
    for a,b,code in [(0,huge,"TX_ID"),(huge,0,"TX_ID_DUPLICATE")]:
        run(prefix+[plan(a,[]),plan(b,[])],err(code),signals=[signal("오류",1)])
    for numbers,code in [([huge,1,huge,0],"TX_ID_DUPLICATE"),([huge,-1,huge],"TX_ID")]:
        run([plan(n,[query()]) for n in numbers],err(code),signals=[])
    run([plan(huge,[]),plan(1,[])],ok(report(ledger(),[],[])),signals=[])
    run([plan(2,[query()])],err("TX_SIGNAL"),signals=[signal("신청",2),signal("취쇼",2)])
    run([plan(1,[change(2)])],err("TX_UNKNOWN"),signals=[signal("취소",2)])
    run([plan(1,[query()])],err("TX_SIGNAL"),signals=[signal("진행",1)])
    run([],err("ROW_DUPLICATE",1,1),start=book(T,[account(10)]*2))
    one([],failure=err("TX_EMPTY"),at=1)
    one([query(),change(1)],failure=err("TX_READ_ONLY"),ro=True)
    one([tx("단계")],failure=err("TX_STEP"))
    one([tx("단계",읽기=opt(K),중첩=opt(literal("저장")))],failure=err("TX_STEP"))
    one([nest("메일발송")],failure=err("TX_STEP"))
    one([nest("복원")],failure=err("TX_SAVEPOINT"))
    one([nest("합침")],failure=err("TX_SAVEPOINT"))
    one([nest("저장"),change(1)],failure=err("TX_OPEN_SAVEPOINT"),at=3)
    one([change(5),query(),change(-16)],failure=err("CELL_RANGE",1,1,1))
    one([change(1,key(1,2))],failure=err("ROW_MISSING",1,2))
    one([query(key(1,2))],reads=[None],ro=True)
    one([put(20)],failure=err("TX_EXPECTED"))
    one([put(20)],ledger(20,1),rev=1,expected=ver())
    one([put(20)],failure=err("DATA_STALE"),expected=ver(1))
    one([change(1)],failure=err("SCHEMA_MISMATCH"),expected=ver(0,3))
    one([query()],failure=err("LEDGER_MISMATCH"),expected=ver(name="다른장부"))
    one([change(10**60),change(1)],ledger(10**60+11,1),rev=1)
    drop = tx("단계",삭제=opt(seq([K])))
    one([drop,query()],book(T,[],1,[K]),[None],1)
    one([nest("저장"),drop,query(),nest("복원"),query()],reads=[account(10)])
    one([nest("저장"),change(1),nest("합침"),change(-15)],failure=err("CELL_RANGE",1,1,1))
    one([change(2),nest("저장"),query(),change(9),nest("저장"),change(-1),nest("합침"),
         nest("복원"),query()],ledger(12,1),[account(12)],1)
    one([nest("저장"),change(5),nest("저장"),change(4),nest("복원"),nest("합침"),query()],
        ledger(15,1),[account(15)],1)
    # Two shared readers. A queued writer bars the later reader until commit.
    plans = [plan(1,[query(),query()],True),plan(2,[query()],True),
             plan(3,[change(-4),query(),change(1)]),plan(4,[query()],True),plan(5,[put(90)],False,ver())]
    events = [(i,"접수",0) for i in range(1,6)]+[
        (1,"시작",0),(2,"시작",0),(2,"확정",0),(1,"확정",0),(3,"시작",0),(3,"확정",1),
        (4,"시작",1),(4,"확정",1),(5,"시작",1),(5,"실패",1)]
    receipts = [receipt(2,0,1,[account(10)]),receipt(1,0,2,[account(10)]*2),
                receipt(3,1,3,[account(6)]),receipt(4,1,1,[account(7)]),
                receipt(5,1,1,problem=err("DATA_STALE"))]
    detail = report(ledger(7,1),receipts,events)
    run(plans,ok(detail))
    send("조회",[detail,"3"],opt(receipts[2]))
    send("조회",[detail,"999"],"없음")
    a,b = plan(1,[change(5)]),plan(2,[change(10)])
    submit,check,cancel,tick = signal("신청",1),signal("확인",1),signal("취소",1),signal("진행")
    run([a],ok(report(ledger(),[receipt(1,0,0,status="취소")],
                      [(1,"미접수",0),(1,"취소",0),(1,"취소",0)])),signals=[check,cancel,submit])
    run([a,b],ok(report(ledger(25,2),[receipt(1,1,1),receipt(2,2,1)],
        [(1,"접수",0),(1,"대기",0),(2,"접수",0),(1,"시작",0),(2,"대기",0),
         (1,"진행중",0),(1,"확정",1),(2,"시작",1),(2,"확정",2),(1,"확정",1),(1,"확정",1)])),
        signals=[submit,submit,signal("신청",2),tick,signal("확인",2),submit,tick,tick,tick,cancel,check])
    run([a,b],ok(report(ledger(15,1),[receipt(2,0,0,status="취소"),receipt(1,1,1)],
        [(1,"접수",0),(2,"접수",0),(1,"시작",0),(2,"취소",0),(1,"확정",1)])),
        signals=[submit,signal("신청",2),tick,signal("취소",2)])
    run([a],ok(report(ledger(),[receipt(1,0,1,status="취소")],
        [(1,"접수",0),(1,"시작",0),(1,"취소",0),(1,"취소",0)])),signals=[submit,tick,cancel,submit])


def batches(exe,image,full):
    sha = digest(image)
    queue = []
    counts = Counter()
    names = {"실행":"transact","제어":"dispatch","조회":"receipt"}

    def flush():
        if not queue: return
        args = []
        for op,values,_ in queue:
            args.extend(["--case",op])
            for v in values: args.extend(["--arg",v])
        result = json.loads(invoke(exe,"run-many",image,"--expect",sha,*args))
        assert result["imageSha256"]==sha
        for i,(actual,(op,vs,want)) in enumerate(zip(result["results"],queue,strict=True)):
            assert (actual["entry"],actual["args"])==(op,vs)
            assert actual["value"]==want,(op,vs,want,actual["value"])
            if i%2:
                prev = result["results"][i-1]
                assert (prev["type"],prev["state"])==(actual["type"],actual["state"])
        queue.clear()

    def send(op,vs,want):
        if sum(sum(map(len,a)) for _,a,_ in queue)+2*sum(map(len,vs))>17000: flush()
        for label in (op,names[op]): queue.append(("거래::"+label,vs,want))
        counts["scenarios"]+=1
        if len(queue)>=16: flush()

    cases(send)
    counts["contracts"]=counts["scenarios"]
    # The independent serial contract handles a write depending on the preceding write.
    choices = [-11,-10,-3,0,2,12] if full else [-10,2]
    for deltas in product(choices,repeat=3):
        amount,rev = 10,0
        events = [(i,"접수",0) for i in [1,2,3]]
        plans,receipts = [],[]
        for i,d in enumerate(deltas,1):
            plans.append(plan(i,[change(d),query()]))
            events.append((i,"시작",rev))
            if amount+d<0:
                receipts.append(receipt(i,rev,1,problem=err("CELL_RANGE",1,1,1)))
                events.append((i,"실패",rev))
            else:
                amount+=d
                rev+=1
                receipts.append(receipt(i,rev,2,[account(amount)]))
                events.append((i,"확정",rev))
        send("실행",[ledger(),seq(plans)],ok(report(ledger(amount,rev),receipts,events)))
        counts["serial"]+=1
    flush()
    return dict(counts)


def summary(rev,amounts,messages,status,numbers=None):
    if numbers is None: numbers = range(71,71+len(status))
    outcomes = [f"처리내역(거래번호: {i}, 상태: {literal(s)})" for i,s in zip(numbers,status,strict=True)]
    return (f"결산(자료판: {rev}, 잔액들: {seq(map(str,amounts))}, 알림번호들: {seq(map(str,messages))}, "
            f"처리결과: {seq(outcomes)})")


def transfer_oracle(first,second):
    # One connection. A debit, credit and outbox row must commit or roll back together.
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
        CREATE TABLE accounts(id INTEGER PRIMARY KEY, balance INTEGER NOT NULL CHECK(balance BETWEEN 0 AND 120));
        CREATE TABLE outbox(tx INTEGER PRIMARY KEY, amount INTEGER CHECK(amount>0));
        INSERT INTO accounts VALUES (1,100),(2,30),(3,0);
        """)
        status = []
        for target,n in [(2,first),(3,second)]:
            try:
                with db:
                    db.execute("UPDATE accounts SET balance=balance-? WHERE id=1",(n,))
                    db.execute("UPDATE accounts SET balance=balance+? WHERE id=?",(n,target))
                    db.execute("INSERT INTO outbox VALUES(?,?)",(target+69,n))
            except sqlite3.IntegrityError as exc:
                assert "CHECK" in str(exc)
                status.append("E_CELL_RANGE")
            else:
                status.append("확정")
        amounts = [r[0] for r in db.execute("SELECT balance FROM accounts ORDER BY id")]
        assert sum(amounts)==130
        messages = [r[0] for r in db.execute("SELECT tx FROM outbox ORDER BY tx")]
        assert messages==[i for i,s in enumerate(status,71) if s=="확정"]
        return ok(summary(1+len(messages),amounts,messages,status)),len(messages)


def example(exe,home,full):
    image = home/"이체.obc"
    invoke(exe,"build",APP,image,*LINK)
    invoke(exe,"run-many",image,"--expect",digest(image),"--case","주함수",error="E_BATCH_EFFECT")
    success = summary(2,[60,70,0],[71],["확정"])
    assert invoke(exe,"run",image)==invoke(exe,"run",APP,*LINK)==ok(success)
    for amount in [0,-1]:
        assert invoke(exe,"run",image,"한번","--arg",amount)==err("TRANSFER")
    assert invoke(exe,"run",image,"한번","--arg",95)==ok(summary(1,[100,30,0],[],["E_CELL_RANGE"]))
    assert invoke(exe,"run",image,"다시접수")==ok(summary(2,[60,70,0],[71],["E_ROW_DUPLICATE"]))
    assert invoke(exe,"run",image,"취소시점","--arg","참")==ok(success)
    assert invoke(exe,"run",image,"취소시점","--arg","거짓")==ok(summary(1,[100,30,0],[],["취소"]))

    # Eight separate ledgers fit the preparation cap only when they share
    # verified code. Vary both outcomes and balances, then reject a bad entry
    # after the same program has already been accepted.
    pairs = [(70,95),(91,25),(45,55),(1,1),(100,101),(90,10),(30,71),(10,90)]
    jobs = ["--build-memory","4MiB","--run-memory","2MiB","run-images","--slice-instructions",32]
    for a,b in pairs:
        jobs.extend(["--image",image,"경합","--arg",a,"--arg",b])
    rows = json.loads(invoke(exe,*jobs))["images"]
    for (a,b),row in zip(pairs,rows,strict=True):
        assert row["status"]=="returned" and row["value"]==transfer_oracle(a,b)[0],(a,b,row)
    invoke(exe,*jobs,"--image",image,"경합","--arg",10,error="E_ENTRY")

    def audit(name,*args):
        cmd = ["audit-tasks",image,"--events","--require-read",name]
        for a in args: cmd.extend(["--arg",a])
        events = [json.loads(x) for x in invoke(exe,*cmd).splitlines()]
        assert events[0]["artifactSha256"]==digest(image)
        result = events[-1]
        assert result["event"]=="result" and result["allTicketErrorsRead"] and not result["unread"]
        return result, [e["event"] for e in events]

    counts = Counter()
    amounts = (1,10,30,45,70,90,91,100,101) if full else (30,70,95)
    for a,b in product(amounts,repeat=2):
        want,committed = transfer_oracle(a,b)
        actual,events = audit("경합",a,b)
        assert actual["value"]==want,(a,b,want,actual)
        assert actual["peak"]==actual["started"]==actual["distinctRead"]==2
        assert events[:events.index("read")].count("admit")==2
        counts["sqlPairs"]+=1
        counts["commits"]+=committed
        counts["rollbacks"]+=2-committed

    both = summary(3,[30,70,30],[71,72],["확정","확정"])
    second = summary(2,[70,30,30],[72],["취소","확정"])
    first = summary(2,[60,70,0],[71],["확정","취소"])
    neither = summary(1,[100,30,0],[],["취소","취소"])
    streams = [([1,2,0],both,None,True),
               ([1,2,3,4,0],second,None,True),
               ([1,2,3,3,3,4,0],second,None,True),
               ([1,2,3,3,3,3,4,0],both,None,True),
               ([1,2,3,5,0],summary(2,[60,70,0],[71],["취소","확정"],[72,71]),None,True),
               ([1,2,3,3,3,3,3],first,"closed",True),
               ([1,2,3],neither,"closed",True),
               ([1,2,3,9,0],neither,"E_TX_CONTROL",False),
               ([1,2,3,3,3,3,3,9,0],first,"E_TX_CONTROL",False),
               ([1,1,3,1,3,3,3,1,0],success,None,True)]
    for codes,expected,reason,all_sent in streams:
        actual,_ = audit("실시간",literal(codes))
        stopped = opt(literal(reason) if reason else None)
        want = ok(f"통신결과(장부요약: {expected}, `중단사유`: {stopped}, 송신완료: {'참' if all_sent else '거짓'})")
        assert actual["value"]==want and actual["channelParks"]>0,(codes,want,actual)
        assert actual["distinctRead"]==actual["started"]==1
        counts["channelCases"]+=1
    return dict(counts)


def packages(exe,home,full):
    # Each package only adds nodes. The public row API still uses its previous IDs.
    old = json.loads(BASE.read_bytes())
    stable = []
    for library,pin in [(PURE,PIN),(LIVE,LOCK)]:
        package = json.loads(library.read_bytes())
        assert old["packageId"]==package["packageId"] and old["revision"]!=package["revision"]
        assert set(old["roots"])<set(package["roots"])
        nodes = {node["id"]:node for node in package["nodes"]}
        assert all(nodes[node["id"]]==node for node in old["nodes"])
        imports = [dict(alias=n,module=n,packageId=package["packageId"],revision=package["revision"])
                   for n in ("거래","행관리")]
        assert json.loads(pin.read_bytes())==dict(formatVersion=1,imports=imports)
        stable.append(len(old["nodes"]))
        old = package

    base = home/"행.omni"
    invoke(exe,"unpack",BASE,base,"--lang","ko","--compact")
    styles = list(product(("ko","en","both"),("compact","explicit"))) if full else [("both","compact")]
    for library,sources in [(PURE,[SRC]),(LIVE,[SRC,CHANNEL])]:
        fresh = home/library.name
        invoke(exe,"pack",fresh,base,*sources)
        assert structure(fresh)==structure(library)
        for lang,style in styles:
            doc = home/f"{library.stem}-{lang}-{style}.omni"
            back = doc.with_suffix(".ons")
            invoke(exe,"unpack",library,doc,"--lang",lang,"--"+style)
            invoke(exe,"pack",back,doc)
            assert back.read_bytes()==library.read_bytes()
    invoke(exe,"run",APP,"--lock",LOCK,"--library",PURE,error="E_REVISION")
    invoke(exe,"run",APP,"--lock",PIN,"--library",LIVE,error="E_REVISION")
    return dict(nodeCounts=stable+[len(old["nodes"])],roundTrips=2*len(styles),wrongLocksRefused=2)


def check(exe,full=False):
    if not __debug__: raise ValueError("Assertions required")
    exe = Path(exe).resolve(strict=True)
    sources = (SRC,CHANNEL,BASE,PURE,LIVE,APP,PIN,LOCK,BASE_LINK[1])
    hashes = {p.name:digest(p) for p in sources}
    with TemporaryDirectory(prefix="거래 실행 검사 ") as tmp:
        home = Path(tmp)
        links = packages(exe,home,full)
        app = example(exe,home,full)
        number_cases(exe,home,SRC)
        source_image = home/"원문.obc"
        invoke(exe,"build",SRC,source_image,*BASE_LINK)
        counts = batches(exe,source_image,full)
        if full:
            image = home/"패키지.obc"
            invoke(exe,"build",PURE,image)
            assert batches(exe,image,full)==counts
        assert hashes=={p.name:digest(p) for p in sources}
    return dict(compiler=digest(exe),sources=hashes,links=links,app=app,
                batch=counts,imagesCompared=2 if full else 1)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description="이체, 읽기와 쓰기 순서, 취소, 복원과 중복 접수를 대조합니다.")
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/first/omnis.exe")
    parser.add_argument("--full",action="store_true")
    parser.add_argument("--record",type=Path)
    args = parser.parse_args()
    if args.record and not args.full: parser.error("--record requires --full")
    data = check(args.exe,args.full)
    data["tests"] = {name:digest(ROOT/"tests"/name)
                     for name in ("check_transactions.py","check_rows.py","check_relations.py")}
    message = json.dumps(data,ensure_ascii=False,indent=2)
    if args.record:
        with args.record.open("x",encoding="utf8",newline="\n") as report:
            print(message,file=report)
    print(message)
