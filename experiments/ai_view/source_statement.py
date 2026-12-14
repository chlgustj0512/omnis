"""Read selected logical statements from exactly the bytes indexed by the Omnis source reader."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

from omnis_view import EXE, ROOT


READER = ROOT/"src/bootstrap/원문위치.omni"


def parse_address(text):
    pieces = text.split("-")
    if (len(pieces)>16 or any(not re.fullmatch(r"[1-9][0-9]{0,6}", p) or int(p)>1_000_000 for p in pieces)):
        raise ValueError("구조번호는 1부터 1,000,000까지의 수를 최대 16개 이어 씁니다.")
    return tuple(map(int,pieces))


def locate_many(source, selectors, expected=None):
    addresses = [parse_address(selector) for selector in selectors]
    if not addresses:
        raise ValueError("조회할 구조번호를 하나 이상 지정하세요.")
    wanted = set(addresses)
    single = len(addresses) == 1
    if expected is not None and not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("기준 원문 지문은 소문자 16진수 64자리입니다.")
    with tempfile.TemporaryDirectory() as directory:
        snapshot = Path(directory)/"source.omni"
        digest=sha256()
        with source.open("rb") as original, snapshot.open("xb") as copy:
            while block := original.read(65536):
                copy.write(block)
                digest.update(block)
        receipt = {"sourceSha256":digest.hexdigest()}
        if single:
            receipt["path"] = selectors[0]
        else:
            receipt["paths"] = selectors
        if expected is not None and expected!=receipt["sourceSha256"]:
            return {**receipt, "status":"stale"}, 1
        proc = subprocess.run([EXE, "fold-file", READER, "원문::시작", "원문::읽기", "원문::완료",
                               "--read-file", snapshot, "--require-ok"], capture_output=True)
        if proc.returncode not in (0,1):
            raise RuntimeError(proc.stderr.decode("utf8","replace").strip() or f"실행기 종료값 {proc.returncode}")
        root = json.loads(proc.stdout)["root"]
        if proc.returncode == 1:
            if root["tag"] != "err":
                raise ValueError("예상한 오류 응답 형식이 아닙니다.")
            err = root["payload"]["fields"]
            return {**receipt, "status":"error", "code":err["code"]["value"],
                    "byteOffset":int(err["byteOffset"]["value"]), "line":int(err["line"]["value"])}, 2
        if root["tag"] != "ok":
            raise ValueError("예상한 성공 응답 형식이 아닙니다.")
        found = {}
        with snapshot.open("rb") as data:
            for entry in root["payload"]["fields"]["rows"]["list"]:
                fields = entry["fields"]
                pos = fields["position"]["fields"]
                address = tuple(int(n["value"]) for n in pos["path"]["list"])
                if address not in wanted:
                    continue
                begin,end = (int(pos[k]["value"]) for k in ("begin","end"))
                data.seek(begin)
                raw = data.read(end-begin)
                if len(raw)!=end-begin:
                    raise ValueError("원문 구간의 길이가 다릅니다.")
                result = {"status":"found","line":int(pos["line"]["value"]),
                          "byteRange":[begin,end],"text":raw.decode("utf8")}
                parent = fields["parentAt"]
                if parent["tag"]=="some":
                    result["parent"]={"kind":"statement","path":"-".join(map(str,address[:-1])),
                                      "numberAt":int(parent["payload"]["value"])}
                else:
                    result["parent"]={"kind":"none"}
                found[address] = result
                if len(found) == len(wanted):
                    break
        code = int(len(found) != len(wanted))
        if single:
            return {**receipt, **found.get(addresses[0], {"status":"missing"})}, code
        rows = [{"path":label, **found.get(address, {"status":"missing"})}
                for label, address in zip(selectors, addresses, strict=True)]
        return {"sourceSha256":receipt["sourceSha256"],"status":"batch","statements":rows}, code


def locate(source, selector, expected=None):
    return locate_many(source, [selector], expected)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("path", nargs="+")
    view = p.add_mutually_exclusive_group()
    view.add_argument("--tokens",action="store_true",help="낱말, 문장 종류와 선언 이름을 함께 확인")
    view.add_argument("--declaration",action="store_true",help="문장 종류와 선언 이름·위치만 확인")
    p.add_argument("--expect-sha256",help="조회할 원문 바이트의 지문")
    args=p.parse_args()
    try:
        if args.tokens or args.declaration:
            from source_tokens import inspect_many
            answer, code = inspect_many(args.source,args.path,args.expect_sha256,declaration_only=args.declaration)
        else:
            answer, code = locate_many(args.source,args.path,args.expect_sha256)
    except (OSError, ValueError, RuntimeError) as exc:
        p.exit(2,f"{exc}\n")
    print(json.dumps(answer,ensure_ascii=False,separators=(",",":")))
    raise SystemExit(code)
