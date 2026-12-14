"""Run the Omnis expression reader on UTF-8 text or on one numbered source statement."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

from source_statement import EXE, ROOT, locate_many
from source_tokens import source_bytes, unbox


PARTS = ("식구조", "식표기", "식항", "식읽기", "내장호출", "식자료형", "문장의식")


def parser_source():
    directory = ROOT / "src/bootstrap/expr"
    return b"\n".join([source_bytes(), *((directory / (name + ".omni")).read_bytes() for name in PARTS)])


def parse_file(parser, body, *, statement=False, offset=0, line=1, exe=EXE):
    finish = "글자분석::문장식완료" if statement else "글자분석::식완료"
    p = subprocess.run([exe,"fold-file",parser,"글자분석::시작","글자분석::읽기",finish,
                        "--read-file",body,"--require-ok"],capture_output=True,timeout=120)
    if p.returncode == 3 and re.search(rb"\bE_RESOURCE\b",p.stderr):
        return {"status":"error","code":"E_RESOURCE","stage":"reader-runtime"}
    if p.returncode not in (0,1):
        raise ValueError(p.stderr.decode("utf8","replace").strip() or f"실행기 종료값 {p.returncode}")
    root = json.loads(p.stdout)["root"]
    value = unbox(root["payload"])
    if root["tag"] == "err":
        return {"status":"error","code":value["code"],"byteOffset":offset+value["byteOffset"],
                "line":line-1+value["line"]}
    if root["tag"] != "ok":
        raise ValueError("식 판독기가 결과를 반환하지 않았습니다.")
    raw = body.read_bytes()
    for t in value["tokens"]:
        t["raw"] = raw[t["begin"]:t["end"]].decode()
        t["value"] = "".join(map(chr,t.pop("spelling")))
        t["begin"] += offset
        t["end"] += offset
        t["line"] += line-1
    return {"status":"parsed",**value}


def inspect(path=None, selector=None, *, expression=None, expected=None, exe=EXE, parser=None):
    offset, line, receipt = 0, 1, {}
    if expression is None:
        row, code = locate_many(path,[selector],expected)
        if code or row["status"] != "found":
            return row,code
        receipt = {k:row[k] for k in ("sourceSha256","path","byteRange")}
        original = row["text"].encode()
        prefix = re.match(rb"[ \t\r]*"+re.escape(selector.encode())+rb"(?=[ \t\r])",original)
        if prefix is None:
            raise ValueError("원문과 구조번호가 일치하지 않습니다.")
        raw = original[prefix.end():]
        offset, line = row["byteRange"][0]+prefix.end(), row["line"]
    else:
        raw = expression.encode()
    with tempfile.TemporaryDirectory() as folder:
        body = Path(folder)/"원문"
        if parser is None:
            parser = Path(folder)/"식.omni"
            parser.write_bytes(parser_source())
        body.write_bytes(raw)
        result = parse_file(parser,body,statement=expression is None,offset=offset,line=line,exe=exe)
    return {**receipt,**result}, (0 if result["status"]=="parsed" else 2)


def replacement_labels(tree):
    """Byte offsets of named replacements in record.copy, excluding their value expressions."""
    nodes,tokens=tree["nodes"],tree["tokens"]
    labels=set()
    for node in nodes:
        if node["kind"]=="call":
            head,*args=node["children"]
            if nodes[head-1]["kind"]=="builtin" and nodes[head-1]["op"]=="copy":
                for child in args[1:]:
                    arg=nodes[child-1]
                    if arg["kind"]=="argument":
                        labels.add(tokens[arg["first"]-1]["begin"])
    return labels


def reference_facts(tree, statement, *, first_site=0):
    """Translate surface edges to the existing binder's syntax-only input protocol."""
    sites, synthetic, rows = first_site,0,[]
    tokens, nodes = tree["tokens"],tree["nodes"]
    short = {"있음","some","없음","none","성공","ok","실패","err","확인","confirmed",
             "미확인","모름","unknown_value","전파","propagate","execution_failed","실행실패","stopped","작업중단"}

    def site(node, role, owner=0):
        nonlocal sites
        sites += 1
        first, name = tokens[node["first"]-1],tokens[node["mark"]-1]
        id_token = node["idToken"]
        uid = tokens[id_token-1]["value"].lower() if id_token else None
        # A qualified call starts at its module and ends at the declaration name.
        qualifier = first["value"] if node["first"] != node["mark"] else None
        label_end = tokens[id_token-3 if id_token else node["last"]-1]["end"]
        builtin = (not qualifier and name["kind"]=="name" and
                   ((role=="call" and name["value"] in short) or
                    (role=="read" and name["value"] in {"none","없음","미확인","모름","unknown_value"})))
        rows.append(["use",statement,sites,first["begin"],label_end,tokens[node["last"]-1]["end"],
                     role,name["value"],uid,qualifier,int(builtin),owner])
        return sites

    def walk(number, depth=0):
        nonlocal synthetic
        if depth > 128:
            raise ValueError("E_RESOURCE 식의 참조 검사 깊이 한도를 넘었습니다.")
        node = nodes[number-1]
        while node["kind"] == "group":
            node = nodes[node["children"][0]-1]
        children, kind = node["children"],node["kind"]
        if kind == "name":
            return site(node,"read")
        if kind == "field":
            receiver = walk(children[0],depth+1)
            return site(nodes[children[1]-1],"field",receiver)
        if kind == "call":
            head = nodes[children[0]-1]
            copy = head["kind"]=="builtin" and head["op"]=="copy"
            owner = site(head,"call") if head["kind"]=="name" else 0
            single = 0
            for i,child in enumerate(children[1:]):
                arg = nodes[child-1]
                if arg["kind"]=="argument":
                    label, child = arg["children"]
                    site(nodes[label-1],"field" if copy else "argument",owner)
                    walk(child,depth+1)
                else:
                    single = walk(child,depth+1)
                    if copy and i==0:
                        owner = single
            name = tokens[head["mark"]-1]
            if head["kind"]=="builtin" and head["op"]=="propagate" and single:
                synthetic -= 1
                rows.append(["derive",statement,synthetic,single])
                return synthetic
            if (len(children)==2 and owner and single and head["kind"]=="name" and not head["idToken"]
                    and head["first"]==head["mark"] and name["kind"]=="name" and name["value"] in {"전파","propagate"}):
                rows.append(["derive",statement,owner,single])
            return owner
        for child in children:
            walk(child,depth+1)
        return 0

    walk(tree["root"])
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path,nargs="?")
    p.add_argument("statement",nargs="?")
    p.add_argument("--expr")
    p.add_argument("--expect-sha256")
    args = p.parse_args()
    if (args.expr is None and (args.source is None or args.statement is None)) or (
            args.expr is not None and any(x is not None for x in (args.source,args.statement,args.expect_sha256))):
        p.error("원문 파일과 문장 번호 또는 --expr 식을 지정하세요.")
    try:
        value,code = inspect(args.source,args.statement,expression=args.expr,expected=args.expect_sha256)
    except (ValueError,OSError,RuntimeError) as exc:
        p.exit(2,str(exc)+"\n")
    print(json.dumps(value,ensure_ascii=False,separators=(",",":")))
    raise SystemExit(code)
