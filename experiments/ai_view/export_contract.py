"""Read a canonical package's public contract with optional shared function results."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

from omnis_view import native, parse_reply


RULE = "Each function in entries has the result shown in eachFunctionReturns."


def contract(entries, shared):
    functions = [row for row in entries if row["kind"] == "function"]
    if shared and len(functions) > 1:
        result = functions[0]["result"]
        if all(row["result"] == result for row in functions):
            rows = [{k: v for k, v in row.items() if k != "result"} if row["kind"] == "function" else row
                    for row in entries]
            return {"rule": RULE, "eachFunctionReturns": result, "entries": rows}
    return {"entries": entries}


def expand(view):
    if set(view) == {"entries"}:
        return view["entries"]
    if set(view) != {"rule", "eachFunctionReturns", "entries"} or view["rule"] != RULE:
        raise ValueError("Unknown export view")
    functions = [row for row in view["entries"] if row["kind"] == "function"]
    if len(functions) < 2 or any("result" in row for row in view["entries"]):
        raise ValueError("Conflicting or unused shared function result")
    return [{**row, "result": view["eachFunctionReturns"]} if row["kind"] == "function" else row
            for row in view["entries"]]


def read_contract(package, module=None, *, shared=False):
    data = package.read_bytes()
    with tempfile.TemporaryDirectory() as directory:
        snapshot = Path(directory) / "module.ons"
        snapshot.write_bytes(data)
        selector = [module] if module is not None else []
        entries = json.loads(native("exports", snapshot, *selector, "--ids"))
    document = json.loads(data)
    view = contract(entries, shared)
    if expand(view) != entries:
        raise ValueError("Export round trip failed")
    return {"packageId": document["packageId"], "review": document["revision"], "contract": view}


class FunctionChoice:
    """A read-only decision in one editor interaction with one module."""
    def __init__(self, view):
        self.package = view["packageId"]
        self.revision = view["review"]
        self.entries = {}
        for row in expand(view["contract"]):
            if row["kind"] != "function":
                continue
            key = "call:" + row["name"]
            if key in self.entries:
                raise ValueError("Select a single module with unambiguous function names.")
            self.entries[key] = (row["id"], row["name"], len(row["inputs"]))

    def schema(self):
        return {"type":"object", "properties":{"action":{"type":"string", "enum":["skip", *self.entries]}},
                "required":["action"], "additionalProperties":False}

    def resolve(self, reply, current):
        if current["packageId"] != self.package or current["review"] != self.revision:
            raise ValueError("The package revision changed. Open a new selection.")
        if type(reply) is not dict or set(reply) != {"action"} or type(reply["action"]) is not str:
            raise ValueError("Choose one listed action.")
        key = reply["action"]
        if key == "skip":
            return {"kind":"skip"}
        if key not in self.entries:
            raise ValueError("Unknown action for this selection.")
        uid, name, count = self.entries[key]
        return {"kind":"function", "id":uid, "name":name, "inputs":count}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("package", type=Path)
    p.add_argument("module", nargs="?")
    p.add_argument("--shared-result", action="store_true")
    p.add_argument("--select", action="store_true", help="read one JSON action on stdin and resolve it in this view")
    args = p.parse_args()
    try:
        answer = read_contract(args.package, args.module, shared=args.shared_result)
        if args.select:
            if not args.module:
                p.error("--select requires a module")
            choice = FunctionChoice(answer)
            print(json.dumps({"view":answer, "schema":choice.schema()}, ensure_ascii=False, separators=(",",":")), flush=True)
            reply = parse_reply(sys.stdin.readline())
            current = read_contract(args.package, args.module, shared=args.shared_result)
            answer = {"packageId":current["packageId"], "review":current["review"], "selection":choice.resolve(reply,current)}
    except (OSError, ValueError, KeyError) as exc:
        p.exit(2, f"{exc}\n")
    print(json.dumps(answer, ensure_ascii=False, separators=(",", ":")))
