"""Compare two read-only projections at the public source_statement entry point."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from review_source_batch import wire
from review_source_layout import Counts, ROOT, lookup
from test_source_lexer import NAMES


def main():
    counts = Counts()
    result = {"modelCalls":0, "scope":"serialized JSON requests and replies, each counted separately",
              "task":"read the kind and declared name span at three known addresses", "cases":{}}
    paths = ["2","2-1","2-3"]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as directory:
        path = Path(directory)/NAMES.name
        for size in (2,32,97):
            extra = "".join(f"\n{i} function f{i}\n{i}-1 output integer\n{i}-2 return {i}\n" for i in range(3,size+1))
            path.write_bytes(NAMES.read_bytes() + extra.encode())
            digest = sha256(path.read_bytes()).hexdigest()
            views = {}
            costs = {}
            for view in ("tokens","declaration"):
                request = {"tool":"source_statement","file":path.name,"paths":paths,"view":view,
                           "expectSha256":digest}
                answer = lookup(path,*paths,"--"+view,"--expect-sha256",digest).decode().rstrip("\r\n")
                views[view] = json.loads(answer)
                query, reply = counts(wire(request)), counts(answer)
                costs[view] = {"request":query,"reply":reply,"total":{k:v+reply[k] for k,v in query.items()}}
            full, short = views["tokens"], views["declaration"]
            assert full["sourceSha256"] == short["sourceSha256"] == digest
            assert full["status"] == short["status"] == "batch"
            for row, chosen, label in zip(full["statements"],short["statements"],paths,strict=True):
                assert chosen.keys() == {"path","line","byteRange","status","kind","declared"}
                assert chosen == {k:row[k] for k in chosen} and chosen["path"] == label
            decls = [r["declared"] for r in short["statements"]]
            assert decls[0]["value"] == "Café" and decls[1]["value"] == "함수" and decls[2] is None
            for d, raw in zip(decls[:2],['"Cafe\\u0301"',"함수"],strict=True):
                assert path.read_bytes()[d["begin"]:d["end"]].decode() == raw
            result["cases"][str(size)] = {"sourceSha256":digest,"paths":paths,"costs":costs,"receipt":short}
        for view in ("--tokens","--declaration"):
            assert json.loads(lookup(path,"2",view,"--expect-sha256","0"*64,code=1))["status"] == "stale"
            assert json.loads(lookup(path,"9999",view,code=1))["status"] == "missing"
        path.write_bytes(b'1 function main\n1-1 output text\n1-2 return "'+b'x'*32768+b'"\n')
        for view in ("--tokens","--declaration"):
            rows = json.loads(lookup(path,"1","1-2","9","1-2",view,code=2))["statements"]
            assert [r["status"] for r in rows] == ["found","error","missing","error"]
            assert rows[1] == rows[3] and rows[1]["code"] == "E_RESOURCE"
            assert rows[1]["statementLine"] == 3 and rows[1]["stage"] == "lexer-runtime" and "byteOffset" not in rows[1]
        path.write_bytes(b'1 function main\n1-1 output text\n1-2 return "\\z"\n')
        for view in ("--tokens","--declaration"):
            row = json.loads(lookup(path,"1-2",view,code=2))
            assert row["status"] == "error" and row["line"] == 3 and row["byteOffset"] >= 32
    dest = ROOT/"output/source-lexer-0.23/declarations.json"
    dest.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    print("PASS three known-address queries, three tokenizers, names, spans, error, stale and mixed batches")


if __name__ == "__main__":
    main()
