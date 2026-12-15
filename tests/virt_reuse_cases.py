"""Language-level lifetime checks for the single-hart virt target."""
from test_channels import RX, TX, choose, fn, match


def all_live():
    # Every local must still be usable after allocation number 65 failed.
    live = [f"const item{k} value:propagate(channel.open<boolean>())" for k in range(64)]
    uses = [f"set target:closed0 value:propagate(channel.close(item{k}))" for k in range(64)]
    attempt = fn(1, "attempt", [], "result<boolean,channel.error>", [
        *live, "var closed0 type:boolean value:false",
        match("channel.open<boolean>()",
              [*uses, 'return ok(channel.error_code(e) = "no_space")'], ["return ok(false)"])])
    # After the large frame returns, a fresh request can succeed again.
    return attempt + fn(2, "main", [], "result<boolean,channel.error>", [
        "const refused value:propagate(attempt())",
        "const fresh value:propagate(channel.open<boolean>())",
        "const closed0 value:propagate(channel.close(fresh))",
        "return ok(refused and closed0)"])


def churn(count):
    return fn(1, "churn", [], "result<boolean,channel.error>", [
        f"loop mode:times count:{count}\n@-1 const tmp0 value:propagate(channel.direct<unsigned<8>>())",
        "return ok(true)"])


def parked(mode):
    return churn(500) + fn(2, "worker", [("tx", TX)], "result<boolean,channel.error>", [
        "return channel.send(tx,unsigned<8>.of(37))"]) + fn(3, "main", [], "result<unsigned<8>,channel.error>", [
        f"const rx value:propagate(channel.{mode}<unsigned<8>>())",
        match("task.start(worker(tx:channel.sender(rx)))", ["return ok(unsigned<8>.of(0))"],
              ["const wait0 value:propagate(churn())", "return channel.receive(rx)"])])


def retain_local():
    # The only reference to inner is in the sleeping child's stack.
    worker = fn(2, "worker", [("tx", TX), ("resume0", RX)], "result<boolean,channel.error>", [
        "const inner value:propagate(channel.open<unsigned<8>>())",
        "const ready0 value:propagate(channel.arm(inner))",
        "const saved value:propagate(channel.send(channel.sender(inner),unsigned<8>.of(23)))",
        "const closed0 value:propagate(channel.close(inner))",
        "const signal0 value:propagate(channel.send(tx,unsigned<8>.of(1)))",
        "const again value:propagate(channel.receive(resume0))",
        "return channel.send(tx,propagate(channel.recover(inner)))"])
    control = fn(3, "main", [], "result<unsigned<8>,channel.error>", [
        "const rx value:propagate(channel.direct<unsigned<8>>())",
        "const resume0 value:propagate(channel.direct<unsigned<8>>())",
        match("task.start(worker(tx:channel.sender(rx),resume0:resume0))",
              ["return ok(unsigned<8>.of(0))"],
              ["const notice value:propagate(channel.receive(rx))",
               "const recycled value:propagate(churn())",
               "const resume1 value:propagate(channel.send(channel.sender(resume0),notice))",
               "return channel.receive(rx)"])])
    return churn(500) + worker + control


def old_owner():
    # Fill the 15 child slots in order. The inspector reuses the first
    # worker's address. It gets the same endpoint, never the old ownership.
    worker = fn(1, "worker", [("tx", TX)], "result<boolean,channel.error>", [
        "return channel.send(tx,unsigned<8>.of(12))"])

    def reply(code):
        return f"return channel.send(reply,unsigned<8>.of({code}))"

    inspector = fn(2, "inspector", [("oldtx", TX), ("reply", TX)], "result<boolean,channel.error>", [
        match("channel.close(oldtx)", [choose('channel.error_code(e) = "wrong_owner"', reply(67), reply(1))],
              [reply(0)])])
    round0 = fn(3, "round0", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.direct<unsigned<8>>())",
        match("task.start(worker(tx:channel.sender(rx)))", ["return ok(false)"],
              ["const ignored value:propagate(channel.receive(rx))", "return ok(true)"])])
    main = fn(4, "main", [], "result<unsigned<8>,channel.error>", [
        "const oldrx value:propagate(channel.direct<unsigned<8>>())",
        "const oldtx value:channel.sender(oldrx)",
        match("task.start(worker(tx:oldtx))", ["return ok(unsigned<8>.of(99))"],
              ["const first value:propagate(channel.receive(oldrx))",
               "loop mode:times count:14\n@-1 const ignored value:propagate(round0())",
               "const rx value:propagate(channel.open<unsigned<8>>())",
               match("task.start(inspector(oldtx:oldtx,reply:channel.sender(rx)))",
                     ["return ok(unsigned<8>.of(98))"], ["return channel.receive(rx)"], err="e2", ok="ticket")])])
    return worker + inspector + round0 + main


def interleaved():
    # The first root holds a closed, full cell during a long calculation.
    # The other root creates allocation pressure during timer interrupts.
    return churn(500) + fn(2, "keeper", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.open<boolean>())",
        "const tx value:channel.sender(rx)",
        "const ready0 value:propagate(channel.arm(rx))",
        "const saved value:propagate(channel.send(tx,false))",
        "const closed0 value:propagate(channel.close(tx))",
        "var x type:integer value:0", "loop mode:times count:18000\n@-1 set target:x value:x+1",
        "return channel.recover(rx)"])


def during_recovery(info, events):
    sites = {s["pc"]: s["operation"] for s in info["channels"]["sites"]}
    calls = [None if irq else sites.get(pc, "return") for irq, _, pc in events]
    during = calls[calls.index("close")+1:calls.index("recover")]
    assert None in during and during.count("direct") >= 64


def check_reuse(check, ok, source):
    body = source.read_text(encoding="utf8")
    roots = ("주함수",)
    # The physical limits stay at 16 task slots and 64 cells. Counts include
    # every successful allocation, not just the high-water marks.
    check(source, "성공(62570)", ok(8, 62570), roots, counters=(256, 257, 0, 256, 256))
    check(body.replace("직접열기", "열기"), "성공(62570)", ok(8, 62570), roots*4, us=100,
          counters=(1024, 1028, 1024, 0, 1024))
    check(all_live(), "성공(거짓)", ok(1, 1), counters=(65, 1, 0, 0, 0))
    check(old_owner(), "성공(67)", ok(9, 67), counters=(16, 17, 1, 15, 16))
    check(parked("open"), "성공(37)", ok(9, 37), counters=(501, 2, 1, 0, 1))
    check(parked("direct"), "성공(37)", ok(9, 37), counters=(501, 2, 0, 1, 1))
    check(retain_local(), "성공(23)", ok(9, 23), ("main",)*4, counters=(2012, 8, 4, 12, 16))
    check(interleaved(), None, [ok(1, 0), ok(1, 1)], ("keeper", "churn"), us=100,
          counters=(501, 2, 1, 0, 1), witness=during_recovery)
