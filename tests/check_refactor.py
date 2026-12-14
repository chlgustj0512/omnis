"""End-to-end refactoring regression tests. The structural oracle does not trust examples alone."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unicodedata import normalize

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT/"src/tools/refactor.py"
DATA = ROOT/"examples/refactor"
SHOP = DATA/"가게"
sys.path.insert(0, str(CLI.parent))
import refactor
from refactor_ops import Refusal


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def nodes(doc):
    return {n["id"]: n for n in doc["nodes"]}


def named(doc, name):
    found = [n for n in doc["nodes"] if n["kind"] == "function" and n["attributes"]["name"] == name]
    assert len(found) == 1
    return found[0]


def sub(doc, parent):
    return [nodes(doc)[k["id"]] for k in parent["children"]]


def group(path):
    return {p.name: digest(p) for p in path.iterdir() if p.is_file()}


def run(*cmd, error=None):
    p = subprocess.run(list(map(str, cmd)), capture_output=True, timeout=120)
    out, err = p.stdout.decode("utf8").strip(), p.stderr.decode("utf8").strip()
    if error:
        assert p.returncode and error in err and not out, (cmd, error, out, err)
    else:
        assert not p.returncode and not err, (cmd, out, err)
    return out


class Suite:
    def __init__(self, home, exe):
        self.home = home
        self.exe = exe
        self.saved, self.denied, self.probes = [], [], 0
        self.tool = [sys.executable, "-B", "-X", "utf8", CLI, "--json", "--exe", exe]

    def edit(self, title, *args, error=None):
        dest = self.home/title
        out = run(*self.tool, *args, "--out", dest, error=error)
        if error:
            assert not dest.exists()
            self.denied.append([title, error])
            return
        report = json.loads(out)
        assert group(dest) == report["after"]
        self.probes += len(report["results"])
        self.saved.append([title, len(report["results"])])
        return dest, report

    def standalone(self):
        src = DATA/"02-고정번호.omni"
        base = self.home/"차이.ons"
        run(self.exe, "pack", base, src)
        original = read(base)
        target = named(original, "차이")
        before = digest(src)
        cases = ["--case", "주함수"]
        for a, b in [(9, 4), (2, 8), (0, 0), (-3, 9), (2**100, 17)]:
            cases.extend(["--case", "차이", str(a), str(b)])
        args = [src, "bundle", normalize("NFD", "차이"), "비교값", *cases]
        preview = json.loads(run(*self.tool, *args, "--show"))
        assert '묶음 "비교값"' in preview["views"][src.name]["source"]
        dest, report = self.edit("입력 묶기", *args, "--expect", preview["basis"])
        assert digest(src) == before
        assert [x["value"] for x in report["results"]] == ["5", "5", "-6", "0", "-12", str(2**100-17)]
        new = self.home/"new.ons"
        run(self.exe, "pack", new, dest/src.name)
        doc = read(new)
        assert nodes(original).keys() <= nodes(doc).keys()
        entry = named(doc, "차이")
        assert target["id"] == entry["id"] and sub(original, target)[:3] == sub(doc, entry)[:3]
        core = named(doc, "차이구현")
        assert sub(doc, core)[-1]["id"] == sub(original, target)[-1]["id"]
        call = sub(doc, named(doc, "주함수"))[-1]["attributes"]["value"]
        assert call[:2] == ["call", core["id"]]
        fields = call[2][0][1][2]
        assert [(nodes(doc)[uid]["attributes"]["name"], value[1]) for uid, value in fields] == [
            ("오른쪽", "4"), ("왼쪽", "9")]
        result, report = self.edit("반환 분리", base, "extract", "차이", "반환", "빼기", *cases)
        doc = read(result/base.name)
        assert report["change"]["captured"] == ["왼쪽", "오른쪽"]
        assert doc["packageId"] == original["packageId"]
        assert {k for k, v in nodes(original).items() if v != nodes(doc)[k]} == {sub(original, target)[-1]["id"]}
        assert run(self.exe, "run", result/base.name) == "5"

        self.edit("중복 이름", base, "extract", "차이", "반환", "주함수", error="E_NAME")
        self.edit("잘못된 함수", base, "extract", "차액", "반환", "새계산", error="E_MISSING")
        self.edit("다른 요청", src, "bundle", "차이", "다른값", *cases, "--expect", preview["basis"], error="E_STALE")
        prior = group(dest)
        run(*self.tool, *args, "--out", dest, error="E_DESTINATION")
        assert prior == group(dest)
        self.denied.append(["사본 덮어쓰기", "E_DESTINATION"])
        self.edit("복수 반환", ROOT/"examples/03-함수와-분기.omni", "extract", "절댓값", "반환", "분리",
                  error="E_AMBIGUOUS")
        self.edit("동시 작업", ROOT/"examples/tasks/저녁준비.omni", "extract", "요리", "라면", "분리",
                  error="E_EFFECT")
        self.edit("동명 함수", ROOT/"examples/review/자리요금.omni", "extract", "일행요금", "반환", "요금",
                  error="E_AMBIGUOUS")

    def linked(self):
        before = group(SHOP)
        app = SHOP/"가게.omni"
        lock = ["--lock", SHOP/"가게.lock"]
        left, right = read(SHOP/"가.ons"), read(SHOP/"나.ons")
        assert named(left, "차감")["id"] != named(right, "차감")["id"]
        dest, r = self.edit("연결 묶기", app, "bundle", "가격::차감", "가격표", *lock)
        assert r["change"]["calls"] == 2 and len(set(r["change"]["sites"])) == 1
        assert set(r["changed"]) == {"가.ons", "가게.lock"}
        assert group(dest)["나.ons"] == before["나.ons"] and group(dest)[app.name] == before[app.name]
        doc = read(dest/"가.ons")
        impl = named(doc, "차감구현")["id"]
        nested = sub(doc, named(doc, "정산"))[-1]["attributes"]["value"]
        assert nested[:2] == ["call", impl]
        assert nested[2][0][1][2][1][1][:2] == ["call", impl]
        dest, r = self.edit("추론형 상수 읽기", app, "extract", "가격::차감", "반환", "마무리", *lock)
        assert r["change"]["captured"] == ["중간", "할인"]
        assert set(r["changed"]) == {"가.ons", "가게.lock"}
        dest, r = self.edit("초기식 분리", app, "extract", "가격::차감", "중간", "기초", *lock)
        assert r["change"]["captured"] == ["원가", "할인"]
        dest, r = self.edit("모듈 이동", app, "move", "가격", "별도", *lock, "--show")
        x, y = read(dest/"가.ons"), read(dest/"나.ons")
        assert [x["packageId"], y["packageId"]] == [left["packageId"], right["packageId"]]
        assert nodes(x) | nodes(y) == nodes(left) | nodes(right)
        assert set(r["changed"]) == {"가.ons", "가게.lock", "나.ons"}
        assert r["results"][0]["value"] == "[24, 6, 6]"
        table = {k["alias"]: k for k in read(dest/"가게.lock")["imports"]}
        for key, owner in (("기준", x), ("가격", y), ("별도", y)):
            assert all(table[key][k] == owner[k] for k in ("packageId", "revision"))
        assert named(left, "차감")["id"] in nodes(y) and named(left, "차감")["id"] not in nodes(x)
        again, _ = self.edit("이동 후 원위치", dest/app.name, "move", "가격", "기준", "--lock", dest/"가게.lock")
        assert group(again) == before
        dest, r = self.edit("세 단계 일괄", app, "extract", "가격::차감", "중간", "기초",
                            "--then", "bundle", "가격::차감", "가격표",
                            "--then", "move", "가격", "별도", *lock)
        assert r["operation"] == "sequence" and r["before"] == before
        assert [step["operation"] for step in r["steps"]] == ["extract", "bundle", "move"]
        assert r["steps"][1]["change"]["calls"] == 2
        combined = read(dest/"나.ons")
        for name in ("차감구현", "기초"):
            assert named(combined, name)["attributes"]["module"] == "계산"
        assert r["steps"][-1]["results"] == r["steps"][0]["results"]
        self.edit("두번째 단계 중단", app, "bundle", "가격::차감", "가격표",
                  "--then", "move", "가격", "기준", *lock, error="E_SAME")
        self.edit("한 패키지", app, "move", "가격", "기준", *lock, error="E_SAME")
        self.edit("빈 패키지", app, "move", "별도", "가격", *lock, error="E_EMPTY")
        self.edit("옛 잠금", app, "move", "가격", "별도", *lock, "--library", dest/"가.ons",
                  "--library", dest/"나.ons", error="E_REVISION")
        assert group(SHOP) == before

    def more(self):
        src = self.home/"재귀.omni"
        src.write_bytes("""1 함수 누적
1-1 입력 차례 종류:정수
1-2 입력 합 종류:정수
1-3 출력 정수
1-4 조건 값:차례 > 0
1-4-1 참일때
1-4-1-1 반환 누적(차례:차례 - 1, 합:합 + 차례)
1-4-2 거짓일때
1-4-2-1 반환 합

2 함수 주함수
2-1 출력 정수
2-2 반환 누적(차례:6, 합:5)
""".encode())
        _, report = self.edit("재귀", src, "bundle", "누적", "누적값", "--case", "주함수", "--case", "누적", 0, 9)
        assert report["change"]["calls"] == 2
        assert [p["value"] for p in report["results"]] == ["26", "9"]
        _, report = self.edit("상태 구별", ROOT/"examples/values/연락처.omni", "extract", "주함수", "반환", "조회",
                              "--case", "주함수", "--case", "미확인예제", "--case", "등록예제", "--case", "실패예제")
        assert [json.loads(p["value"]) for p in report["results"]] == [
            "등록된 연락처 없음", "전화번호 확인 권한이 없음", "내선 204", "조회 요청 실패"]
        player = ROOT/"examples/records/선수.omni"
        dest, report = self.edit("묶음 자료형 추론", player, "extract", "득점전후", "경기후", "득점",
                                 "--case", "주함수", "--case", "득점전후", "--case", "별명확인")
        packed = self.home/"득점.ons"
        run(self.exe, "pack", packed, dest/player.name)
        doc = read(packed)
        record = next(n["id"] for n in doc["nodes"] if n["kind"] == "record")
        for slot in sub(doc, named(doc, "득점"))[:2]:
            assert slot["attributes"]["type"] == ["record", record]
        assert report["change"]["captured"] == ["경기전"]
        assert report["results"][1]["value"] == "[30, 35]"
        src = self.home/"서로 의존.omni"
        src.write_bytes("""1 함수 금액 모듈:계산 범위:공개
1-1 출력 정수
1-2 반환 기본::시작값()

2 함수 시작값 모듈:기본 범위:공개
2-1 출력 정수
2-2 반환 30
""".encode())
        package, other = self.home/"원본.ons", SHOP/"나.ons"
        run(self.exe, "pack", package, src)
        lock = self.home/"연결.lock"
        run(self.exe, "lock", lock, package, "계산", "가격", package, "기본", "기준", other, "외부", "별도")
        app = self.home/"앱.omni"
        app.write_bytes("1 함수 주함수\n1-1 출력 정수\n1-2 반환 가격::금액()\n".encode())
        self.edit("이동 경계", app, "move", "가격", "별도", "--lock", lock, "--library", package,
                  "--library", other, error="E_BOUNDARY")

    def negative_controls(self):
        # An unrelated change can yield the same result. The inverse check must still fail.
        doc = read(SHOP/"가.ons")
        edit = refactor.Edit(doc, named(doc, "차감"))
        prior = deepcopy(edit.nodes)
        sub(doc, named(doc, "기본값"))[-1]["attributes"]["value"] = [
            "binary", "+", ["integer", "29"], ["integer", "1"]]
        assert prior != edit.nodes
        try:
            edit.bundle("입력표", "가격구현")
        except Refusal as err:
            assert "E_INVERSE" in str(err)
            self.denied.append(["같은 값의 무관한 수정", "E_INVERSE"])
        else:
            raise AssertionError("unrelated mutation passed")

        # Exercise the actual publication boundary after a concurrent input change.
        src = self.home/"사용중.omni"
        src.write_bytes((DATA/"01-차이.omni").read_bytes())
        dest = self.home/"오래된 결과"
        with TemporaryDirectory(dir=self.home) as tmp:
            args = argparse.Namespace(source=src, exe=self.exe, lock=None, target="차이", item="반환",
                                      action="extract", name="차액", cases=[["주함수"]], out=dest,
                                      expect=None, show=False, then=[])
            project = refactor.Project(args, Path(tmp))
            report = project.verify()
            src.write_bytes(src.read_bytes() + b"\n")
            try:
                project.publish(report)
            except Refusal as err:
                assert "E_STALE" in str(err) and not dest.exists()
                self.denied.append(["검사 도중 원본 변경", "E_STALE"])
            else:
                raise AssertionError("stale published")

        # Same default output, different result for the second entry. Use the
        # real compiler and interpreter on the injected candidate as well.
        class BrokenCopy(refactor.Project):
            def execute(self, directory, image):
                if directory == self.after:
                    raw = src.read_text(encoding="utf8")
                    (directory/self.app).write_bytes(raw.replace("왼쪽 - 오른쪽", "왼쪽 - 오른쪽 + (왼쪽 - 9)").encode())
                return super().execute(directory, image)

        with TemporaryDirectory(dir=self.home) as tmp:
            args.cases.append(["차이", "11", "1"])
            try:
                BrokenCopy(args, Path(tmp)).verify()
            except Refusal as err:
                assert "E_BEHAVIOR" in str(err) and not dest.exists(), str(err)
                self.denied.append(["두 번째 입력에서만 오답", "E_BEHAVIOR"])
            else:
                raise AssertionError("second case not checked")

    def scale(self):
        src = self.home/"다수.omni"
        lines = ["1 함수 차이", "1-1 입력 앞 종류:정수", "1-2 입력 뒤 종류:정수",
                 "1-3 출력 정수", "1-4 반환 앞 - 뒤"]
        cases = []
        for n in range(2, 98):
            lines.extend([f"{n} 함수 계산{n}", f"{n}-1 출력 정수",
                          f"{n}-2 반환 차이(뒤:{n}, 앞:차이(앞:100, 뒤:{n}))"])
            cases += ["--case", f"계산{n}"]
        src.write_bytes(("\n".join(lines) + "\n").encode())
        _, r = self.edit("97개 함수", src, "bundle", "차이", "기준값", *cases)
        assert r["change"]["calls"] == 192 and len(set(r["change"]["sites"])) == 96
        assert len(r["change"]["callers"]) == 96 and r["compilerCalls"] < 96
        self.calls = r["compilerCalls"]
        assert [p["value"] for p in r["results"]] == [str(100-2*i) for i in range(2, 98)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="옴니스 구조 변경 ") as tmp:
        suite = Suite(Path(tmp), args.exe.absolute())
        suite.standalone()
        suite.linked()
        suite.more()
        suite.negative_controls()
        suite.scale()
        report = dict(executable=digest(args.exe), changes=suite.saved, rejections=suite.denied,
                      pairedCases=suite.probes, scale=dict(functions=97, callers=96, calls=192, compilerCalls=suite.calls))
        if not args.record:
            assert report == read(ROOT/"docs/implementation/REFACTOR-CHECK.json")
        if args.record:
            with args.record.open("x", encoding="utf8", newline="\n") as file:
                file.write(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
        print(f"구조 변경 검사 통과 · 사본 {len(suite.saved)}건, 실행 전후 {suite.probes}쌍, 거절 {len(suite.denied)}건")


if __name__ == "__main__":
    main()
