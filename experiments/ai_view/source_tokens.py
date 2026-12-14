"""Inspect one numbered statement using the Omnis bootstrap lexer."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

from source_statement import EXE, ROOT, locate_many


MODULE = ROOT / "src/bootstrap/lex"
PARTS = ("이름정규화.omni", "낱말.omni", "선언이름.omni", "파일입력.omni", "문장종류.omni", "유니코드표.omni")
ENTRIES = ["글자분석::시작", "글자분석::읽기", "글자분석::완료"]


def source_bytes():
    return b"\n".join((MODULE / name).read_bytes() for name in PARTS)


def unbox(value):
    if "fields" in value:
        return {key:unbox(item) for key,item in value["fields"].items()}
    if "list" in value:
        return [unbox(item) for item in value["list"]]
    if value.get("tag") == "none":
        return None
    if value.get("tag") == "some":
        return unbox(value["payload"])
    return int(value["value"]) if value["type"] == "integer" else value["value"]


def body_check(tool, body_path, offset=0, line=1, exe=EXE):
    proc = subprocess.run([exe,"fold-file",tool,*ENTRIES,"--read-file",body_path,"--require-ok"],
                          capture_output=True,timeout=120)
    if proc.returncode == 3 and re.search(rb'\bE_RESOURCE\b',proc.stderr):
        return {"status":"error","code":"E_RESOURCE","stage":"lexer-runtime"}
    if proc.returncode not in (0,1):
        raise RuntimeError(proc.stderr.decode("utf8","replace").strip() or f"실행기 종료값 {proc.returncode}")
    root = json.loads(proc.stdout)["root"]
    value = unbox(root["payload"])
    if proc.returncode:
        assert root["tag"] == "err"
        return {"status":"error","code":value["code"],"byteOffset":offset+value["byteOffset"],
                "line":line-1+value["line"]}
    assert root["tag"] == "ok"
    tokens = []
    for token in value["tokens"]:
        tokens.append({"kind":token["kind"], "begin":offset+token["begin"], "end":offset+token["end"],
                       "line":line-1+token["line"], "value":"".join(map(chr,token["spelling"]))})
    name = value["declared"]
    if name is not None:
        name = {"begin":offset+name["begin"],"end":offset+name["end"],"value":"".join(map(chr,name["spelling"]))}
    return {"status":"found","kind":value["kind"],"headEnd":offset+value["end"],"declared":name,"tokens":tokens}


def inspect_row(row, tool, body, declaration_only=False):
    selector = row["path"]
    original = row["text"].encode()
    prefix = re.match(rb"[ \t\r]*" + re.escape(selector.encode()) + rb"(?=[ \t\r])", original)
    if prefix is None:
        raise ValueError("선택한 원문과 구조번호가 일치하지 않습니다.")
    start, _ = row["byteRange"]
    offset = start + prefix.end()
    body.write_bytes(original[prefix.end():])
    result = body_check(tool,body,offset,row["line"])
    if result.get("stage") == "lexer-runtime":
        return {"path":selector,"statementLine":row["line"],"byteRange":row["byteRange"],
                **({"sourceSha256":row["sourceSha256"]} if "sourceSha256" in row else {}), **result}
    if declaration_only:
        receipt = {key:row[key] for key in ("sourceSha256","path","line","byteRange") if key in row}
        if result["status"] == "error":
            return {**receipt,**result}
        return {**receipt,"status":"found","kind":result["kind"],"declared":result["declared"]}
    if result["status"] == "found":
        for token in result["tokens"]:
            token["raw"] = original[token["begin"]-start:token["end"]-start].decode()
    return {**row,**result}


def inspect_many(path, selectors, expected=None, *, declaration_only=False):
    lookup, code = locate_many(path,selectors,expected)
    if lookup["status"] not in ("found","batch"):
        return lookup,code
    with tempfile.TemporaryDirectory() as folder:
        tool = Path(folder) / "낱말.omni"
        tool.write_bytes(source_bytes())
        body = Path(folder) / "문장"
        if lookup["status"] == "found":
            result = inspect_row(lookup,tool,body,declaration_only)
            return result, (0 if result["status"] == "found" else 2)
        rows = []
        examined = {}
        for row in lookup["statements"]:
            address = row["path"]
            if row["status"] == "found" and address not in examined:
                examined[address] = inspect_row(row,tool,body,declaration_only)
            result = examined.get(address, row)
            if result["status"] == "error":
                code = 2
            rows.append(result)
        return {**lookup,"statements":rows},code


def inspect(path, selector, expected=None):
    return inspect_many(path, [selector], expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("path")
    parser.add_argument("--expect-sha256")
    args = parser.parse_args()
    try:
        answer, exit_code = inspect(args.source,args.path,args.expect_sha256)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(2,f"{exc}\n")
    print(json.dumps(answer,ensure_ascii=False,separators=(",",":")))
    raise SystemExit(exit_code)
