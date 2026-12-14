"""Public smoke checks for the optional goal-bound retry mode."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src/tools"))
import guard_demo as demo
from bound_review import BoundReview
from guard_review import Reject


def check(exe):
    if not __debug__: raise ValueError("Assertions required")
    with TemporaryDirectory() as tmp, patch.object(demo,"GuardReview",BoundReview):
        home = Path(tmp)
        base = demo.open_demo(exe,home,home)
        def begin(n):
            work = home/str(n)
            work.mkdir()
            s = base.engine
            e = BoundReview(s.exe,base.aim,base.witness,s.path,s.revision,s.examples,s.sha,work,
                            image=base.image,by_condition=True,writable=base.writable,guard=base.guard)
            menu = e.act(dict(tool="list"))["위치"]
            return e,{r[1]:r[0] for r in menu if r[-1]}

        def seek(value,limit="1"):
            return dict(tool="seek",goals=[dict(entry="테라스요금",op=">=",bound=limit,value=value),
                                           dict(entry="실내요금",op="=",bound="0",value="0")])

        def edit(value,extra=False):
            items = [dict(site=sites["테라스::일행요금"],old="0",new=value)]
            if extra: items.append(dict(site=sites["실내::일행요금"],old="0",new="3"))
            return dict(tool="edit",changes=items)

        def refused(command,code):
            try: editor.act(command)
            except Reject as err: assert str(err)==code
            else: raise AssertionError(code)
            assert not editor.destination.exists() and not editor._choices

        editor,sites = begin(1)
        assert editor.act(seek("8"))["후보"]
        refused(edit("16"),"E_GOAL_MISMATCH")
        editor,sites = begin(2)
        editor.act(seek("8"))
        refused(edit("8",True),"E_GOAL_MISMATCH")
        editor,sites = begin(3)
        assert editor.act(seek("8","2"))["후보"]==[]
        refused(edit("8"),"E_GOAL_MISMATCH")
        for n in (4,5,6):
            editor,sites = begin(n)
            if n!=4: editor.act(seek("8"))
            offer = editor.act(seek("12") if n==5 else edit("8"))
            selected, = offer["후보"]
            receipt = editor.act(dict(tool="apply",candidate=selected["candidate"]))
            assert demo.fingerprint(editor.destination)==receipt["proof"]
            assert editor.engine.run("run",editor.destination)==("[0, 12]" if n==5 else "[0, 8]")
        return dict(rejected=3,accepted=3)


if __name__=="__main__":
    print(check(Path(sys.argv[1]).resolve(strict=True)))
