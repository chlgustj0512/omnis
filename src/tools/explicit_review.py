"""Additive contract for callers that know the difference between keep and change.

The historical editors remain unchanged. An expectation may never turn into a
write simply because the original project's observed value is surprising.
"""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from aim_cli import serve
from aim_review import KINDS, Reject, scalar, spelling
from bound_review import BoundReview
from guard_demo import open_demo


class ExplicitReview(BoundReview):
    def schema(self):
        root = super().schema()
        for branch in root["oneOf"]:
            props = branch["properties"]
            if "goals" in props:
                item = props["goals"]["items"]
                item["properties"]["mode"] = dict(type="string",enum=["change","keep"])
                item["required"].append("mode")
        # Direct edits are retries only. Never bypass an invalid contract.
        if self._target is None:
            root["oneOf"] = [x for x in root["oneOf"] if "changes" not in x["properties"]]
        return root

    def act(self, action):
        if isinstance(action,dict) and action.get("tool")=="seek":
            self._target = None
        return super().act(action)

    def _expand(self, goal):
        return dict(super()._expand(goal),mode=goal["mode"])

    def _problem(self, code, i):
        row = self.engine.first["results"][i-1]
        raise Reject(f"{code} · #{i} {row['entry']}({', '.join(row['args'])})")

    def _split(self, expanded):
        rows = self.engine.first["results"]
        # Resolve aliases by entry identity and inputs, before testing values.
        seen = {}
        for goal in expanded:
            for i in goal["cases"]:
                row = rows[i-1]
                key = (row["id"],tuple(row["args"]))
                contract = (goal["mode"],goal["value"])
                if key in seen and seen[key]!=contract:
                    self._problem("E_KEEP_CONFLICT",i)
                if i in self._protected and goal["mode"]=="change":
                    self._problem("E_KEEP_CONFLICT",i)
                seen[key] = contract
        for goal in expanded:
            for i in goal["cases"]:
                row = rows[i-1]
                value = spelling(KINDS.get(row["type"]),goal["value"])
                same = scalar(row,row["before"])==value
                if goal["mode"]=="keep" and not same:
                    self._problem("E_KEEP_BEFORE",i)
                if goal["mode"]=="change" and same:
                    self._problem("E_UNCHANGED",i)
        return super()._split(expanded)

    def _check(self, plan):
        for i,state in self._protected.items():
            row = plan["report"]["results"][i-1]
            if not row["beforeState"]==row["afterState"]==state:
                self._problem("E_KEEP_CONFLICT",i)
        super()._check(plan)


def from_session(editor, folder, *, by_condition=True):
    """Use an existing host-owned, pinned session's inputs for a fresh review."""
    s = editor.engine
    s.current()
    return ExplicitReview(s.exe,editor.aim,editor.witness,s.path,s.revision,s.examples,
                          s.sha,folder,image=editor.image,by_condition=by_condition,
                          writable=editor.writable,guard=editor.guard)


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="자리 요금 예제에서 변경과 유지를 명시하는 JSON 편집 세션")
    parser.add_argument("--exe",type=Path,default=root/"build/first/omnis.exe")
    parser.add_argument("--folder",type=Path,required=True)
    args = parser.parse_args()
    args.folder.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp:
        session = open_demo(args.exe.resolve(strict=True),Path(tmp),args.folder)
        serve(from_session(session,args.folder),sys.stdin,sys.stdout)


if __name__=="__main__":
    main()
