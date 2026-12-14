"""A local, revision-scoped editing experiment for the Omnis 0.22 CLI."""
import copy
import json
import re
import secrets
import subprocess
import tempfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT / "build/omnis.exe"
PINNED = re.compile(r'^([\d-]+) (\w+) @id:"([a-f0-9-]{36})"(?: (.*))?$')


def native(*args):
    p = subprocess.run([EXE, *args], capture_output=True, timeout=45)
    if p.returncode:
        raise ValueError(p.stderr.decode("utf8").strip())
    return p.stdout.decode("utf8").replace("\r\n", "\n")


def integer_slot(expr):
    """Only exact integer literals and the RHS of ref + integer are editable."""
    if isinstance(expr, list) and len(expr) == 4 and expr[:2] == ["binary", "+"]:
        if expr[2][:1] != ["ref"]:
            return None
        expr = expr[3]
    if isinstance(expr, list) and len(expr) == 2 and expr[0] == "integer":
        return expr
    return None


class LiteralMismatch(ValueError):
    """The selected literal differs after the window and revision checks passed."""


def literal_hint(view, command):
    """List equal literals only among the visible editable rows of this window."""
    matches = [row for row in view.rows if view.literal_value(row) == command["old"]]
    hint = {"attemptedRow": command["row"], "actualValue": view.literal_value(command["row"]),
            "requestedOld": command["old"], "matchingCount": len(matches)}
    if len(matches) <= 4:
        hint["rowsWithRequestedOld"] = matches
    return hint


class Window:
    """An immutable view. Accepting a candidate into an editor head is a separate operation."""
    def __init__(self, package, selector, short=False, *, dependencies=True):
        self.package = Path(package)
        snapshot = self.package.read_bytes()
        self.document = json.loads(snapshot)
        self.revision = self.document["revision"]
        self.ticket = secrets.token_hex(8) if short else self.revision
        nodes = {node["id"]: node for node in self.document["nodes"]}
        with tempfile.TemporaryDirectory() as work:
            pinned = Path(work) / "pinned.omni"
            frozen = Path(work) / "snapshot.ons"
            frozen.write_bytes(snapshot)
            native("unpack", frozen, pinned, "--lang", "en", "--compact")
            scope = [selector] if selector is not None else []
            if scope and dependencies:
                scope.append("--deps")
            self.source = native("show", frozen, *scope, "--lang", "en", "--compact")
            pins = {m[1]: (m[3], m[4]) for line in pinned.read_text(encoding="utf8").splitlines()
                    if (m := PINNED.fullmatch(line))}
        if len(pins) != len(nodes):
            raise ValueError("unrecognized pinned layout")
        self.rows = {}
        self.editable_addresses = {}
        view = []
        for line in self.source.splitlines():
            path, body = line.split(" ", 1)
            uid, pinned_body = pins[path]
            node = nodes[uid]
            slot = integer_slot(node["attributes"].get("value"))
            if slot is not None and node["kind"] in {"return", "set", "const", "var"}:
                # Native output has pinned references and its value is the final slot.
                expression = pinned_body if node["kind"] == "return" else pinned_body.rsplit(" value:", 1)[-1]
                tail = re.fullmatch(r"(.*?)([0-9]+)", expression)
                if tail and tail[2] == slot[1] and not tail[1].endswith("-"):
                    key = str(len(self.rows) + 1) if short else uid
                    self.rows[key] = (uid, slot[1], tail[1])
                    self.editable_addresses[path] = self.editable_addresses[uid] = key
                    body += "  #" + key
            view.append(path + " " + body)
        self.text = "\n".join(view) + "\n"
        if json.loads(self.package.read_bytes()) != self.document:
            raise ValueError("view source changed")

    def select(self, address, base):
        if base != self.revision:
            raise ValueError("selected row belongs to another revision")
        if address not in self.editable_addresses:
            raise ValueError("selected row is outside the editable view")
        return self.editable_addresses[address]

    def literal_value(self, row):
        return int(self.rows[row][1])

    def apply(self, command, *, expected_output=None, entry=None):
        if entry is not None and expected_output is None:
            raise ValueError("an entry for output verification requires an expected output")
        if (type(command) is not dict or set(command) != {"window", "row", "old", "new"}
                or command["window"] != self.ticket or type(command["row"]) is not str
                or command["row"] not in self.rows):
            raise ValueError("window or row mismatch")
        old, new = command["old"], command["new"]
        if type(old) is not int or type(new) is not int or not 0 <= new <= 2**31-1 or old == new:
            raise ValueError("expected a changed bounded integer")
        uid, stored, prefix = self.rows[command["row"]]
        if json.loads(self.package.read_bytes()) != self.document:
            raise ValueError("old value or source revision mismatch")
        if str(old) != stored:
            raise LiteralMismatch("old value or source revision mismatch")

        with tempfile.TemporaryDirectory() as work:
            dest = Path(work) / "candidate.ons"
            native("patch", self.package, self.revision, dest, uid, "value", prefix + str(new))
            payload = dest.read_bytes()
            actual = json.loads(payload)
            expected = copy.deepcopy(self.document)
            changed = next(node for node in expected["nodes"] if node["id"] == uid)
            integer_slot(changed["attributes"]["value"])[1] = str(new)
            if actual["revision"] == self.revision:
                raise ValueError("missing revision change")
            expected["revision"] = actual["revision"]
            if actual != expected:
                raise ValueError("unexpected structural changes")
            if expected_output is not None:
                argv = [] if entry is None else [entry]
                try:
                    observed = native("run",dest,*argv).removesuffix("\n")
                except subprocess.TimeoutExpired as exc:
                    raise ValueError("candidate execution timed out") from exc
                if observed != expected_output:
                    raise ValueError(f"candidate output mismatch: expected {expected_output!r}, observed {observed!r}")
        return payload

    def publish(self, command, destination, *, expected_output=None, entry=None):
        dest = Path(destination)
        if self.package.resolve() == dest.resolve():
            raise ValueError("choose a separate candidate package")
        verified = self.apply(command, expected_output=expected_output, entry=entry)
        uid, _, prefix = self.rows[command["row"]]
        rev = native("patch", self.package, self.revision, dest, uid, "value", prefix + str(command["new"])).strip()
        if dest.read_bytes() != verified:
            raise ValueError("candidate readback mismatch")
        receipt = {"revision":rev, "node":uid, "result":"structurally verified"}
        if expected_output is not None:
            receipt["verifiedOutput"] = expected_output
        return receipt


def find_function(package, name, module=None):
    args = ["find", package, "--name", name, "--kind", "function"]
    if module is not None:
        args.extend(["--module", module])
    found = json.loads(native(*args))
    if "revision" not in found:
        raise ValueError("이름으로 편집하려면 판본이 있는 정규 패키지가 필요합니다.")
    matches = [item["declaration"] for item in found["matches"]]
    if len(matches) != 1:
        choices = [{"name":m["name"],"module":m.get("module","")} for m in matches]
        raise ValueError("이름과 모듈로 함수 하나를 선택하세요. " + json.dumps(choices, ensure_ascii=False))
    return found, matches[0]["id"]


def function_window(package, name, module=None, *, short=False):
    found, uid = find_function(package, name, module)
    view = Window(package, uid, short, dependencies=False)
    if (view.revision, view.document["packageId"]) != (found["revision"], found["packageId"]):
        raise ValueError("이름을 찾은 뒤 패키지 판본이 바뀌었습니다.")
    return view


def parse_reply(text):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate edit key")
        return result
    return json.loads(text, object_pairs_hook=unique)


def bound_schema(view, selected=None):
    props = {} if selected is not None else {"row":{"type":"string","enum":list(view.rows)}, "old":{"type":"integer"}}
    props["new"] = {"type":"integer","minimum":0,"maximum":2**31-1}
    return {"type":"object","properties":props,"required":list(props),"additionalProperties":False}


def bind_command(view, reply, selected=None):
    if selected is not None:
        if selected not in view.rows or type(reply) is not dict or set(reply) != {"new"}:
            raise ValueError("only a new value is accepted for the selected row")
        return {"window":view.ticket,"row":selected,"old":view.literal_value(selected),"new":reply["new"]}
    if type(reply) is not dict or set(reply) != {"row","old","new"}:
        raise ValueError("expected row, old and new")
    return {"window":view.ticket, **reply}


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Print a focused window, then read one JSON literal edit from stdin.")
    parser.add_argument("package", type=Path)
    parser.add_argument("root", help="view path or fixed declaration ID, or a name with --find-function")
    parser.add_argument("destination", type=Path, help="native patch output package")
    parser.add_argument("--short", action="store_true", help="experimental numbered row handles")
    parser.add_argument("--row-hints", action="store_true", help="옛값과 다른 행을 골랐으면 단서를 받고 같은 창에서 한 번 재시도")
    parser.add_argument("--find-function", action="store_true", help="look up a function by exact name and edit only its body")
    parser.add_argument("--module", help="select a named module for --find-function (empty string for the default module)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--echo-window", action="store_true", help="also require the caller to supply the window field")
    mode.add_argument("--select", help="editor-selected canonical path or fixed ID in the given base revision")
    parser.add_argument("--base", help="full ONS revision on which the selection was made")
    parser.add_argument("--expect-output",help="run the candidate without host grants and require this exact printed result")
    parser.add_argument("--entry",help="optional zero-argument entry for --expect-output")
    args = parser.parse_args()
    if args.package.resolve() == args.destination.resolve():
        parser.error("choose a separate candidate package")
    if (args.select is None) != (args.base is None):
        parser.error("--select and --base must be supplied together")
    if args.entry is not None and args.expect_output is None:
        parser.error("--entry requires --expect-output")
    if args.module is not None and not args.find_function:
        parser.error("--module requires --find-function")
    view = (function_window(args.package, args.root, args.module, short=args.short)
            if args.find_function else Window(args.package, args.root, short=args.short))
    selected = view.select(args.select, args.base) if args.select is not None else None
    packet = {"window":view.ticket, "code":view.text}
    if selected is not None:
        packet["selected"] = selected
    if args.expect_output is not None:
        packet["expectedOutput"] = args.expect_output
        if args.entry is not None:
            packet["entry"] = args.entry
    if not args.echo_window:
        if not view.rows:
            parser.error("this focus has no supported literal edits")
        packet["schema"] = bound_schema(view, selected)
    print(json.dumps(packet, ensure_ascii=False), flush=True)
    for attempt in range(2):
        command = parse_reply(input())
        if not args.echo_window:
            command = bind_command(view, command, selected)
        try:
            receipt = view.publish(command,args.destination,expected_output=args.expect_output,entry=args.entry)
            break
        except LiteralMismatch as exc:
            if not args.row_hints or attempt or selected is not None:
                raise
            print(json.dumps({"tool":"edit","result":"rejected","reason":str(exc),
                              "hint":literal_hint(view,command)},ensure_ascii=False),flush=True)
    print(json.dumps(receipt,ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, EOFError) as error:
        sys.exit(str(error))
