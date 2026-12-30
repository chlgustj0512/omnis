"""Exercise Omnis JSON with session data, build receipts and table round trips."""
import argparse
import csv
import io
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, run


def reply(exe, *args, failed=False):
    p = subprocess.run([exe, *args], capture_output=True, timeout=120)
    assert p.returncode == int(failed) and not p.stderr, (p.returncode, p.stderr, p.stdout[:300])
    return json.loads(p.stdout)


def build_composer(exe, home):
    image = home / "builder.obc"
    run(exe, "build", "--inputs", ROOT / "입력조합.omapp", image)
    return image


def composed_app(exe, builder, app, *, reference=None):
    # Give the generated list a private root. Copy only the inputs of the
    # published reference, never an unchecked candidate's choice of files.
    name = Path(app).name
    # Windows TEMP can use an 8.3 alias. Compare final paths on both
    # sides, keeping the newly created copy under the same real parent.
    work = builder.parent.resolve(strict=True) / name
    work.mkdir()
    original = ROOT / (name + ".omapp")
    manifest = work / original.name
    order = ROOT / "examples" / (app + "순서.json")
    result = reply(exe, "--build-memory", "1MiB", "fold-files", builder,
                   "조합준비", "조합읽기", "조합완료", "--read-file", ROOT / "examples/앱입력.json",
                   "--read-file", order, "--write-text", manifest)
    assert result["sha256"] == digest(manifest) and manifest.read_bytes() == original.read_bytes()
    for line in original.read_text(encoding="utf8").splitlines()[1:]:
        _, path = line.split(" ", 1)
        source = (ROOT / path).resolve(strict=True)
        copy = (work / path).resolve()
        source.relative_to(ROOT)
        copy.relative_to(work)
        copy.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source, copy)
    if reference is None:
        reference = work / "original.obc"
        run(exe, "build", "--inputs", original, reference)
    after = work / "composed.obc"
    run(exe, "build", "--inputs", manifest, after)
    assert after.read_bytes() == reference.read_bytes()
    print("입력 조합 ·", name, "배포 목록과 명령 파일 재현")
    return after


def session(exe, home, image):
    source = home / "session.json"

    def read(raw, fn="JSON::완료", error=None, *, selected=False, options=()):
        source.write_bytes(raw)
        entries = ("세션준비", "JSON::선별조각") if selected else ("JSON::준비", "JSON::조각읽기")
        result = reply(exe, *options, "fold-file", image, *entries, fn,
                       "--read-file", source, "--require-ok", failed=bool(error))
        root = result["root"]
        fields = root["payload"]["fields"]
        assert root["tag"] == ("err" if error else "ok")
        if error:
            assert (fields["이유"]["value"], int(fields["위치"]["value"])) == error, (raw[:50], fields)
        else:
            assert result["bytesRead"] == len(raw)
        return fields

    sample = read((ROOT / "examples/data/세션.json").read_bytes(), "세션완료")
    assert sample["이름"]["value"] == "한강" and sample["시간제한"]["payload"]["value"] == "600"

    # Place a multi-byte character and then each half of an escaped pair across a read boundary.
    for value in ('"한🎧"', r'"\uD83C\uDFA7"', r'"\"\\\/\b\f\n\r\t\u00e9"'):
        for pos in (501, 505, 510):
            raw = b" " * pos + value.encode()
            fields = read(raw)
            assert fields["내용"]["value"] == json.loads(raw) and int(fields["위치"]["value"]) == pos
    exact = "-123456789012345678901234567890.00010E+003"
    data = read(('{"":["null", null, true, {}, [], ' + exact + ']}').encode())
    assert data["이름들"]["list"][0]["value"] == ""
    values = data["자식들"]["list"][0]["fields"]["자식들"]["list"]
    assert [v["fields"]["형태"]["value"] for v in values] == ["string", "null", "boolean", "object", "array", "number"]
    assert values[-1]["fields"]["내용"]["value"] == exact
    for raw, reason, offset in (
        (b"", "EMPTY", 0), (b"[true", "END", 5), (b"[1,]", "ORDER", 3),
        (b"[] []", "ORDER", 3), (b"01", "NUMBER", 1), (b"1e+", "NUMBER", 3),
        (br'{"a":1,"\u0061":2}', "DUPLICATE", 7), (br'"\u0000"', "NUL", 1),
        (br'"\ud800"', "SURROGATE", 7), (br'"\udc00"', "SURROGATE", 1),
        (br'"\u12x0"', "UNICODE", 5), (b'"a\x00"', "CONTROL", 2), (b'"abc', "STRING", 4),
    ):
        read(raw, error=("E_JSON_" + reason, offset))
    read(b'["\xff"]', error=("E_UTF8", 1))

    # Spaces in the expected document keep the original byte positions of retained values.
    nested = '{"a":[{"x":3,"y":4},null,{"y":9}],"b":5}'
    for paths, expected in (
        ([["a", "x"]], '{"a":[{"x":3      },null,{     }]      }'),
        ([["a", "x"], ["a"]], '{"a":[{"x":3,"y":4},null,{"y":9}]      }'),
        ([[]], nested), ([], "{}"),
    ):
        actual = run(exe, "run", image, "JSON::선별읽기", "--arg", json.dumps(nested), "--arg", json.dumps(paths))
        assert actual.startswith("성공(") and actual == run(exe, "run", image, "JSON::읽기", "--arg", json.dumps(expected))
    many = "[" + ",".join(['{"a":1,"b":"X"}'] * 500) + "]"
    assert run(exe, "run", image, "JSON::읽기", "--arg", json.dumps(many)).count('형태: "object"') == 500

    # This single value exceeds the old byte-by-byte read budget, even without a table.
    long_text = "한🎧" * 4000
    quoted = json.dumps('"' + long_text + '"', ensure_ascii=False)
    expected = f'성공(JSON::자료(형태: "string", 내용: "{long_text}", 이름들: [], 자식들: [], 위치: 0))'
    for fn, extra in (("JSON::읽기", []), ("JSON::선별읽기", ["--arg", "[]"])):
        assert run(exe, "run", image, fn, "--arg", quoted, *extra) == expected

    # Step into and out of long runs on either side of a multi-byte character.
    # Compare decoded content, not just the spelling the CSV exporter copies.
    for pad in (509, 510, 511, 512):
        body = "a"*pad + "🎧" + "한"*2048
        raw = '"' + body + r'\uD83C\uDFA7\\\"' + body + '"'
        decoded = json.dumps(json.loads(raw), ensure_ascii=False)
        expected = f'성공(JSON::자료(형태: "string", 내용: {decoded}, 이름들: [], 자식들: [], 위치: 0))'
        assert run(exe, "run", image, "JSON::읽기", "--arg", json.dumps(raw, ensure_ascii=False)) == expected

    # Skipping an unwanted field must still validate the entire string and all keys.
    prefix = '{"skip":{"a":"' + '한🎧'*1200
    for suffix, code, offset in [('\t"}', "CONTROL", 0), (r'\q"}', "ESCAPE", 1),
                                 ('","a":0}}', "DUPLICATE", 2)]:
        actual = run(exe, "run", image, "JSON::선별읽기",
                     "--arg", json.dumps(prefix + suffix, ensure_ascii=False), "--arg", "[]")
        assert actual == f'실패(JSON::문제(이유: "E_JSON_{code}", 위치: {len(prefix.encode()) + offset}))', actual

    # Finishing a text chunk must respect the previous token and absolute byte position.
    start = run(exe, "run", image, "JSON::준비")
    for prefix, tail, expected in (
        (b" \n", '"x"', '성공(JSON::자료(형태: "string", 내용: "x", 이름들: [], 자식들: [], 위치: 2))'),
        (b" \n", '"한\t"', '실패(JSON::문제(이유: "E_JSON_CONTROL", 위치: 6))'),
        (b"1", '"x"', '실패(JSON::문제(이유: "E_JSON_ORDER", 위치: 1))'),
        (b"null ", '"x"', '실패(JSON::문제(이유: "E_JSON_ORDER", 위치: 5))'),
        (b'"a\\', '"z"', r'성공(JSON::자료(형태: "string", 내용: "a\"z", 이름들: [], 자식들: [], 위치: 0))'),
    ):
        result = run(exe, "run", image, "JSON::이어읽기", "--arg", start, "--arg", json.dumps(list(prefix)))
        assert result.startswith("성공(")
        assert run(exe, "run", image, "JSON::글마무리", "--arg", result[3:-1], "--arg", json.dumps(tail)) == expected

    # The first unwanted key precedes a 512-byte boundary. Its value must still be validated.
    prefix = b'{"other":'.ljust(510)
    for value, reason, offset in (
        (br'[{"a":1,"\u0061":2}]', "E_JSON_DUPLICATE", 8), (b'["\xff"]', "E_UTF8", 1),
        (b'1e+', "E_JSON_NUMBER", 3), (br'"\ud800"', "E_JSON_SURROGATE", 7), (b'[1,]', "E_JSON_ORDER", 3),
    ):
        raw = prefix + value + b"}"
        error = (reason, len(prefix) + offset)
        read(raw, error=error)
        read(raw, "세션선별완료", error, selected=True)

    for field, seconds in [({}, 300), ({"시간제한": None}, None), ({"시간제한": 86400}, 86400)]:
        raw = json.dumps({"이름": "한 방", "인원": 1024, **field}, ensure_ascii=False).encode()
        game = read(raw, "세션완료")
        assert read(raw, "세션선별완료", selected=True) == game
        assert game["이름"]["value"] == "한 방" and game["인원"]["value"] == "1024"
        timer = game["시간제한"]
        assert timer["tag"] == ("none" if seconds is None else "some")
        if seconds is not None:
            assert int(timer["payload"]["value"]) == seconds
    for bad in ("0", "1025", "1.5", "1e2", '"12"', "false"):
        start = '{"이름":"게임","인원":'.encode()
        read(start + bad.encode() + b"}", "세션완료", ("E_SESSION_PLAYERS", len(start)))
        read(start + bad.encode() + b"}", "세션선별완료", ("E_SESSION_PLAYERS", len(start)), selected=True)
    large = json.dumps({"이름": "A" * 65536, "인원": 1}).encode()
    assert read(large, "세션완료")["이름"]["value"] == "A" * 65536
    # Decoded spans, physical read boundaries and escape boundaries need
    # not coincide. Exercise both keeping and dropping the same value.
    for start in range(509, 513):
        text = "x" * start + "🎧" + "y" * 507 + "끝🎧"
        raw = ('"' + text[:-1]).encode() + br'\ud83c\udfa7"'
        assert read(raw)["내용"]["value"] == text
    name = "A" * 131072 + '한🎧"\\\b\f\r\n\t\x01' + "B" * 131072
    for fields, limit in (({"이름": name}, "1MiB"), ({"추가": name, "이름": "봄"}, "128KiB")):
        raw = json.dumps({**fields, "인원": 1}, ensure_ascii=False).encode()
        game = read(raw, "세션선별완료", selected=True, options=("--run-memory", limit))
        assert game["이름"]["value"] == fields["이름"] and game["인원"]["value"] == "1"
        if "추가" not in fields:
            assert read(raw, "세션완료", options=("--run-memory", limit)) == game

    # A bad UTF-8 prefix is diagnosed at the opening quote only when it
    # closes. Earlier syntax errors and unfinished strings take precedence.
    invalid = b'{"skip":"' + b"\x80" * 520
    for tail, error in ((b'"}', ("E_UTF8", 8)), (b"\\q", ("E_JSON_ESCAPE", len(invalid)+1)),
                        (b"\n", ("E_JSON_CONTROL", len(invalid))), (b"", ("E_JSON_STRING", len(invalid)))):
        read(invalid + tail, error=error)
        read(invalid + tail, "세션선별완료", error, selected=True)
    # Even an excluded object's keys must survive until duplicate detection.
    key = b"x" * 1300
    prefix = b'{"skip":{"' + key + b'a":1,'
    raw = prefix + b'"' + key + br'\u0061":2}}'
    read(raw, "세션선별완료", ("E_JSON_DUPLICATE", len(prefix)), selected=True)
    players = [{"이름": "A", "점수": n} for n in range(4096)]
    raw = json.dumps({"이름": "하나", "인원": 125, "사용자": players}, ensure_ascii=False).encode()
    full = read(raw, "세션완료", options=("--run-memory", "16MiB"))
    assert read(raw, "세션선별완료", selected=True, options=("--run-memory", "8MiB")) == full
    return image


def lists(exe, home, builder):
    image = home / "lists.obc"
    run(exe, "build", "--inputs", ROOT / "src/조립목록.omapp", image)

    def save(source, entry, target, failed=False, *, selected=False):
        entries = ("기록준비", "기록선별") if selected else ("JSON::준비", "기록읽기")
        return reply(exe, "fold-files", image, *entries, entry,
                     "--read-file", source, "--write-text", target, failed=failed)

    original = exe.parent / "rebuild.json"
    report = json.loads(original.read_bytes())
    receipt = report["renew"]["receipt"]
    for n, (fn, name) in enumerate([("생성기입력", "generator.obc"), ("검사기입력", "contracts.obc")], 1):
        dest = home / (fn + ".omapp")
        assert save(original, fn, dest)["sha256"] == digest(dest)
        expected = "omnis-inputs/1\n" + "".join("원문 " + f + "\n" for f in receipt["order"][n])
        assert dest.read_bytes() == expected.encode()
        entry = ("생성기선별", "검사기선별")[n - 1]
        projected = home / (entry + ".omapp")
        assert save(original, entry, projected, selected=True)["sha256"] == digest(dest)
        assert projected.read_bytes() == dest.read_bytes()
        for path in receipt["order"][n]:
            source = (ROOT / "src/bootstrap" / path).resolve(strict=True)
            assert source.relative_to(ROOT / "src/bootstrap").as_posix() == path
            (home / path).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(source, home / path)
        run(exe, "build", "--inputs", dest, home / name)
        assert digest(home / name) == receipt["files"][name] == digest(exe.parent / "first" / name)
    before = dest.read_bytes()
    run(exe, "fold-files", image, "JSON::준비", "기록읽기", "생성기입력", "--read-file", original,
        "--write-text", dest, error="E_IO")
    assert dest.read_bytes() == before
    extended = home / "extended.json"
    extended.write_bytes(b'{"extra":"' + b"Z" * 262144 + b'",' + original.read_bytes().lstrip()[1:])
    target = home / "extended.omapp"
    reply(exe, "--build-memory", "1MiB", "--run-memory", "1MiB", "fold-files", image,
          "기록준비", "기록선별", "생성기선별", "--read-file", extended, "--write-text", target)
    assert target.read_bytes() == (home / "생성기입력.omapp").read_bytes()
    bad, dest = home / "bad.json", home / "bad.omapp"
    for path in ("../outside.omni", "a.omni\n원문 injected.omni", "/outside.omni", "a\\b.omni",
                 "a.lock", "b.ons"):
        body = {"format": receipt["format"], "order": [[], [path]]}
        bad.write_text(json.dumps({"renew": {"receipt": body}}), encoding="utf8")
        assert save(bad, "생성기입력", dest, True)["error"].startswith("E_RECORD_PATH@")
        assert not dest.exists()
        assert save(bad, "생성기선별", dest, True, selected=True)["error"].startswith("E_RECORD_PATH@")
        assert not dest.exists()
    raw = original.read_bytes().rstrip()[:-1] + br',"other":[{"a":1,"\u0061":2}]}'
    bad.write_bytes(raw)
    result = save(bad, "생성기선별", dest, True, selected=True)
    assert result["error"] == "E_JSON_DUPLICATE@" + str(raw.rindex(br'"\u0061"'))
    assert not dest.exists()

    # Selection order, including paths within a group, determines the flat list.
    groups, order, output = home/"groups.json", home/"order.json", home/"selected.omapp"
    groups.write_bytes(('{"common":["lib/도구.omni"],"시작":["main.omni"],'
                        '"unused":["../밖.omni"],"deps":["표.lock","a.ons","b.ons"]}').encode())
    order.write_bytes('["시작","common","deps"]'.encode())
    command = ["fold-files", builder, "조합준비", "조합읽기", "조합완료", "--read-file", groups]
    both = [*command, "--read-file", order]
    expected = ("omnis-inputs/1\n원문 main.omni\n원문 lib/도구.omni\n"
                "잠금 표.lock\n패키지 a.ons\n패키지 b.ons\n").encode()
    assert reply(exe, *both, "--write-text", output)["sha256"] == digest(output)
    assert output.read_bytes() == expected
    run(exe, *both, "--write-text", output, error="E_IO")
    assert output.read_bytes() == expected
    for args in (command, [*both, "--read-file", order]):
        assert reply(exe, *args, "--write-text", dest, failed=True)["error"] == "E_INPUT_COUNT"
        assert not dest.exists()

    for raw, reason in [(b"", "E_JSON_EMPTY@0"), (b'["deps"]', "E_INPUT_LIST")]:
        order.write_bytes(raw)
        assert reply(exe, *both, "--write-text", dest, failed=True)["error"] == reason
        assert not dest.exists()
    order.write_bytes('["시작","extra"]'.encode())
    missing = order.read_bytes().index(b'"extra"')
    assert reply(exe, *both, "--write-text", dest, failed=True)["error"] == f"E_INPUT_GROUP@{missing}"
    assert not dest.exists()
    for files, code in [(["main.omni"], "E_INPUT_DUPLICATE"), (["../밖.omni"], "E_INPUT_PATH"),
                        (["a.omni\n원문 b.omni"], "E_INPUT_PATH"), (["a.omapp"], "E_INPUT_PATH"),
                        (["a.lock", "b.lock"], "E_INPUT_LOCK"), (["a.lock"], "E_INPUT_LIST"),
                        (["a.ons"], "E_INPUT_LIST"), ([None], "E_INPUT_PATH")]:
        data = json.dumps({"시작": ["main.omni"], "extra": files}, ensure_ascii=False).encode()
        groups.write_bytes(data)
        if code != "E_INPUT_LIST":
            code += "@" + str(data.rindex(json.dumps(files[-1], ensure_ascii=False).encode()))
        assert reply(exe, *both, "--write-text", dest, failed=True)["error"] == code
        assert not dest.exists()


def encoded_table(rows, tab=False):
    expected = io.StringIO(newline="")
    csv.writer(expected, delimiter="\t" if tab else ",", quoting=csv.QUOTE_ALL).writerows(rows)
    return expected.getvalue().encode()


def import_table(exe, image, source, mode, rows, *, limit=None):
    from check_stream_bytes import check as publish
    tab = mode.startswith("탭")
    suffix = ".tsv" if tab else ".csv"
    entries = [mode, "표가져오기", "표가져오기완료"]
    publish(exe, image, source, source.with_suffix(suffix), encoded_table(rows, tab),
            entries, limit=limit, summary=len(rows) - 1)


def selected_columns(exe, home, importer):
    from check_stream_bytes import check as publish

    source = home / "nested.json"
    entries = ["열선별시작", "열선별", "열선별완료"]

    def options(columns, tab=False):
        spec = [f'열지정(이름:{json.dumps(name, ensure_ascii=False)},경로:{json.dumps(keys, ensure_ascii=False)},형태:"{kind}")'
                for name, keys, kind in columns]
        return ["--arg", "[" + ",".join(spec) + "]", "--arg", json.dumps(tab)]

    orders = [("주문번호", ["주문"], "string"), ("상품", ["품목", "명칭"], "string"),
              ("단가", ["품목", "단가"], "number"), ("수량", ["수"], "integer"), ("상태", ["상태"], "string")]
    table = home / "nested.csv"
    shutil.copyfile(ROOT / "examples/data/주문.json", source)
    rows = [["주문번호", "상품", "단가", "수량", "상태"], ["0001", "우유", "0.125", "3", "확정"],
            ["0002", "차", "2e-2", "4", "확정"], ["0003", "차", "9.00", "1", "취소"]]
    publish(exe, importer, source, table, encoded_table(rows), entries, options(orders), summary=3)
    settlement = home / "settle.obc"
    run(exe, "build", "--inputs", ROOT / "정산표.omapp", settlement, "--recheck-libraries")
    totals = [["구분", "상품", "건수", "합계"], ["상품", "우유", 1, "3/8"], ["상품", "차", 1, "2/25"],
              ["총합", "", 2, "91/200"]]
    publish(exe, settlement, table, home / "totals.csv", encoded_table(totals),
            ["--csv", "정산시작", "정산처리", "정산완료"], ["--arg", '"확정"'], summary=(3, "91/200"))

    # A key-only caller must not pay for a copy of each path per input chunk.
    wide = {str(n): n for n in range(68)}
    source.write_text(json.dumps([dict(wide, skip="X" * 65535)], separators=(",", ":")),
                      encoding="utf8")
    wide_spec = [("v" + k, [k], "integer") for k in wide]
    wide_rows = [[col[0] for col in wide_spec], list(wide.values())]
    publish(exe, importer, source, home / "wide-keys.csv", encoded_table(wide_rows),
            entries, options(wide_spec), limit="256KiB", summary=1)

    # Flush row one while skipping a field in row two. Resume at the correct
    # parent even when the skipped subtree contains names used by the selection.
    cols = [("표시", ["a.b", ""], "string"), ("수", ["n"], "integer"), ("참여", ["x"], "boolean")]
    head = ["표시", "수", "참여"]
    source.write_bytes(b"[]")
    publish(exe, importer, source, home / "head.csv", encoded_table([head]), entries, options(cols), summary=0)
    prefix = br'[{"a.b":{"":"null"},"n":-0,"x":false},{"skip":{"n":5,"note":"'
    prefix += b"A" * (65535 - len(prefix)) + '한🎧'.encode() + b'"},'
    tail = br'"x":true,"a\u002eb":{"":"\t\"ok\n"},"n":9007199254740993}]'
    source.write_bytes(prefix + tail)
    rows = [head, ["null", "-0", "false"], ['\t"ok\n', "9007199254740993", "true"]]
    ticket = publish(exe, importer, source, home / "select.tsv", encoded_table(rows, True),
                     entries, options(cols, True), limit="256KiB", summary=2)
    args = [importer, *entries, "--read-file", source]
    out = home / "unpublished.tsv"
    save = ["--run-memory", "256KiB", "save-stream", *args, "--out", out, "--expect", ticket]
    run(exe, *save, *options(cols[::-1], True), error="E_STREAM_STALE")
    # Changing an ignored value leaves the CSV unchanged but invalidates the input ticket.
    edited = prefix.replace(b'"n":5', b'"n":6') + tail
    source.write_bytes(edited)
    run(exe, *save, *options(cols, True), error="E_STREAM_STALE")
    assert not out.exists() and source.read_bytes() == edited
    for invalid, reason in (([], "E_SCHEMA"), (cols * 2, "E_SCHEMA"), ([("x", [], "string")], "E_COLUMN_PATH"),
                            ([("x", ["a"], "float")], "E_COLUMN_TYPE")):
        report = reply(exe, "plan-stream", *args, "--review-stream", *options(invalid))
        assert report["phase"] == "start" and report["status"] == "err" and report["plan"]["summary"] == reason

    # Fail late enough to require discarding already written temporary output.
    start = b'[{"a.b":{"":"ok"},"n":1,"x":true},' + b" " * 512
    for last, marker, kind in ((b'null', b'null', "JSON_OBJECT"), (b'{}', b'{', "CELL_MISSING"),
                               (b'{"a.b":null}', b'null', "CELL_NULL"),
                               (b'{"a.b":{"":null}}', b'null', "CELL_NULL"),
                               (b'{"a.b":{"":1}}', b'1', "CELL_TYPE"),
                               (b'{"a.b":{"":""},"n":1e0}', b'1e0', "CELL_TYPE"),
                               (b'{"a.b":{"":""},"n":1.0}', b'1.0', "CELL_TYPE"),
                               (br'{"skip":{"a":1,"\u0061":0}}', br'"\u0061"', "JSON_DUPLICATE")):
        raw = start + last + b"]"
        source.write_bytes(raw)
        before = set(home.iterdir())
        error = f"E_{kind}@{len(start)+last.index(marker)}"
        review = reply(exe, "plan-stream", *args, "--review-stream", *options(cols, True))
        assert review["status"] == "err" and review["plan"]["summary"].split(" · ")[0] == error, review
        assert review["plan"]["outputBytes"] > 0 and "ticket" not in review
        run(exe, *save, *options(cols, True), error=error)
        assert not out.exists() and set(home.iterdir()) == before and source.read_bytes() == raw
    return table


def indexed_columns(exe, home, importer, typed):
    from check_stream_bytes import check as publish

    def options(spec, tab=False):
        # Pass the configuration as a single text argument, including its JSON quotes.
        return ["--arg", json.dumps(spec, ensure_ascii=False), "--arg", json.dumps(tab)]

    entries = ["경로선별시작", "경로선별", "경로선별완료"]
    source = home / "paths.json"
    args = [importer, *entries, "--read-file", source]
    raw = (ROOT / "examples/data/경기.json").read_bytes()
    source.write_bytes(raw)
    spec = '{"경기":["string","번호"],"선두":["string","순위",1,"이름"],"기록":["json","순위"]}'
    rows = [["경기", "선두", "기록"],
            ["0001", "한강", '[{"이름":"한강","점수":2.50},{"이름":"솔","점수":null}]'],
            ["0002", "솔", '[{"이름":"솔","점수":9e-2}]']]
    table = home / "matches.csv"
    ticket = publish(exe, importer, source, table, encoded_table(rows), entries, options(spec), summary=2)
    expected = ('[{"경기":"0001","선두":"한강","기록":[{"이름":"한강","점수":2.50},{"이름":"솔","점수":null}]},'
                '{"경기":"0002","선두":"솔","기록":[{"이름":"솔","점수":9e-2}]}]' + "\n")
    publish(exe, typed, table, home / "matches.json", expected.encode(),
            ["--csv", "혼합시작", "혼합행", "혼합완료"], ["--arg", '["기록"]'], summary=(2, "2"))

    # The original key-only interface can carry a whole JSON value too.
    keys = '[열지정(이름:"기록",경로:["순위"],형태:"json")]'
    publish(exe, importer, source, home / "details.tsv", encoded_table([[r[-1]] for r in rows], True),
            ["열선별시작", "열선별", "열선별완료"], ["--arg", keys, "--arg", "true"], summary=2)
    out = home / "unpublished-paths.csv"
    save = ["save-stream", *args, "--out", out, "--expect", ticket]
    run(exe, *save, *options(spec.replace('"번호"', '"번호" ')), error="E_STREAM_STALE")
    assert source.read_bytes() == raw and not out.exists()

    # Distinguish a JSON null at the end from a missing key or an intermediate null.
    source.write_bytes(b'[{"x":null},{"x":"null"}]')
    publish(exe, importer, source, home / "nulls.csv", encoded_table([["x"], ["null"], ['"null"']]),
            ["열선별시작", "열선별", "열선별완료"],
            ["--arg", '[열지정(이름:"x",경로:["x"],형태:"json")]', "--arg", "false"], summary=2)

    # Keep "1" as an object key. Only the integer 1 selects the first array element.
    nested = '{"메모":["json",2,"1",1,""],"값":["json",2,"1",2],"수":["integer",2,"1",3]}'
    prefix = b'[[{"skip":"' + b"X" * 65524
    source.write_bytes(prefix + '한🎧"},{"1":[{"":"null"},null,-0]}]]'.encode())
    result = [["메모", "값", "수"], ['"null"', "null", "-0"]]
    publish(exe, importer, source, home / "keys.tsv", encoded_table(result, True), entries,
            options(nested, True), limit="256KiB", summary=1)

    # An index-only path has no object keys to project. Keep the selected
    # subtree, even if another column asks only for one of its members.
    source.write_bytes(b'[[{"a":2,"b":null},false],[{"a":5,"b":true},"null"]]')
    pairs = '{"row":["json",1],"part":["integer",1,"a"],"flag":["json",2]}'
    rows = [["row", "part", "flag"], ['{"a":2,"b":null}', "2", "false"],
            ['{"a":5,"b":true}', "5", '"null"']]
    publish(exe, importer, source, home / "pairs.csv", encoded_table(rows), entries, options(pairs), summary=2)
    for number, offset in (("+1", 15), ("01", 16)):
        node = f'JSON::자료(형태:"number",내용:"{number}",이름들:[],자식들:[],위치:15)'
        error = run(exe, "run", importer, "JSON::경로칸읽기", "--arg", node)
        assert 'E_JSON_NUMBER' in error and f'위치: {offset}' in error, error

    source.write_bytes(b"[]")
    for bad, reason in [('[]', 'E_SCHEMA'), ('{}', 'E_SCHEMA'), ('{"n":["json"]}', 'E_COLUMN_PATH'),
                        ('{"n":["float",1]}', 'E_COLUMN_TYPE'), ('{"n":["json",true]}', 'E_JSON_PATH'),
                        ('{"n":["json",{"a":1}]}', 'E_JSON_PATH'),
                        ('{"n":["json",1],"n":["json",2]}', 'E_JSON_DUPLICATE'),
                        *(('{"n":["json",' + n + ']}', 'E_JSON_INDEX') for n in ("0", "-1", "1.0", "1e0"))]:
        review = reply(exe, "plan-stream", *args, "--review-stream", *options(bad))
        assert review["phase"] == "start" and "ticket" not in review
        assert review["plan"]["summary"].split("@")[0] == reason, review

    # A valid earlier row has already produced bytes. No late failure may publish them.
    start = raw.rstrip()[:-1] + b"," + b" " * 512
    for last, marker, reason in [('{"번호":"3","순위":[]}', '[]', 'CELL_MISSING'),
                                 ('{"번호":"3","순위":{"1":{}}}', '{"1"', 'JSON_ARRAY'),
                                 ('{"번호":"3","순위":[null]}', 'null', 'CELL_NULL'),
                                 ('{"번호":"3","순위":[[]]}', '[]', 'JSON_OBJECT'),
                                 ('{"번호":"3","순위":[{"이름":1}]}', '1', 'CELL_TYPE'),
                                 ('{"x":{"a":1,"a":2}}', '"a":2', 'JSON_DUPLICATE')]:
        data = start + last.encode() + b"]"
        source.write_bytes(data)
        before = set(home.iterdir())
        error = f"E_{reason}@{len(start)+last.encode().index(marker.encode())}"
        review = reply(exe, "plan-stream", *args, "--review-stream", *options(spec))
        assert review["plan"]["summary"].split(" · ")[0] == error, review
        assert review["status"] == "err" and "ticket" not in review and review["plan"]["outputBytes"] > 0
        run(exe, *save, *options(spec), error=error)
        assert not out.exists() and set(home.iterdir()) == before and source.read_bytes() == data


def mixed_columns(exe, home, typed, orders):
    from check_stream_bytes import check as publish

    def job(sep):
        return [sep, "혼합시작", "혼합행", "혼합완료"]

    def select(*names):
        return ["--arg", json.dumps(names, ensure_ascii=False)]

    # Reuse the actual order projection. Keep IDs as text, including leading zeros.
    expected = ('[{"주문번호":"0001","상품":"우유","단가":0.125,"수량":3,"상태":"확정"},'
                '{"주문번호":"0002","상품":"차","단가":2e-2,"수량":4,"상태":"확정"},'
                '{"주문번호":"0003","상품":"차","단가":9.00,"수량":1,"상태":"취소"}]\n')
    publish(exe, typed, orders, home / "orders-mixed.json", expected.encode(),
            job("--csv"), select("수량", "단가"), limit="1MiB", summary=(3, "3"))

    table = home / "mixed.tsv"
    note = "한" * 10000 + '\t"\\\r\n' + "a" * 32767
    head = ["id", "data", "text", "value"]
    good = ["0001", '{"x":[true,null]}', "null", "-0"]
    rows = [head, good, ["", "null", note, "12345678901234567890.00"]]
    table.write_bytes(encoded_table(rows, True))
    expected = ('[{"id":"0001","data":{"x":[true,null]},"text":"null","value":-0},'
                '{"id":"","data":null,"text":' + json.dumps(note, ensure_ascii=False) +
                ',"value":12345678901234567890.00}]\n')
    publish(exe, typed, table, home / "mixed.json", expected.encode(), job("--tsv"),
            select("value", "data"), limit="1MiB", summary=(2, "2"))

    out = home / "invalid.json"
    args = [typed, *job("--tsv"), "--read-file", table, "--out", out]
    for names in ([], ["data", "data"], ["missing"]):
        run(exe, "plan-stream", *args, *select(*names), error="E_SCHEMA")
        assert not out.exists()
    # Report the original second column, even though it is selected last.
    options = select("value", "data")
    ticket = reply(exe, "plan-stream", *args, *options)["ticket"]
    run(exe, "save-stream", *args, "--expect", ticket, *select("value"), error="E_STREAM_STALE")
    assert not out.exists()
    for last, error in ((["id", "1 2", "", "1"], "E_JSON_ORDER@2:2"), (good[:-1], "E_ROWS_WIDTH")):
        data = encoded_table([head, good, last], True)
        table.write_bytes(data)
        run(exe, "save-stream", *args, "--expect", ticket, *options, error=error)
        assert not out.exists() and table.read_bytes() == data


def tables(exe, home, reader):
    image = home / "export.obc"
    importer = home / "import.obc"
    run(exe, "build", "--inputs", ROOT / "표내보내기.omapp", image)
    run(exe, "build", "--inputs", ROOT / "표가져오기.omapp", importer)

    orders = selected_columns(exe, home, importer)

    # Feed the reader's value into the independent writer. Numbers must keep their spelling.
    for text in ('{"":[true,false,null,"null",{},[]],"수":-12345678901234567890.00010E+003}',
                 r'{"a\"b":"\\","안":[{"x":"\n"}],"마지막":-0}', '[[1],[],[2,3]]', 'null'):
        parsed = run(exe, "run", reader, "JSON::읽기", "--arg", json.dumps(text, ensure_ascii=False))
        assert parsed.startswith("성공(")
        written = run(exe, "run", image, "JSON::쓰기", "--arg", parsed[3:-1])
        assert written.startswith("성공(") and json.loads(written[3:-1]) == text, written[:300]

    # Construct values that cannot come from a successful read.
    scalar = 'JSON::자료(형태:"null",내용:"",이름들:[],자식들:[],위치:9)'
    for kind, content, keys, children, error, pos in (
        ("number", "1,2", [], [], "NUMBER", 8), ("number", "1e+", [], [], "NUMBER", 10),
        ("boolean", "True", [], [], "SHAPE", 7), ("null", "null", [], [], "SHAPE", 7),
        ("array", "", ["x"], [scalar], "SHAPE", 7), ("string", "", [], [scalar], "SHAPE", 7),
        ("object", "", ["x"], [], "SHAPE", 7), ("other", "", [], [], "SHAPE", 7),
        ("array", "bad", [], [scalar], "SHAPE", 7),
        ("object", "bad", ["x"], [scalar], "SHAPE", 7),
        ("object", "", [], [scalar], "SHAPE", 7),
        ("object", "", ["a", "a"], [scalar, scalar], "DUPLICATE", 7),
        ("object", "", ["a", "x", "a"], [scalar]*3, "DUPLICATE", 7),
    ):
        node = (f'JSON::자료(형태:"{kind}",내용:"{content}",이름들:{json.dumps(keys)},'
                f'자식들:[{",".join(children)}],위치:7)')
        expected = f'실패(JSON::문제(이유: "E_JSON_{error}", 위치: {pos}))'
        assert run(exe, "run", image, "JSON::쓰기", "--arg", node) == expected
        if kind == "object":
            key = json.dumps(keys[0] if keys else "x")
            assert run(exe, "run", image, "JSON::찾기", "--arg", node, "--arg", key) == expected
            assert run(exe, "run", image, "JSON::필수", "--arg", node, "--arg", key,
                       "--arg", '"MISSING"') == expected
        elif kind == "array":
            assert run(exe, "run", image, "JSON::항목", "--arg", node, "--arg", "1") == expected

    # An absent key and a present JSON null must still be distinct.
    valid = f'JSON::자료(형태:"object",내용:"",이름들:["x"],자식들:[{scalar}],위치:7)'
    lookup = (exe, "run", image, "JSON::찾기", "--arg", valid, "--arg")
    assert run(*lookup, '"y"') == "성공(없음)"
    assert run(*lookup, '"x"') == (
        '성공(있음(JSON::자료(형태: "null", 내용: "", 이름들: [], 자식들: [], 위치: 9)))')

    source = home / "input.csv"

    def job(dest, separator="--csv"):
        return [image, separator, "내보내기시작", "행내보내기", "내보내기완료",
                "--read-file", source, "--out", dest]

    controls = "".join(map(chr, range(1, 32)))
    for name, rows, sep in (
        ("empty", [["값"]], "--csv"),
        ("quoted", [['열"1', '열\\2', '열\n3'], ["0012", "null", ""],
                    [controls, '한🎧"\\\r\n', 'x' * 65535 + '\t']], "--tsv"),
        ("wide", [[f"c{n}" for n in range(1024)], ["001"] * 1024], "--csv"),
        ("orders", None, "--csv"),
    ):
        if rows is None:
            shutil.copyfile(ROOT / "src/tools/주문금액.csv", source)
            with source.open(encoding="utf8", newline="") as f:
                rows = list(csv.reader(f))
        else:
            with source.open("w", encoding="utf8", newline="") as f:
                csv.writer(f, delimiter="\t" if sep == "--tsv" else ",").writerows(rows)
        dest = home / (name + ".json")
        args = job(dest, sep)
        before = digest(source)
        review = reply(exe, "plan-stream", *args)
        assert review["plan"]["summary"] == str(len(rows) - 1) and not dest.exists()
        for action in ("save-stream", "verify-stream"):
            assert reply(exe, action, *args, "--expect", review["ticket"])["plan"] == review["plan"]
        expected = [list(zip(rows[0], row, strict=True)) for row in rows[1:]]
        assert json.loads(dest.read_bytes(), object_pairs_hook=list) == expected
        assert digest(source) == before and digest(dest) == review["plan"]["outputSha256"]
        if len(rows) > 1:
            import_table(exe, importer, dest, "탭시작" if sep == "--tsv" else "쉼표시작", rows)

    source.write_bytes(b"a\n1\n")
    existing = home / "existing.json"
    ticket = reply(exe, "plan-stream", *job(existing))["ticket"]
    existing.write_bytes(b"original")
    run(exe, "save-stream", *job(existing), "--expect", ticket, error="E_STREAM_EXISTS")
    assert existing.read_bytes() == b"original"
    dest = home / "refused.json"
    ticket = reply(exe, "plan-stream", *job(dest))["ticket"]
    source.write_bytes(b"a\n2\n")
    run(exe, "save-stream", *job(dest), "--expect", ticket, error="E_STREAM_STALE")
    assert not dest.exists()
    for raw, error in ((b"a,a\n1,2\n", "E_SCHEMA"), (b"a,\n1,2\n", "E_SCHEMA"),
                       (b"a,b\n1,2\n3\n", "E_ROWS_WIDTH")):
        source.write_bytes(raw)
        run(exe, "plan-stream", *job(dest), error=error)
        assert not dest.exists() and source.read_bytes() == raw

    # Preserve number spellings and types, binding later keys by name, not position.
    data = home / "values.json"
    data.write_bytes(('[{"열":"null","x":null,"amount":-12345678901234567890.00010E+003,"nested":[true,{"a":false}]},'
                      '{"x":"null","amount":-0,"nested":{"nested":[{},[]]},"열":null}]').encode())
    rows = [["열", "x", "amount", "nested"],
            ['"null"', 'null', '-12345678901234567890.00010E+003', '[true,{"a":false}]'],
            ['null', '"null"', '-0', '{"nested":[{},[]]}']]
    typed = home / "typed.obc"
    run(exe, "build", "--inputs", ROOT / "자료내보내기.omapp", typed)
    mixed_columns(exe, home, typed, orders)
    indexed_columns(exe, home, importer, typed)
    for mode, sep, extension in (("쉼표자료시작", "--csv", ".csv"), ("탭자료시작", "--tsv", ".tsv")):
        import_table(exe, importer, data, mode, rows)
        # Header order from the first object, preserving every number token.
        table = data.with_suffix(extension)
        dest = home / (mode + ".json")
        args = [typed, sep, "내보내기시작", "자료행내보내기", "내보내기완료",
                "--read-file", table, "--out", dest]
        original = digest(table)
        plan = reply(exe, "plan-stream", *args)
        assert plan["plan"]["summary"] == "2" and not dest.exists()
        for action in ("save-stream", "verify-stream"):
            assert reply(exe, action, *args, "--expect", plan["ticket"])["plan"] == plan["plan"]
        assert digest(table) == original
        assert dest.read_bytes() == (
            '[{"열":"null","x":null,"amount":-12345678901234567890.00010E+003,"nested":[true,{"a":false}]},'
            '{"열":null,"x":"null","amount":-0,"nested":{"nested":[{},[]]}}]\n').encode()

    # Each cell starts with a clean reader, even when adjacent objects repeat keys.
    source = home / "cells.csv"
    dest = home / "cells.json"
    args = [typed, "--csv", "내보내기시작", "자료행내보내기", "내보내기완료", "--read-file", source]

    def cells(rows):
        with source.open("w", encoding="utf8", newline="") as f:
            csv.writer(f, quoting=csv.QUOTE_ALL).writerows(rows)

    head = ['a"b', '값']
    good = ['{"x":true}', ' \n{"x":"한\\uAE00"}\t']
    cells([head, good, ['false', '""']])
    ticket = reply(exe, "plan-stream", *args, "--out", dest)["ticket"]
    run(exe, "save-stream", *args, "--out", dest, "--expect", ticket)
    assert dest.read_bytes() == ('[{"a\\"b":{"x":true},"값": \n{"x":"한\\uAE00"}\t},'
                                 '{"a\\"b":false,"값":""}]\n').encode()
    dest = home / "partial.json"
    ticket = reply(exe, "plan-stream", *args, "--out", dest)["ticket"]
    for value, error in (("", "E_JSON_EMPTY@2:0"), ("1 2", "E_JSON_ORDER@2:2"),
                         ('"한글","extra":0', "E_JSON_ORDER@2:8"),
                         (r'{"한":0,"\ud55c":1}', "E_JSON_DUPLICATE@2:9"),
                         ('"' + "한🎧" * 4000 + '\x1f\t"', "E_JSON_CONTROL@2:28001"),
                         ("01", "E_JSON_NUMBER@2:1")):
        cells([head, good, ["null", value]])
        before, original = set(home.iterdir()), digest(source)
        review = reply(exe, "plan-stream", *args, "--review-stream")
        assert review["status"] == "err" and review["phase"] == "step" and "ticket" not in review
        assert review["plan"]["summary"] == error and review["plan"]["failure"]["record"] == 3, review
        run(exe, "save-stream", *args, "--out", dest, "--expect", ticket, error=error)
        assert not dest.exists() and set(home.iterdir()) == before and digest(source) == original

    header = [f"c{i}" for i in range(1024)]
    values = ["null", '"한글"', "23.50"] * 341 + ["null"]
    wide = ['"' + "a" * 64 + '"'] * len(header)
    cells([header, values, wide])
    cli = [exe, "--run-memory", "1MiB"]
    plan = reply(*cli, "plan-stream", *args, "--out", dest)
    run(*cli, "save-stream", *args, "--out", dest, "--expect", plan["ticket"])
    expected = ",".join(f'"{k}":{v}' for k, v in zip(header, values, strict=True))
    second = ",".join(f'"{k}":{v}' for k, v in zip(header, wide, strict=True))
    assert dest.read_bytes() == ("[{" + expected + "},{" + second + "}]\n").encode()

    dest = home / "long-cell.json"
    text = "a" * 65535
    cells([["v"], ['"' + text + '"']])
    plan = reply(*cli, "plan-stream", *args, "--out", dest)
    run(*cli, "save-stream", *args, "--out", dest, "--expect", plan["ticket"])
    assert dest.read_bytes() == ('[{"v":"' + text + '"}]\n').encode()

    # Equal byte budgets with occasional and dense escapes. Nested values keep
    # their original escape spellings even though validation decodes the text.
    for i, value in enumerate(['a'*32767 + '\\' + 'a'*32767, {'x': ('a'*62 + '\\')*1024}, '\\'*6500]):
        cell = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        cells([["v"], [cell]])
        out = home / f"escaped-{i}.json"
        plan = reply(*cli, "plan-stream", *args, "--out", out)
        for action in ("save-stream", "verify-stream"):
            run(*cli, action, *args, "--out", out, "--expect", plan["ticket"])
        assert out.read_bytes() == ('[{"v":' + cell + '}]\n').encode()

    # The retained state may include the unfinished record, never the whole array.
    # Later rows can span chunks and switch back and forth between column orders.
    many = home / "players.json"
    rows = [["이름", "점수"]] + [["한🎧" + str(i), str(-i)] for i in range(1024)]
    records = [dict(zip(rows[0], values)) for values in rows[1:]]
    records[1::2] = [dict(reversed(list(row.items()))) for row in records[1::2]]
    many.write_bytes(json.dumps(records, separators=(",", ":")).encode())
    import_table(exe, importer, many, "쉼표시작", rows, limit="1MiB")

    # Every cell is distinct. Repeated linear lookups used to exhaust the step budget.
    columns = [f"c{i}" for i in range(1024)]
    first, second = list(range(1024)), list(range(-1, -1025, -1))
    records = [dict(zip(columns, first)), dict(zip(columns[::-1], second[::-1]))]
    wide = home / "reverse.json"
    wide.write_text(json.dumps(records), encoding="utf8")
    import_table(exe, importer, wide, "쉼표자료시작", [columns, first, second])

    # Match by the original names, including after an unchanged prefix.
    # Reversal alone cannot detect using a permutation in the wrong direction.
    columns = [f"소리트랙_{i}" for i in range(2048)]
    order = columns[:75] + columns[221:] + columns[75:221]
    first = dict(zip(columns, range(2048), strict=True))
    second = {key: -1-first[key] for key in order}
    third = {key: 2*first[key] for key in reversed(columns)}
    rotated = home / "rotated.json"
    rotated.write_text(json.dumps([first, second, third], ensure_ascii=False), encoding="utf8")
    import_table(exe, importer, rotated, "탭자료시작",
                 [columns, *[[row[k] for k in columns] for row in (first, second, third)]],
                 limit="8MiB")

    # A key may be complete before its value. Include a nested open object,
    # and close two rows in the same chunk. Never publish the inner object as a row.
    prefix = b'[{"first":0,"second":null,"last":true},{"last":'
    nested = '{"text":"' + '한' * 200 + '","n":[-0.01e3,null]}'
    split = home / "split.json"
    split.write_bytes(prefix.rjust(512) + nested.encode() +
                      b',"first":1.20,"second":"null"},{"second":{},"last":2,"first":[]}]')
    import_table(exe, importer, split, "쉼표자료시작",
                 [["first", "second", "last"], ["0", "null", "true"],
                  ["1.20", '"null"', nested], ["[]", "{}", "2"]])

    # Unchanged column order needs no additional name index.
    narrow = home / "same.json"
    records = [{f"k{i}": str(v) for i, v in enumerate(values)}
               for values in (range(80), range(-1, -81, -1))]
    narrow.write_text(json.dumps(records, separators=(",", ":")), encoding="utf8")
    import_table(exe, importer, narrow, "쉼표시작",
                 [list(records[0]), *[list(row.values()) for row in records]], limit="224KiB")

    args = [importer, "쉼표시작", "표가져오기", "표가져오기완료", "--read-file", data]
    for raw, error in (
        (b" {}", "E_JSON_ARRAY@1"), (b"[]", "E_SCHEMA"), (b"[{}]", "E_SCHEMA@1"),
        (b'[{"":""}]', "E_SCHEMA@1"), (b'[{"x":""},{"x":"","y":""}]', "E_SCHEMA@10"),
        (b"[[]]", "E_JSON_OBJECT@1"), (b'[{"x":""},{"y":""}]', "E_SCHEMA@10"),
        ('[{"열":null}]'.encode(), "E_CELL_TYPE@8"),
    ):
        data.write_bytes(raw)
        review = reply(exe, "plan-stream", *args, "--review-stream")
        assert review["status"] == "err" and "ticket" not in review
        assert review["plan"]["summary"] == error, review

    # Damage a later chunk after approval. No partial output may escape staging.
    good = b"[" + '{"a":"한"},'.encode() * 80 + b'{"a":""}]'
    data.write_bytes(good)
    ticket = reply(exe, "plan-stream", *args)["ticket"]
    out = home / "partial.csv"
    # The header order determines the first bad cell. A late schema or
    # syntax error still takes precedence over the earlier invalid values.
    prefix = b'[{"A":"","B":"","C":""},'
    reordered = prefix + b'{"B":0,"C":true,' + b' ' * 520 + b'"A":null'
    for raw, error in ((good[:-1], f"E_JSON_END@{len(good)-1}"),
                       (good[:-2] + br',"\u0061":""}]', f"E_JSON_DUPLICATE@{len(good)-1}"),
                       (reordered + b'}]', f"E_CELL_TYPE@{reordered.index(b'null')}"),
                       (reordered.replace(b'"A":null', b'"D":null') + b'}]', f"E_SCHEMA@{len(prefix)}"),
                       (reordered + br',"\u0041":0}]', f"E_JSON_DUPLICATE@{len(reordered)+1}")):
        data.write_bytes(raw)
        before = set(home.iterdir())
        review = reply(exe, "plan-stream", *args, "--review-stream")
        assert review["status"] == "err" and review["plan"]["summary"] == error, review
        assert review["plan"]["outputBytes"] > 0 and "ticket" not in review
        run(exe, "save-stream", *args, "--out", out, "--expect", ticket, error=error)
        assert not out.exists() and set(home.iterdir()) == before and data.read_bytes() == raw


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", required=True, type=Path)
    compiler = cli.parse_args().exe.resolve(strict=True)
    with TemporaryDirectory() as directory:
        first = build_composer(compiler, Path(directory))
        builder = composed_app(compiler, first, "입력조합", reference=first)
        reader = session(compiler, Path(directory), composed_app(compiler, builder, "data/세션설정"))
        lists(compiler, Path(directory), builder)
        tables(compiler, Path(directory), reader)
    print("JSON · 세션 설정, 제작 기록 복원, 중첩 주문 정산, 배열 순번과 객체 키, 자료와 CSV·TSV 왕복")
