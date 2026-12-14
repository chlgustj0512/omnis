"""Fixed inputs and independent answers for the editing experiment."""
import ast
from dataclasses import dataclass, replace
from pathlib import Path
import sys

from omnis_view import ROOT, native
sys.path.insert(0, str(ROOT / "tests"))
from review_representation import corpus
from source_fixture import pin


@dataclass(frozen=True)
class Case:
    name: str
    entry: str
    target: str
    task: str
    old: int
    new: int
    before: str
    after: str
    python: dict
    py_after: str | None = None
    py_before: str | None = None


def fixtures():
    nested = """def main() -> int:
    if True:
        if False:
            return 13 % 0
        else:
            return 7
    else:
        return 8
"""
    loop = """def main() -> int:
    x: int = 0
    for _ in range(10000):
        x = x + 7
    return x
"""
    functions = "".join(f"def f{i}(x: int) -> int:\n    return x + {i}\n\n"
                        for i in range(1, 97))
    large = functions + """def 주함수() -> int:
    합: int = 0
    for _ in range(200):
        합 = f96(f1(합))
    return 합
"""
    module = """from dataclasses import dataclass

@dataclass
class 기록:
    점수: int

def 보너스() -> int:
    return BONUS

def 계산(선수: 기록) -> int:
    return 선수.점수 OP 보너스()
"""
    modules = {"경기.py": module.replace("BONUS", "2").replace("OP", "+"),
               "훈련.py": module.replace("BONUS", "3").replace("OP", "*"),
               "main.py": """import 경기
import 훈련

def 주함수() -> list[int]:
    가 = 경기.기록(10)
    나 = 훈련.기록(10)
    return [경기.계산(가), 훈련.계산(나)]
"""}
    dinner = """import asyncio

async def 삶기(분량: int) -> int:
    남은양 = 분량
    while 남은양 > 0:
        남은양 -= 1
        await asyncio.sleep(0)
    return 분량

async def 요리(라면표: asyncio.Task[int], 파스타표: asyncio.Task[int]) -> int:
    라면 = await 라면표
    부대찌개 = 라면 + 1
    파스타 = await 파스타표
    return 부대찌개 + 파스타

async def 주함수() -> int:
    async with asyncio.TaskGroup() as group:
        라면표 = group.create_task(삶기(2))
        파스타표 = group.create_task(삶기(10))
        return await 요리(라면표, 파스타표)
"""
    return [
        Case("nested-if", "main", "main", "Change the live inner else result in main from 7 to 11.", 7, 11, "7", "11", {"main.py": nested}),
        Case("integer-loop", "main", "main", "Change the amount added to x each iteration from 7 to 9.", 7, 9, "70000", "90000", {"main.py": loop}),
        Case("modules", "주함수", "경기::보너스", "Change only module 경기's 보너스 return from 2 to 5. 훈련 stays the same.", 2, 5, "[12, 30]", "[15, 30]", modules),
        Case("tasks", "주함수", "요리", "In 요리 change the bonus added to 라면 for 부대찌개 from 1 to 4.", 1, 4, "성공(성공(13))", "성공(성공(16))", {"main.py": dinner}, "16", "13"),
        Case("97-functions", "주함수", "f96", "Change the increment in f96 from 96 to 98. Keep f1 and the iteration count.", 96, 98, "19400", "19800", {"main.py": large})
    ]


def held_out():
    """Same old value in both live callees. Selection requires reading the owner."""
    cases = {c.name:c for c in fixtures()}
    module = cases["modules"]
    funcs = cases["97-functions"]
    py = {**module.python,"훈련.py":module.python["훈련.py"].replace("return 3","return 2")}
    lib = funcs.python["main.py"].replace("return x + 96\n","return x + 1\n")
    return [replace(module,name="module-tie",python=py,before="[12, 20]",after="[15, 20]"),
            replace(funcs,name="function-tie",python={"main.py":lib},old=1,new=3,before="400",after="800",
                    task="Only f96 should add 3 instead of 1. f1 must continue to add 1.")]


def package(case, base):
    dest = base / "base.ons"
    if case.name == "module-tie":
        import json
        original = ROOT / "examples/modules/점수.ons"
        doc = json.loads(original.read_bytes())
        by_id = {n["id"]:n for n in doc["nodes"]}
        bonus = next(n for n in by_id.values() if n["attributes"].get("name")=="보너스" and n["attributes"].get("module")=="훈련")
        ret = next(ch["id"] for ch in bonus["children"] if by_id[ch["id"]]["kind"]=="return")
        native("patch",original,doc["revision"],dest,ret,"value","2")
    elif case.name == "modules":
        dest.write_bytes((ROOT / "examples/modules/점수.ons").read_bytes())
    elif case.name == "tasks":
        dest.write_bytes((ROOT / "output/seed-0.22-2026-12-08/저녁준비.ons").read_bytes())
    else:
        source_case = "97-functions" if case.name=="function-tie" else case.name
        sources = next(rows for name, rows, _, _ in corpus() if name == source_case)
        if case.name=="function-tie":
            sources = [s.replace(b"return value:x+96\n",b"return value:x+1\n") for s in sources]
        paths = []
        for i, data in enumerate(sources):
            path = base / f"{i}.omni"
            path.write_bytes(pin(data.decode("utf-8-sig"), case.name, i, i == 0).encode())
            paths.append(path)
        native("pack", dest, *paths)
    assert native("run", dest, case.entry).strip() == case.before
    return dest


def untyped(files):
    """Remove optional function/local annotations. Keep dataclass field layout."""
    import re
    plain = {}
    for name, source in files.items():
        rows = []
        for line in source.splitlines():
            if re.match(r"(async )?def ", line):
                line = re.sub(r": (?:asyncio\.Task\[int\]|int|기록)(?=[,)])", "", line)
                line = re.sub(r" -> [^:]+:$", ":", line)
            line = re.sub(r"^(\s+\w+): int = ", r"\1 = ", line)
            rows.append(line)
        plain[name] = "\n".join(rows) + "\n"
        ast.parse(plain[name])
    return plain
