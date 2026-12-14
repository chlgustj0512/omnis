"""Evaluate the actual compiled module against an independent, unbatched worklist."""
from collections import Counter
import json
import random
import sys

from check_wiring import EXE, OUT, ROOT, IMAGE, cli, digest, driver, read


def call(name, *values):
    args = [arg for v in values for arg in ("--arg",str(v))]
    return cli(ROOT, "run", IMAGE, "회로출력::"+name, *args, exe=EXE)


def success(raw):
    assert raw.startswith("성공(") and raw.endswith(")"), raw[:200]
    return json.loads(raw[3:-1])


def block(start, gates, roots, inputs=(64,), states=(64,)):
    def row(kind, i, x=0, y=0, sel=0, pins=()):
        return f'회로출력::항목(form:"{kind}",idx:{i},x:{x},y:{y},sel:{sel},pins:{list(pins)})'
    return call("연결검사",start,"["+",".join(row(*g) for g in gates)+"]",list(roots),list(inputs),list(states))


def compare(gates, roots):
    # Whole graph walk from observable outputs, no dependence on traversal order or chunk boundaries.
    todo, expected = list(roots), set()
    while todo:
        pin = todo.pop()
        if pin in expected:
            continue
        expected.add(pin)
        kind, idx, *args = gates[pin]
        assert pin == idx
        if kind in ("mux","and","or","xor"):
            todo.extend(args)
    found, pending = set(), set(roots)
    for start in range((len(gates)-1)//64*64,-1,-64):
        local = sorted(i for i in pending if i>=start)
        pending.difference_update(local)
        out = success(block(start,gates[start:start+64],local))
        for pin in out:
            if pin < start:
                assert 0 <= pin
                pending.add(pin)
            else:
                assert pin not in found
                found.add(pin)
    assert not pending and found == expected, (found ^ expected, roots)
    return dict(size=len(gates), roots=roots, used=len(found), unused=len(gates)-len(found))


def check():
    symbols = success(call("번호표",16383))
    assert symbols == list(map(str, range(16384)))
    for limit in (-1,16384):
        assert call("번호표",limit) == '실패("E_HDL_PIN")'
    errors = Counter()
    for code, args in [
        ("BLOCK", (0,[],[])), ("BLOCK", (-1,[("constant",0)],[])),
        ("BLOCK", (16384,[("and",16384,1,0)],[])),
        ("BLOCK", (2,[("xor",i,0,1) for i in range(2,67)],[])),
        ("ROOT", (2,[("or",2,1,0)],[1])), ("ROOT", (2,[("or",2,1,0)],[3])),
        ("INDEX", (2,[("input",3)],[])), ("INDEX", (2,[("or",2),("xor",2)],[])),
        ("INDEX", (2,[("or",2,0,1,0,[0])],[])),
        ("CONSTANT", (0,[("input",0)],[])), ("CONSTANT", (1,[("constant",1,1)],[])),
        ("PORT",(2,[("input",2,1)],[])), ("PORT",(2,[("state",2,-1)],[])),
        ("WIDTH",(2,[("input",2,0,64)],[])), ("WIDTH",(2,[("state",2,0,-1)],[])),
        ("WIDTH",(2,[("input",2,0,0,1)],[])), ("WIDTH",(2,[("state",2)],[],[],[65])),
        ("WIDTH",(2,[("input",2)],[],[0])),
        ("KIND",(2,[("mux",2,1,0,1)],[2],[],[])), ("KIND",(2,[("nop",2)],[])),
        ("KIND",(2,[("constant",2)],[])), ("KIND",(2,[("xor",2,1,0,1)],[])),
        ("ORDER",(2,[("and",2,-1,1)],[])), ("ORDER",(2,[("or",2,3,0),("xor",3,2,1)],[3])),
        ("ORDER",(2,[("and",2,0,2)],[])), ("ORDER",(2,[("mux",2,0,1,2)],[])),
    ]:
        value = block(*args)
        assert value == f'실패("E_ROUTE_{code}")', (args, value)
        errors[code] += 1
    # 64 roots and three independent references per mux, the largest possible reply.
    last = [("mux",i,1,0,16319) for i in range(16320,16384)]
    maximum = success(block(16320,last,range(16320,16384)))
    assert Counter(maximum) == Counter([1,0,16319]*64+list(range(16320,16384)))
    graph = [("constant",0),("constant",1),("input",2,0,63),("state",3),("xor",4,2,3),
             ("and",5,1,3),("mux",6,1,0,4)]
    cases = [compare(graph,[i for i in range(7) if mask & (1<<i)]) for mask in range(128)]
    rng = random.Random(111)
    for n in (63,64,65,127,128,129,257,513):
        chain = graph[:]
        for i in range(len(chain),n):
            chain.append(("mux",i,1,0,i-1))
        cases.append(compare(chain,[n-1,n-1]))
        for _ in range(3):
            mixed = graph[:]
            for i in range(len(mixed),n):
                kind = rng.choice(["mux","or","and","xor"])
                mixed.append((kind,i,*rng.choices(range(i),k=3 if kind=="mux" else 2)))
            cases.append(compare(mixed,[n-1,*rng.sample(range(n),7)]))
    return dict(binary=digest(EXE),image=digest(IMAGE),symbols=len(symbols),maxReply=len(maximum),
                rejected=dict(errors),graphs=cases)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    result = check()
    if "--record" in sys.argv:
        driver.sealed(OUT/"routes.json",result)
    assert result == read(OUT/"routes.json")
    print("PASS",len(result["graphs"]),sum(result["rejected"].values()),result["symbols"])
