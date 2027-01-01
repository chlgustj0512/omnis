"""Safety checks on production packets plus real, independent loopback groups."""
import argparse
import json
import os
from pathlib import Path
from random import Random
from subprocess import run
from tempfile import TemporaryDirectory

from check_storage import ROOT, command, digest
from check_refactor import Suite
from replica_cluster import Cluster, Lab, select


def layout(d, p):
    exe = d/"omnis-replica.exe"
    config = p/"복제.omcluster"
    peers = [f"127.0.0.1:{5100+i}" for i in range(3)]
    for args, code in ((peers[:2], "E_MEMBERS"), ([*peers[:2], peers[0]], "E_DUPLICATE_PEER"),
                       ([*peers[:2], "127.0.0.1:0"], "E_ADDRESS")):
        assert json.loads(command([exe, "config", config, *args], rc=2).stderr)["error"] == code
        assert not config.exists()
    command([exe, "config", config, *peers])
    original = digest(config)
    command([exe, "config", config, *peers], rc=2)
    assert digest(config) == original
    with Lab(d, p/"격리") as g, Lab(d, p/"외부") as other:
        args = g.args(2)
        assert json.loads(command(args, rc=2).stderr)["error"] == "E_BUSY"
        command([exe, *args[1:]], rc=2)  # no test command in production
        g.crash(2)
        assert json.loads(command([*args[:-1], config], rc=2).stderr)["error"] == "E_DEPLOYMENT"
        g.start(2)
        f = select(g.call(1, "elect"), 2)
        assert other.deliver(f) == []
        assert g.call(3, "deliver "+f["packet"]) == []
        for i in (0, 40, -1):
            data = bytearray.fromhex(f["packet"])
            data[i] ^= 1
            assert g.call(2, "deliver "+data.hex()) == []
        assert g.one(2)["term"] == other.one(2)["term"] == 0
        assert g.deliver(f)
        g.restart(2)
        vote = g.deliver(select(g.call(3, "elect"), 2))
        assert g.one(2)["vote"] == 1
        assert not g.deliver(select(vote, 3)) and g.one(3)["role"] == "candidate"


def boundary(d, p):
    with Lab(d, p/"경계") as g:
        g.begin(1)
        for req in ("write 0 k 0 00", "write 1 k -1 00", "write 3 k 0 0", "write 4 k * xyz",
                    "write 1 k 0 00 extra", "write 5 k * "+"aa"*901, "read "+"가"*22,
                    "receipt 18446744073709551616", "read k\0x", "read "+"a"*3000):
            assert g.one(1, req)["error"] == "E_ARGUMENT"
        assert g.one(2, "write 1 k 0 00")["error"] == "E_NOT_LEADER"
        assert g.one(3, "read k")["error"] == "E_NOT_LEADER"
        assert not g.finish(1, "read k")["found"]
        assert not g.finish(1, "receipt 9")["found"]
        empty = "write 11 k 0 -"
        assert not g.finish(1, empty)["replayed"]
        value = g.finish(1, "read k")
        assert value["found"] and value["hex"] == "" and value["strong"]
        assert g.finish(1, "write 12 k 0 01")["error"] == "E_STALE"
        assert g.finish(1, "write 12 k 2 01")["index"] == 3
        for req in ("write 11 k 0 01", "write 11 q 0 -", "write 11 k * -"):
            assert g.finish(1, req)["error"] == "E_REUSED_ID"
        assert g.finish(1, empty)["replayed"] and g.finish(1, "read k")["hex"] == "01"
        key = "가"*21
        huge = "write 18446744073709551615 "+key+" * "+"ab"*900
        assert g.finish(1, huge)["index"] == 4
        for i in g.db:
            g.restart(i)
        g.begin(3)
        assert g.finish(3, huge)["replayed"]
        r = g.finish(3, "receipt 18446744073709551615")
        assert r["keyHex"] == key.encode().hex() and r["hex"] == "ab"*900 and r["expected"] == "*"
        g.prefix([0, 11, 12, 2**64-1, 0])


def majority(d, p):
    with Lab(d, p/"다섯", 5) as g:
        votes = g.call(1, "elect")
        yes = select(g.deliver(select(votes, 2)), 1)
        for _ in range(4):
            assert not g.deliver(yes)
        assert g.one(1)["role"] == "candidate"
        start = g.deliver(select(g.deliver(select(votes, 3)), 1))
        assert not g.drain(start, {1, 2})
        assert g.one(1)["committed"] == 0
        assert not g.drain(g.call(1, "pulse"))
        assert g.one(1)["committed"] == 1
        req = g.call(1, "read a")
        acks = [select(g.deliver(select(req, i)), 1) for i in (2, 3, 4, 5)]
        for _ in range(4):
            assert not g.deliver(acks[0])
        assert g.one(1)["pending"] and not g.deliver(acks[1])[0]["found"]
        g.call(1, "read a")
        for ack in acks:
            assert not g.deliver(ack)
        assert g.one(1)["pending"]
        assert g.call(1, "expire")[0]["error"] == "E_NO_QUORUM"
        assert not g.drain(g.call(1, "write 7 a 0 ff"), {1, 2})
        assert g.call(1, "expire")[0]["error"] == "E_NO_QUORUM"
        assert g.one(1)["last"] == 1
        # The same peer can acknowledge a write many times, but only count once.
        pre = g.call(1, "write 7 a 0 ff")
        assert not g.deliver(select(g.deliver(select(pre, 2)), 1))
        entries = g.deliver(select(g.deliver(select(pre, 3)), 1))
        ack = select(g.deliver(select(entries, 2)), 1)
        for _ in range(4):
            assert not g.deliver(ack)
        assert g.one(1)["committed"] == 1
        assert g.call(1, "expire")[0]["error"] == "E_UNKNOWN"
        assert g.begin(3, {3, 4, 5}) == 2
        assert not g.finish(3, "receipt 7", {3, 4, 5})["found"]
        assert g.finish(3, "write 8 a 0 bb", {3, 4, 5})["index"] == 3
        assert g.one(1, "stale a")["strong"] is False
        pulse = g.call(3, "pulse")
        nack = select(g.deliver(select(pulse, 1)), 3)
        stale = g.one(1, "stale a")
        assert stale["lagAtLeast"] > 0 and not stale["found"]
        assert not g.drain([nack, *pulse])
        assert not g.deliver(nack) and not g.deliver(ack)
        assert not g.drain(g.call(3, "pulse"))
        g.prefix([0, 0, 8])


def lost(d, p):
    with Lab(d, p/"유실") as g:
        g.begin(1)
        text = "write 71 order 0 abcd"
        probes = g.call(1, text)
        proposals = g.deliver(select(g.deliver(select(probes, 2)), 1))
        ack = select(g.deliver(select(proposals, 2)), 1)
        assert g.call(1, "expire")[0]["error"] == "E_UNKNOWN"
        g.crash(1)
        # Candidate 3 is too far behind to win. Candidate 2 must first
        # replicate the previous term's entry and then its own barrier.
        assert not g.drain(g.call(3, "elect"), {2, 3})
        assert g.one(3)["role"] == "candidate"
        votes = g.call(2, "elect")
        barrier = g.deliver(select(g.deliver(select(votes, 3)), 2))
        rejection = select(g.deliver(select(barrier, 3)), 2)
        catchup = g.deliver(rejection)
        old_ack = select(g.deliver(select(catchup, 3)), 2)
        new_entry = g.deliver(old_ack)
        assert g.one(2)["committed"] == 1 and g.one(3)["last"] == 2
        assert not g.drain(new_entry, {2, 3})
        assert g.one(2)["committed"] == 3
        g.start(1)
        assert not g.deliver(ack)
        assert g.finish(2, text)["replayed"]
        assert not g.drain(g.call(2, "pulse"))
        g.prefix([0, 71, 0])


def crashes(d, p):
    # The two votes are from different candidates in the same term.
    # A crash must not expose an acknowledgement before the write completes.
    with Lab(d, p/"중단") as g:
        e = select(g.call(1, "elect"), 2)
        f = select(g.call(3, "elect"), 2)
        g.crash(2)
        base = g.db[2].read_bytes()
        actions = [(i, "stop") for i in range(1, 12)]
        actions += [(i, "cut2048") for i in (2, 4, 6, 8, 10)]
        actions += [(2, "space"), (5, "flush")]
        # First save records term and clears vote. Second grants the vote.
        for shift in (0, 11):
            for pos, action in actions:
                g.db[2].write_bytes(base)
                env = {k: v for k, v in os.environ.items() if not k.startswith("OMNIS_STORE_")}
                env["OMNIS_STORE_FAULT"] = f"{pos+shift}:{action}"
                proc = run(g.args(2), env=env, input=("deliver "+e["packet"]+"\n").encode(),
                           capture_output=True, timeout=15)
                assert not proc.stdout and proc.returncode == (2 if action in ("space", "flush") else 73)
                g.start(2)
                s = g.one(2)
                assert s["vote"] in (0, 1) and s["committed"] == s["last"] == 0
                if shift == 11 and pos >= 5:
                    assert s["vote"] == 1
                if shift == 0 or pos < 4 or pos == 4 and action == "cut2048":
                    assert s["vote"] == 0
                g.deliver(f)
                assert g.one(2)["vote"] == (s["vote"] or 3)
                g.crash(2)
        return 2*len(actions)


def schedules(d, p):
    # Independent oracle across shuffled, dropped, delayed and duplicated messages.
    rnd = Random(791)
    with Lab(d, p/"섞기") as g:
        known, winners, pending, recorded = [], {}, [], {}
        def audit():
            for node in g.db:
                s = g.one(node)
                log = g.one(node, "log")["log"]
                assert len(log) == s["last"] >= s["committed"]
                if s["role"] == "leader":
                    assert winners.setdefault(s["term"], node) == node
                prefix = log[:s["committed"]]
                n = min(len(prefix), len(known))
                assert prefix[:n] == known[:n]
                known.extend(prefix[len(known):])
                ids = [int(x[1]) for x in prefix if x[1] != "0"]
                assert len(set(ids)) == len(ids)
            for j, req in recorded.items():
                assert int(known[j-1][1]) == req
        for turn in range(1, 81):
            i = rnd.choice(list(g.db))
            if turn % 11 == 0:
                g.restart(i)
            states = [g.one(n) for n in g.db]
            leaders = [s for s in states if s["role"] == "leader"]
            if not leaders or turn % 5 == 0:
                if g.one(i)["role"] != "leader":
                    pending += g.call(i, "elect")
            else:
                leader = max(leaders, key=lambda s: s["term"])
                i = leader["node"]
                pending += g.call(i, "expire" if leader["pending"] else f"write {turn} k * {turn:02x}")
            for _ in range(32):
                if not pending:
                    break
                m = pending.pop(rnd.randrange(len(pending)))
                if "packet" not in m:
                    if m["ok"]:
                        assert recorded.setdefault(m["index"], int(m["request"])) == int(m["request"])
                    continue
                if rnd.randrange(10) == 0:
                    continue
                if rnd.randrange(12) == 0:
                    pending.append(m)
                pending += g.deliver(m)
            audit()
        # Re-elect the most up-to-date survivor and require full convergence.
        for i in g.db:
            g.restart(i)
        for _ in range(8):
            i = max(g.db, key=lambda n: [(x[0], j) for j, x in enumerate(g.one(n, "log")["log"])][::-1][:1])
            g.drain(g.call(i, "elect"))
            if g.one(i)["role"] == "leader":
                break
        assert g.one(i)["role"] == "leader"
        g.drain(g.call(i, "pulse"))
        audit()
        assert len(winners) > 2 and len(recorded) > 2
        g.prefix([int(x[1]) for x in known])
        return dict(rounds=80, leaders=len(winners), acknowledged=len(recorded), committed=len(known))


def loopback(d, p):
    with Cluster(d, p/"실제통신") as g:
        g.leader = g.elect_live()
        text = "write 300 청구 0 010203"
        first = g.live(text)
        g.restored("청구", first["index"])
        old = g.leader
        g.crash(old)
        g.leader = g.elect_live()
        assert g.live(text)["replayed"]
        last = g.live(f'write 301 청구 {first["index"]} ff')
        assert g.live("read 청구")["hex"] == "ff"
        g.start(old)
        g.leader = g.elect_live()
        g.restored("청구", last["index"])
        for i in g.db:
            if i != g.leader:
                g.crash(i)
        for query in ("write 302 청구 * 22", "read 청구"):
            assert g.call(g.leader, query)["error"] == "E_NO_QUORUM"
        assert g.live("stale 청구")["hex"] == "ff"
        for i in g.db:
            if i != g.leader:
                g.start(i)
        g.leader = g.elect_live()
        assert not g.live("receipt 302")["found"] and g.live("read 청구")["hex"] == "ff"


def save(group, request, key, prev, value):
    assert value.startswith("성공("), value
    payload = value.encode().hex()
    text = f"write {request} {key} {prev} {payload}"
    result = group.call(group.leader, text)
    if result["ok"]:
        return result

    # A higher term can interrupt a proposed write. Ordinary timeouts,
    # unexpected errors and a second interruption still fail the test.
    assert result["error"] == "E_UNKNOWN" and result["leader"] == 0, (text, result)
    print("주문·재고 지도자 교체 · 쓰기 결과 재확인", request, result)
    group.leader = group.elect_live()

    def confirm():
        row = group.live(f"receipt {request}")
        assert row["strong"] and row["term"] >= result["term"], row
        if row["found"]:
            assert row["request"] == str(request) and row["keyHex"] == key.encode().hex(), row
            assert row["expected"] == str(prev) and row["hex"] == payload, row
        return row

    prior = confirm()
    saved = group.live(text)
    assert saved["request"] == str(request) and saved["replayed"] == prior["found"], (prior, saved)
    receipt = prior if prior["found"] else confirm()
    assert receipt["found"] and receipt["index"] == saved["index"], (receipt, saved)
    return saved


def scenario(d, p, exe, program):
    # Omnis computes the values. The harness provides the pipes between two
    # stores and intentionally loses responses. A reservation and the decision
    # about it are ONE change of stock. A receipt is the durable dedup record.
    def app(name, *args):
        argv = [exe, "run", program, name]
        for arg in args:
            argv.extend(["--arg", arg])
        return command(argv).stdout.decode().strip()

    def restore(group, query, key):
        row = group.live(query)
        assert row["strong"] and row["found"] and row["keyHex"] == key.encode().hex()
        return row["index"], bytes.fromhex(row["hex"]).decode()

    def restart_all(group):
        for i in group.db:
            group.crash(i)
        for i in group.db:
            group.start(i)
        group.leader = group.elect_live()

    history = []
    assert app("신청", 1, 101, 1, 100) == '실패("E_ORDER")'
    with Cluster(d, p/"주문") as orders, Cluster(d, p/"재고") as stock:
        orders.leader = orders.elect_live()
        stock.leader = stock.elect_live()
        version, count = 0, 3
        for n, qty in ((71, 2), (72, 4)):
            key, rid = f"order/{n}", n*10
            pending = app("신청", n, 30, qty, 100)
            assert '잔액: 70, 상태: "대기", 보낼함: 있음(' in pending
            save(orders, rid, key, 0, pending)
            # No in-memory dispatch queue survives this boundary.
            if n == 71:
                restart_all(orders)
            order_ver, origin = restore(orders, "read "+key, key)
            assert origin == pending
            outgoing = app("발송", origin)
            reply = app("예약", outgoing, count)
            assert app("반영", origin[3:-1], '실패("E_TRANSPORT")') == '실패("E_TRANSPORT")'
            assert app("반영", origin[3:-1], reply.replace(f"번호: {n}", "번호: 99")) == '실패("E_MISMATCH")'
            assert app("반영", origin[3:-1], reply.replace(f"수량: {qty}", "수량: 9")) == '실패("E_MISMATCH")'
            assert restore(orders, "read "+key, key) == (order_ver, pending)
            save(stock, rid+1, "item", version, reply)  # response lost
            assert save(stock, rid+1, "item", version, reply)["replayed"]
            if n == 71:
                restart_all(stock)
            receipt_ver, restored = restore(stock, f"receipt {rid+1}", "item")
            assert restored == reply and restore(stock, "read item", "item") == (receipt_ver, reply)
            assert "남은수: 1" in restored
            version, count = receipt_ver, 1
            answer = app("반영", origin[3:-1], restored)
            assert "보낼함: 없음" in answer
            decision = save(orders, rid+2, key, order_ver, answer)
            assert app("발송", answer) == '실패("E_EMPTY")'
            assert app("반영", answer[3:-1], restored) == '실패("E_EMPTY")'
            assert orders.call(orders.leader, f"write {rid+8} {key} {order_ver} 00")["error"] == "E_STALE"
            history += [pending, outgoing, restored, answer]
            if n == 71:
                assert "승인: 참" in restored and '잔액: 70, 상태: "확정"' in answer
                assert app("보상", answer, "참") == '실패("E_STATE")'
                continue
            assert "승인: 거짓" in restored and '상태: "환불대기"' in answer
            fail = app("보상", answer, "거짓")
            assert '잔액: 70, 상태: "환불실패"' in fail
            save(orders, rid+3, key, decision["index"], fail)
            restart_all(orders)
            prior, retry = restore(orders, "read "+key, key)
            assert retry == fail
            paid = app("보상", retry, "참")
            assert '잔액: 100, 상태: "환불완료"' in paid
            save(orders, rid+4, key, prior, paid)
            assert save(orders, rid+4, key, prior, paid)["replayed"]
            assert app("보상", paid, "참") == '실패("E_STATE")'
            assert restore(orders, "read "+key, key)[1] == paid
            assert restore(stock, "receipt 711", "item")[1] == history[2]
            history += [fail, paid]
    return history


def workflow(d, p, exe):
    app = ROOT/"examples/data/주문보상.omni"
    dest, report = Suite(p, exe).edit("변경본", app, "extract", "신청", "나머지", "잔액계산",
                                     "--then", "bundle", "신청", "신청양식", "--case", "주함수",
                                     "--case", "사례", 1, 3, "--case", "사례", 4, 3, "--case", "사례", 0, 3)
    assert report["steps"][1]["change"]["calls"] == 1
    candidate = p/"사본.obc"
    command([exe, "build", dest/app.name, candidate])
    first, second = p/"원본실행", p/"사본실행"
    first.mkdir()
    second.mkdir()
    before = scenario(d, first, exe, d/"주문보상.obc")
    after = scenario(d, second, exe, candidate)
    assert before == after
    return dict(steps=2, entryCases=len(report["results"]), matchedStatesAndMessages=len(before),
                cases=["확정", "재고 부족과 환불 실패 후 재개"], groups=2, membersEach=3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    parser.add_argument("--bin", type=Path, default=ROOT/"build/replica")
    parser.add_argument("--record", type=Path)
    a = parser.parse_args()
    exe, d = a.exe.absolute(), a.bin.absolute()
    files = [ROOT/"build-replica.ps1", ROOT/"examples/data/주문보상.omni",
             ROOT/"tests/check_replica.py", ROOT/"tests/replica_cluster.py",
             *sorted((ROOT/"src/replication").glob("*.h")), ROOT/"src/replication/replica.c",
             *(ROOT/"src/storage"/(name+".h") for name in ("base", "file", "tree", "journal"))]
    report = dict(executable=digest(exe), sources={f.relative_to(ROOT).as_posix(): digest(f) for f in files},
                  binaries={f: digest(d/f) for f in ("omnis-replica.exe", "omnis-replica-test.exe", "주문보상.obc")})
    record = ROOT/"docs/implementation/REPLICATION-CHECK.json"
    with TemporaryDirectory(prefix="옴니스 복제 ") as folder:
        p = Path(folder)
        layout(d, p)
        boundary(d, p)
        majority(d, p)
        lost(d, p)
        report["durabilityFaults"] = crashes(d, p)
        report["schedule"] = schedules(d, p)
        print("복제 모형 검사 통과 · 3대와 5대, 저장 장애 36건, 메시지 순서를 섞은 80단계")
        loopback(d, p)
        report["workflow"] = workflow(d, p, exe)
    if a.record:
        with a.record.open("x", encoding="utf8", newline="\n") as file:
            file.write(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    else:
        assert report == json.loads(record.read_bytes()), report
    print("복제 검사 통과 · 로컬 통신, 지도자 교체와 복귀, 주문·재고 변경 전후 상태와 메시지 10쌍")


if __name__ == "__main__":
    main()
