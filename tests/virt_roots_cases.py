"""Check channel roots at allocation pressure, including hidden expression values."""
import struct

from test_channels import RX, choose, fn, match
from virt_reuse_cases import churn

RESULT = "result<boolean,channel.error>"
OPEN = "channel.open<unsigned<8>>()"


def unused(close):
    lines = ["var done0 type:boolean value:false"]
    for i in range(64):
        lines.append(f"const item{i} value:propagate({OPEN})")
        if close:
            lines.append(f"set target:done0 value:propagate(channel.close(item{i}))")
    return fn(1, "main", [], RESULT, [*lines, f"return channel.close(propagate({OPEN}))"])


def collision():
    # The first 64 tokens use serial i and slot i. These equally valued
    # numbers are live in an outer frame, never endpoints or grants.
    values = [f"unsigned<64>.of({(1 << 62) + i*65})" for i in range(64)]
    numbers = [f"const number{i} value:{v}" for i, v in enumerate(values)]
    check = [f"set target:valid0 value:valid0 and (number{i} = {v})" for i, v in enumerate(values)]
    return churn(65) + fn(2, "nested", [], RESULT, ["return churn()"]) + fn(3, "main", [], RESULT, [
        *numbers, "var valid0 type:boolean value:propagate(nested())", *check, "return ok(valid0)"])


def one_free(missing=63):
    # A stale copy of the one unused endpoint would block allocation.
    # Check all 63 close results as well as the newly issued endpoint.
    assert 0 <= missing < 64
    live = [f"const item{i} value:propagate({OPEN})" for i in range(64)]
    uses = [f"set target:valid0 value:propagate(channel.close(item{i})) and valid0"
            for i in range(64) if i != missing]
    return fn(1, "main", [], RESULT, [
        *live, f"const fresh value:propagate({OPEN})", "var valid0 type:boolean value:true",
        *uses, "return ok(propagate(channel.close(fresh)) and valid0)"])


def arguments(depth, nested):
    # The endpoint is the only copy of the first evaluated channel.
    # It waits in a register or a spill slot while the next input allocates.
    padding = [(f"p{k}", "boolean") for k in range(depth)]
    params = ", ".join([f"{p}:false" for p, _ in padding] + [f"item0:propagate({OPEN})"])
    if nested:
        tail = ("done0", "boolean")
        expr = "propagate(churn())"
        prelude = []
    else:
        tail = ("other0", RX)
        expr = f"propagate({OPEN})"
        prelude = ["const fill0 value:propagate(churn())"]
    return churn(63 if not nested else 70) + fn(2, "take0", [*padding, ("item0", RX), tail], RESULT, [
        "return channel.close(item0)"]) + fn(3, "main", [], RESULT, [
        *prelude, f"return take0({params}, {tail[0]}:{expr})"])


def loop_edge():
    # The second iteration uses rx. Looking only past this iteration would
    # release it at the allocation in the first pass.
    return churn(65) + fn(2, "main", [], RESULT, [
        f"const rx value:propagate({OPEN})", "var first0 type:boolean value:true",
        "loop mode:times count:2\n@-1 " +
        choose("first0", "set target:first0 value:false", "return channel.close(rx)").replace("@", "@-1") +
        "\n@-2 const done0 value:propagate(churn())", "return ok(false)"])


def held_result():
    # The wrapper handles both outcomes locally, so it cannot leave saved
    # unhandled by propagating a second error.
    return churn(65) + fn(2, "fill0", [], "boolean", [
        match("churn()", ["return false"], ["return v"])]) + fn(3, "main", [], RESULT, [
        f"const saved value:{OPEN}", "const more0 value:fill0()",
        "const rx value:propagate(saved)", "return channel.close(rx)"])


def recursive():
    # The same return PC occurs repeatedly. Each frame has its own endpoint.
    step = fn(2, "step0", [("n", "integer")], RESULT, [
        f"const rx value:propagate({OPEN})",
        choose("n > 0", "const down0 value:propagate(step0(n:n-1))",
               "const done0 value:propagate(churn())"),
        "return channel.close(rx)"])
    return churn(65) + step + fn(3, "main", [], RESULT, ["return step0(n:31)"])


def check_table(data, info, image_origin):
    # Decode independently of the compiler's record builder. Every ECALL,
    # its reply, and every JAL to x1 in the user image must be represented.
    table = info["channels"]["rootMap"]
    base, count = table["base"], table["entries"]
    limit = base + table["bytes"]
    assert info["ranges"][0]["start"] <= base < base+16*count <= limit <= info["userBase"]
    assert (base | limit) & 3 == 0
    expected = set()
    for pc in range(info["userBase"], info["userEnd"], 4):
        word, = struct.unpack_from("<I", data, pc-image_origin)
        if word & 0xfff == 0xef:
            expected.add((pc+4) | 1)
    ops = {s["pc"]: s["operation"] for s in info["channels"]["sites"]}
    for pc in ops:
        expected.update((pc, pc+4))
    rows = {}
    cursor = base+16*count
    for i in range(count):
        key, regs, frame, length, ptr = struct.unpack_from("<IIHHI", data, base-image_origin+16*i)
        assert 16 <= frame <= 2032 and frame % 16 == 0
        assert base+16*count <= ptr <= ptr+length <= limit and ptr % 4 == 0
        slots = data[ptr-image_origin:ptr-image_origin+length]
        assert len(set(slots)) == length and all(0 < s < frame//8 for s in slots)
        if key & 1 or key in ops:
            assert ptr == cursor
            cursor += (length + 3) & ~3
        rows[key] = regs, frame, slots, ptr
        if key & 1:
            assert regs == 0
    assert list(rows) == sorted(expected) and len(rows) == count and cursor == limit
    for pc, op in ops.items():
        before, after = rows[pc], rows[pc+4]
        assert before[1:] == after[1:]
        assert before[0] >> 28 == after[0] >> 28
        opening = op in ("open", "direct")
        arg_bits = before[0] & 0x0fffffff
        if op in ("start", "scope", "cleanup"):
            assert not arg_bits & ~(0xff << 10)
        elif op.startswith("list."):
            expected_args = {"list.make": 0, "list.next": 1, "list.append": 1, "list.compare": 3,
                             "list.at": 1, "list.replace": 1}
            assert "lists" in info and arg_bits == expected_args[op] << 10
        elif op in ("file.open_read", "file.byte_at", "file.read_chunk", "file.chunk_at", "file.compare"):
            # Neither a snapshot offset nor a scope serial is a recyclable
            # channel, ticket or report. Numeric collisions must not pin one.
            assert ("fileIn" in info) != ("diskIn" in info) and arg_bits == 0
        else:
            assert arg_bits == (0 if opening else 1 << 10)
        list_wait = op == "wait" and any(
            site["pc"] == pc and site.get("listResult") for site in info["channels"]["sites"])
        result_ref = (opening or list_wait or op in ("issues", "children", "at") or
                      op in ("list.make", "list.append", "list.replace") or
                      (op in ("start", "scope") and "tickets" in info))
        assert after[0] & 0x0fffffff == (1 << 10 if result_ref else 0)


def check_roots(check, ok):
    def expect(body, count):
        check(body, "성공(참)", ok(1, 1), counters=(count, 1, 0, 0, 0))

    expect(unused(False), 65)
    expect(unused(True), 65)
    expect(collision(), 65)
    expect(one_free(), 65)
    for depth in (0, 3, 4):
        expect(arguments(depth, False), 65)
        expect(arguments(depth, True), 71)
    expect(loop_edge(), 66)
    expect(held_result(), 66)
    expect(recursive(), 97)
