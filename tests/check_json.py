"""Exercise Omnis JSON from a game setup and the actual compiler build receipt."""
import argparse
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


def session(exe, home):
    image, source = home / "session.obc", home / "session.json"
    run(exe, "build", "--inputs", ROOT / "세션설정.omapp", image)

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
    players = [{"이름": "A", "점수": n} for n in range(4096)]
    raw = json.dumps({"이름": "하나", "인원": 125, "사용자": players}, ensure_ascii=False).encode()
    full = read(raw, "세션완료", options=("--run-memory", "16MiB"))
    assert read(raw, "세션선별완료", selected=True, options=("--run-memory", "8MiB")) == full


def lists(exe, home):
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
    bad, dest = home / "bad.json", home / "bad.omapp"
    for path in ("../outside.omni", "a.omni\n원문 injected.omni", "/outside.omni", "a\\b.omni"):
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


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", required=True, type=Path)
    compiler = cli.parse_args().exe.resolve(strict=True)
    with TemporaryDirectory() as directory:
        session(compiler, Path(directory))
        lists(compiler, Path(directory))
    print("JSON · 세션 설정, 누락과 null, 조각 경계, 제작 기록에서 생성기·검사기 입력 복원")
