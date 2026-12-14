"""Revision-bound rename and move requests backed by the Omnis 0.22 native editor."""
import hashlib
import json
from pathlib import Path
import tempfile
import unicodedata

from omnis_view import native, parse_reply


def identities(report):
    return {field: {row["id"] for row in report[field]} for field in ("directUses","affectedRoots")}


def summary(receipt):
    return {"base":receipt["base"],"revision":receipt["revision"],
            "changed":[row["id"] for row in receipt["changes"]],"affectedRoots":receipt["affectedRoots"]}


class Refactor:
    """An in-process, single-snapshot request. A returned candidate is never installed as head."""
    def __init__(self, package, operation, selector=None, address="path",layout="table",selection=()):
        self.package = Path(package)
        self.snapshot = self.package.read_bytes()
        if operation not in ("rename","move"):
            raise ValueError("expected rename or move")
        if address not in ("id","number","path"):
            raise ValueError("unsupported address mode")
        if layout not in ("table","inline"):
            raise ValueError("unsupported view layout")
        self.operation = operation
        with tempfile.TemporaryDirectory() as tmp:
            frozen = Path(tmp)/"base.ons"
            frozen.write_bytes(self.snapshot)
            args = [selector] if selector is not None else []
            # Use the checked language renderer for expressions, including multi-line strings.
            code = native("show", frozen, *args, "--lang", "en", "--compact")
            self.doc = json.loads(self.snapshot)
            if self.doc.get("formatVersion") not in (1,2) or not self.doc.get("revision"):
                raise ValueError("a checked ONS package is required")
        self.nodes = {node["id"]:node for node in self.doc["nodes"]}
        self.parents = {}
        self.paths = {}
        self.owners = {}

        def walk(uid, parent, path, owner):
            self.parents[uid], self.paths[uid], self.owners[uid] = parent, path, owner
            for edge in self.nodes[uid]["children"]:
                walk(edge["id"],uid,path+"-"+edge["positionKey"],owner)
        for i,uid in enumerate(self.doc["roots"],1):
            walk(uid,None,str(i),uid)
        self.scope = None
        if selector is not None:
            self.scope = next((uid for uid,path in self.paths.items() if uid==selector or path==selector),None)
            if self.scope is None:
                raise ValueError("scope does not exist in this package")
        identity=["omnis-refactor/1",self.doc["packageId"],self.doc["revision"],self.scope,operation,address]
        rows = []
        self.handles = {}
        visible=[]
        for uid,path in self.paths.items():
            if self.scope is not None and not self.inside(uid,self.scope):
                continue
            visible.append(path)
            node = self.nodes[uid]
            name = node["attributes"].get("name")
            if operation == "rename":
                if name is None or (node["kind"]=="function" and not node["attributes"].get("module") and name in ("main","주함수")):
                    continue
            handle = {"id":uid,"number":str(len(rows)+1),"path":path}[address]
            self.handles[handle] = uid
            rows.append([handle,path])
        self.packet = {"operation":operation,"code":code,"addressMode":address}
        if address!="path":
            self.packet["addresses"]=rows
            if layout=="inline":
                # Checked packages render in tree order. Bind only if *every* row agrees
                # with its ONS path; keep the separate map for any other rendering.
                lines=code.removesuffix("\n").split("\n")
                if len(lines)==len(visible) and all(line.startswith(p+" ") for p,line in zip(visible,lines)):
                    by_path={p:key for key,p in rows}
                    self.packet={"operation":operation,"addressMode":address,
                                 "lines":[[by_path.get(p),line] for p,line in zip(visible,lines)]}
        self.selection=[]
        if selection:
            by_source={self.paths[uid]:key for key,uid in self.handles.items()}
            by_source.update({uid:key for key,uid in self.handles.items()})
            for entry in selection:
                if entry not in by_source:
                    raise ValueError("selected statement is outside the editable view")
                self.selection.append(by_source[entry])
            if len(set(self.selection))!=len(self.selection) or (operation=="rename" and len(self.selection)!=1):
                raise ValueError("invalid explicit selection")
            selected_ids=[self.resolve(k) for k in self.selection]
            if operation=="move":
                self.check_moved(selected_ids)
            identity.append(selected_ids)
            self.packet["selected"]=list(self.selection)
        self.view_id=hashlib.sha256(json.dumps(identity,separators=(",",":")).encode()).hexdigest()
        address_spec = {"type":"string","enum":list(self.handles)}
        props = ({"row":address_spec,"old":{"type":"string"},"new":{"type":"string"}}
                 if operation=="rename" else
                 {"rows":{"type":"array","minItems":1,"items":address_spec},
                  "place":{"type":"string","enum":["before","after","first","last"]},"anchor":address_spec})
        if self.selection:
            for field in (("row","old") if operation=="rename" else ("rows",)):
                del props[field]
        self.schema = {"type":"object","properties":props,"required":list(props),"additionalProperties":False}

    def inside(self, uid, ancestor):
        while uid is not None:
            if uid == ancestor:
                return True
            uid = self.parents[uid]
        return False

    def resolve(self, address):
        if not isinstance(address,str) or address not in self.handles:
            raise ValueError("address outside this view")
        return self.handles[address]

    def check_moved(self, moved,anchor=None):
        moving=set(moved)
        if len(moving)!=len(moved):
            raise ValueError("duplicate moved statement")
        ancestors=set()
        while anchor:
            ancestors.add(anchor)
            anchor=self.parents[anchor]
        for uid in moved:
            parent=self.parents[uid]
            if parent is None or uid==self.scope or uid in ancestors:
                raise ValueError("invalid move of a root, scope, or ancestor of the anchor")
            while parent:
                if parent in moving:
                    raise ValueError("select either a subtree or its descendant")
                parent=self.parents[parent]
        return moving

    def plan(self, command):
        if type(command) is not dict or set(command)!=set(self.schema["required"]):
            raise ValueError("unexpected edit fields")
        if self.selection:
            if self.operation=="rename":
                row=self.selection[0]
                command={**command,"row":row,"old":self.nodes[self.resolve(row)]["attributes"]["name"]}
            else:
                command={**command,"rows":self.selection}
        if self.operation=="rename":
            uid = self.resolve(command["row"])
            old,new = command["old"],command["new"]
            if not isinstance(new,str) or not new or "\0" in new:
                raise ValueError("invalid new name")
            new = unicodedata.normalize("NFC",new)
            if old!=self.nodes[uid]["attributes"].get("name") or new==old:
                raise ValueError("old name mismatch or unchanged name")
            return "patch",[uid,"name",new],[uid],{uid:new}
        if type(command["rows"]) is not list or not command["rows"]:
            raise ValueError("choose one or more statements")
        moved = [self.resolve(k) for k in command["rows"]]
        anchor = self.resolve(command["anchor"])
        place = command["place"]
        if place not in ("before","after","first","last"):
            raise ValueError("unsupported placement")
        under = anchor if place in ("first","last") else self.parents[anchor]
        if under is None or (self.scope and not self.inside(under,self.scope)):
            raise ValueError("destination is outside the selected body")
        moving = self.check_moved(moved,anchor)
        owners = {self.parents[uid] for uid in moved} | {under}
        order = {uid:[e["id"] for e in self.nodes[uid]["children"] if e["id"] not in moving] for uid in owners}
        siblings = order[under]
        if place in ("first","last"):
            index = 0 if place=="first" else len(siblings)
        else:
            index = siblings.index(anchor) + int(place=="after")
        siblings[index:index] = moved
        if all(order[k]==[e["id"] for e in self.nodes[k]["children"]] for k in owners):
            raise ValueError("requested order already present")
        args = []
        for uid in moved:
            args.extend(["move",uid,place,anchor])
            place,anchor = "after",uid
        return "edit",args,moved,order

    def validate(self, candidate, expected):
        if candidate["revision"]==self.doc["revision"]:
            raise ValueError("revision did not change")
        header={**self.doc,"revision":candidate["revision"],"nodes":candidate["nodes"]}
        if candidate!=header or len(candidate["nodes"])!=len(self.doc["nodes"]):
            raise ValueError("unexpected change to package or bindings")
        for base,edited in zip(self.doc["nodes"],candidate["nodes"],strict=True):
            uid=base["id"]
            wanted=base
            if uid in expected:
                if self.operation=="rename":
                    wanted={**base,"attributes":{**base["attributes"],"name":expected[uid]}}
                else:
                    # The native package checker validates the edge shape and integer
                    # position keys. Only these parents may redistribute those keys.
                    edges=edited["children"]
                    if len(edges)!=len(expected[uid]) or any(e["id"]!=child for e,child in zip(edges,expected[uid])):
                        raise ValueError("unexpected child order")
                    wanted={**base,"children":edges}
            if wanted!=edited:
                raise ValueError("unexpected change to package or bindings")

    def apply(self, command, destination):
        dest = Path(destination)
        if dest.resolve()==self.package.resolve():
            raise ValueError("choose a separate candidate file")
        if self.package.read_bytes()!=self.snapshot:
            raise ValueError("stale base package")
        op,args,selected,expected=self.plan(command)
        with tempfile.TemporaryDirectory() as tmp:
            old,new = Path(tmp)/"base.ons", Path(tmp)/"candidate.ons"
            old.write_bytes(self.snapshot)
            revision = native(op,old,self.doc["revision"],new,*args).strip()
            payload = new.read_bytes()
            updated = json.loads(payload)
            if updated["revision"]!=revision:
                raise ValueError("candidate revision mismatch")
            self.validate(updated,expected)
            affected = set()
            changes = []
            for uid in selected:
                before = json.loads(native("impact",old,uid))
                after = json.loads(native("impact",new,uid))
                for report,rev in [(before,self.doc["revision"]),(after,revision)]:
                    if report["revision"]!=rev or report["selected"]["id"]!=uid:
                        raise ValueError("impact report belongs to another edit")
                a,b = identities(before),identities(after)
                if self.operation=="rename" and a!=b:
                    raise ValueError("rename changed references or affected owners")
                affected.update(a["affectedRoots"] | b["affectedRoots"])
                changes.append({"id":uid,"before":before,"after":after})
        # Native publish verifies the supplied revision, handles a conflicting destination
        # and treats an identical retry as success, including competing processes.
        if native(op,self.package,self.doc["revision"],dest,*args).strip()!=revision or dest.read_bytes()!=payload:
            raise ValueError("published candidate does not match verified candidate")
        return {"base":self.doc["revision"],"revision":revision,"affectedRoots":sorted(affected),"changes":changes}

    def replay(self, request, destination):
        if not isinstance(request,dict) or set(request)!={"view","edit"} or request["view"]!=self.view_id:
            raise ValueError("saved request belongs to a different view")
        return self.apply(request["edit"],destination)


def main():
    import argparse
    import sys
    p=argparse.ArgumentParser(description="Read one structural edit and write a separate, checked ONS candidate.")
    p.add_argument("operation",choices=["rename","move"])
    p.add_argument("package",type=Path)
    p.add_argument("destination",type=Path,nargs="?")
    p.add_argument("--scope",help="fixed ID or canonical path; defaults to the whole package")
    p.add_argument("--select",action="append",default=[],help="preselect a fixed ID or displayed path; repeat in move order")
    p.add_argument("--impact",action="store_true",help="also return before/after uses for each selected node")
    p.add_argument("--address",choices=["id","number","path"],default="path",
                   help="fixed ID, short number, or displayed path, bound to this revision")
    p.add_argument("--layout",choices=["table","inline"],default="table",help="show addresses separately or next to each statement")
    action=p.add_mutually_exclusive_group()
    action.add_argument("--describe",action="store_true",help="print the view and stop")
    action.add_argument("--request",type=Path,help="apply a saved JSON object with view and edit fields")
    args=p.parse_args()
    try:
        session=Refactor(args.package,args.operation,args.scope,args.address,args.layout,args.select)
        if not session.handles:
            raise ValueError("no editable addresses")
        if not args.describe and args.destination is None:
            p.error("supply a separate candidate destination")
        if args.request is not None:
            receipt=session.replay(parse_reply(args.request.read_text(encoding="utf8")),args.destination)
        else:
            print(json.dumps({**session.packet,"base":session.doc["revision"],"view":session.view_id,
                              "schema":session.schema},ensure_ascii=False),flush=True)
            if args.describe:
                return
            receipt=session.apply(parse_reply(input()),args.destination)
        print(json.dumps(receipt if args.impact else summary(receipt),ensure_ascii=False))
    except (ValueError,OSError,EOFError) as exc:
        sys.exit(str(exc))


if __name__=="__main__":
    main()
