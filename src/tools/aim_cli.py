"""Offline examples or a bounded JSON-lines session. Host-owned pins and paths only."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import mkdtemp

from aim_review import AimReview, Reject, fingerprint, parse, encoded
from public_review import TURNS

HERE = Path(__file__).resolve().parent


def load(home, key):
    pins = json.loads((home / "pins.json").read_bytes())
    profile = pins["projects"][key]
    exe, lib, witness = (home / name for name in ("omnis.exe", "목표.obc", "갈림.obc"))
    app = home / profile["app"]
    examples = home / profile["examples"]
    for f in (exe, lib, witness, app, examples):
        if f.parent != home or fingerprint(f) != pins["files"][f.name]:
            raise Reject("E_EVIDENCE_FILE")
    work = Path(mkdtemp(prefix="검토-", dir=home))
    return AimReview(exe, lib, witness, app, profile["revision"], examples, pins["files"][examples.name], work)


def serve(editor, reader, writer):
    """One request per line. Only the host sees the destination on disk."""
    def emit(obj):
        print(encoded(obj), file=writer, flush=True)
    for i in range(TURNS):
        schema = editor.schema()
        emit(dict(turn=i+1, schema=schema))
        line = reader.readline(65537)
        if not line:
            emit(dict(status="closed"))
            return
        if len(line) > 65536:
            emit(dict(status="closed", error="E_LINE_SIZE"))
            return
        action = parse(line, schema)
        try:
            if not action:
                raise Reject("E_TOOL")
            reply = editor.act(action)
        except Reject as err:
            emit(dict(error=str(err)))
            continue
        if editor.closed:
            emit(dict(status="copy" if editor.engine.saved else "ask", result=reply))
            return
        emit(dict(result=reply))
    emit(dict(status="limit"))


def demo(home):
    print("옴니스   /   예시로 수정안 찾기\n")
    print("1  테라스에 사람이 있으면 인원과 무관하게 일행당 500원")
    print("2  창가 자리에 예약 표시를 붙이고 조명도 켜기")
    key = input("실습 번호를 입력하세요. Enter를 누르면 종료합니다.  ").strip()
    if key not in ("1", "2"):
        return
    editor = load(home, key)
    view = editor.act({"tool":"list"})
    goals = ([dict(cases=[4,6], value="500")] if key == "1"
             else [dict(cases=[4], value="예약"),dict(cases=[6], value="true")])
    wanted = {i:g["value"] for g in goals for i in g["cases"]}
    def show(v):
        return {"":"빈 글자", "false":"꺼짐", "true":"켜짐"}.get(v,v)
    print("\n입력별로 확인할 결과")
    for number, name, args, kind, before in view["예시"]:
        after = show(wanted[number]) if number in wanted else "유지"
        print(f"  {number}   {name}({', '.join(args)})   {show(before)} → {after}")
    print("\n사본에서 실행하고 있습니다.", flush=True)
    found = editor.act(dict(tool="seek", goals=goals))
    choices = found["후보"]
    print(f"검사한 안 {found['검토수']}개   /   모든 예시에 맞는 안 {len(choices)}개")
    print("두 결과가 같은 경우에도 바꾸는 위치는 다를 수 있습니다.")
    for choice in choices:
        print(f"\n후보 {choice['candidate']}")
        for n in choice["sites"]:
            _, name, path, order, _, old, uses = view["위치"][n-1]
            print(f"  {name}   문장 {path}   {order}번째 값   현재 {show(old)}")
    if not choices:
        return
    print("\n공개 예시만 확인했습니다. 다른 입력의 동작이나 의도까지 보장하지 않습니다.")
    num = input("새 사본으로 만들 후보 번호를 입력하세요. Enter를 누르면 취소합니다.  ").strip()
    if num not in {str(c["candidate"]) for c in choices}:
        print("저장하지 않았습니다.")
        return
    proof = editor.act(dict(tool="apply", candidate=int(num)))
    print(f"사본 확인 완료  {editor.destination}")
    print(f"판본  {proof['revision']}")


def main():
    command = argparse.ArgumentParser(description="예시로 수정안 찾기")
    command.add_argument("--json", metavar="PROJECT", help="고정한 프로젝트 번호로 한 번의 대화를 엽니다.")
    options = command.parse_args()
    try:
        if options.json is None:
            demo(HERE)
        else:
            serve(load(HERE, options.json), sys.stdin, sys.stdout)
    except EOFError:
        return 1
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print(str(error) if isinstance(error, Reject) else "E_PROJECT", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
