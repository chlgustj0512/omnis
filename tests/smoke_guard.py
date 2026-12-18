"""End-to-end guard checks using only checked-in sources and the local compiler."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src/tools"))
from entry_budget import obc_entry
from guard_review import GuardReview, Reject, fingerprint, GUARD_SHA, CURRENT_GUARD_SHA


def check(exe):
    def run(*args):
        p = subprocess.run([exe, *map(str,args)], capture_output=True, timeout=60)
        if p.returncode or p.stderr:
            raise RuntimeError(p.stderr.decode())
        return p.stdout.decode().strip()

    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        evidence = home/"갈림.omni"
        evidence.write_bytes((ROOT/"src/bootstrap/구별입력.omni").read_bytes().rstrip()+b"\n\n"+
                             (ROOT/"src/stdlib/evidence/갈림.omni").read_bytes())
        def build(src):
            lib = home / (src.stem+".obc")
            run("build",src,lib)
            return lib
        aim = build(ROOT/"src/stdlib/aim/목표.omni")
        witness = build(evidence)
        image = build(ROOT/"src/stdlib/filters/조건선택.omni")
        guard = build(ROOT/"src/stdlib/contracts/유지계약.omni")
        pinned = fingerprint(guard)
        assert pinned in (GUARD_SHA, CURRENT_GUARD_SHA)
        probes = [
            ([2,0,1],[0,1,0],"성공([[1], [2, 3]])"),
            ([1,0],[1,0],'실패("E_KEEP_ONLY")'),
            ([2],[1],'실패("E_KEEP_CONFLICT")'),
            ([2,3],[0,0],'실패("E_KEEP_CODE")'),
            ([2],[-1],'실패("E_KEEP_CODE")'),
            ([2],[],'실패("E_KEEP_ROWS")'),
            ([],[],'실패("E_KEEP_ROWS")'),
            ([2]*129,[0]*129,'실패("E_KEEP_ROWS")'),
            ([0]*127+[2],[0]*128,"성공([[128], []])")]
        for entry in ("분리","splitGoals"):
            for flags, locks, expected in probes:
                assert run("run",guard,"유지계약::"+entry,"--arg",json.dumps(flags),
                           "--arg",json.dumps(locks)) == expected
        package = home/"식당.ons"
        examples = home/"공개.examples"
        source = home/"식당.omni"
        # A single predicate can contain both rows already at 0 and rows at 20.
        source.write_text((ROOT/"src/trace/식당요금.omni").read_text("utf8").replace(
            "(0*손님수)+0","(0*손님수)+20"),encoding="utf8")
        run("pack",package,source)
        original = fingerprint(package)
        data = json.loads(package.read_bytes())
        inner, outer = names = ["안쪽좌석요금","테라스요금"]
        allowed = {n["id"] for n in data["nodes"] if n["kind"]=="function" and n["attributes"]["name"] in names}
        args = []
        for n in ("0","1","8"):
            for name in names:
                args.extend(["--case",name,"--arg",n])
        run("pin-examples",package,data["revision"],examples,*args)
        def start(condition=True):
            e = GuardReview(exe,aim,witness,package,data["revision"],examples,fingerprint(examples),
                            home,image=image,by_condition=condition,writable=allowed,guard=guard)
            e.act(dict(tool="list"))
            return e
        def condition(entry,value,op=">=",bound="0"):
            return dict(entry=entry,op=op,bound=bound,value=value)
        def seek(*goals):
            return dict(tool="seek",goals=list(goals))
        keep = condition(inner,"0")
        change = condition(outer,"0")
        mixed = seek(keep,change)
        expected = []
        def denied(editor,command,code):
            try:
                editor.act(command)
            except Reject as err:
                assert str(err)==code, (err,code)
            else:
                raise AssertionError(code)
            assert not editor.destination.exists() and not editor._choices
            expected.append(code)
        # Both editions are valid separately. Switching from one approved
        # rule image to the other during a call must still abort the edit.
        if pinned == CURRENT_GUARD_SHA:
            # The editor resolves its inputs. Exercise a second spelling of
            # the same file on every host, even without short Windows paths.
            alias = home / "alias"
            alias.mkdir()
            for path, debit, error in ((image, 4, "E_FILTER_IMAGE"), (guard, 5, "E_KEEP_IMAGE"),
                                       (aim, 17, "E_AIM_IMAGE"), (witness, 43, "E_WITNESS_IMAGE")):
                path = alias / ".." / path.name
                assert path != path.resolve(strict=True)
                current = path.read_bytes()
                prior = obc_entry(current, 0, debit)
                try:
                    path.write_bytes(prior)
                    assert start().act(mixed)["후보"]
                    path.write_bytes(obc_entry(current, 0, debit + 1))
                    denied(start(), mixed, error)
                    path.write_bytes(current)
                    editor = start()
                    invoke = editor.engine.run

                    def swap(*args):
                        reply = invoke(*args)
                        if args[0] == "run" and path.samefile(args[1]):
                            path.write_bytes(prior)
                        return reply

                    with patch.object(editor.engine, "run", side_effect=swap):
                        denied(editor, mixed, error)
                    assert path.read_bytes() == prior
                finally:
                    path.write_bytes(current)
        denied(start(),seek(keep),"E_KEEP_ONLY")
        denied(start(),seek(keep,condition(inner,"1")),"E_DUPLICATE_CASE")
        denied(start(),seek(condition(inner,"00")),"E_INTEGER")
        denied(start(),seek(condition(inner,"2",">","8")),"E_FILTER_EMPTY")
        by_row = start(False)
        denied(by_row,seek(dict(cases=[1,3],value="0"),dict(cases=[3],value="1")),"E_DUPLICATE_CASE")
        e = start()
        offer = e.act(mixed)
        assert offer["유지예시"]==[1,2,3,5] and offer["바뀐예시"]==[[4,"0"],[6,"0"]]
        choice, = offer["후보"]
        save = dict(tool="apply",candidate=choice["candidate"])
        denied(e,seek(condition(inner,"2")),"E_KEEP_CONFLICT")
        denied(e,save,"E_TOOL")
        e = start()
        e.act(mixed)
        site = next(r[0] for r in e.act(dict(tool="list"))["위치"] if r[1]==inner and r[5]=="0")
        denied(e,dict(tool="edit",changes=[dict(site=site,old="0",new="7")]),"E_KEEP_CONFLICT")
        e = start()
        e.act(mixed)
        e._choices[choice["candidate"]][0]["report"]["results"][0]["afterState"] = "bad"
        denied(e,save,"E_KEEP_CONFLICT")
        e = start(False)
        with patch.object(e.engine,"run",return_value="성공([[4], []])"):
            denied(e,seek(dict(cases=[1,4],value="0")),"E_KEEP_RESULT")
        e = start()
        e.act(mixed)
        example_bytes = examples.read_bytes()
        examples.write_bytes(example_bytes+b" ")
        denied(e,save,"E_EXAMPLES")
        examples.write_bytes(example_bytes)
        e = start()
        e.act(mixed)
        retry = e.act(seek(condition(outer,"0",">")))
        assert retry["유지예시"] == [1,2,3,5]
        receipt = e.act(dict(tool="apply",candidate=retry["후보"][0]["candidate"]))
        assert receipt["proof"] == fingerprint(e.destination) and fingerprint(package)==original
        for n in (-5,0,1,2,8,21):
            for name in names:
                assert run("run",e.destination,name,"--arg",n)=="0"
                assert run("run",package,name,"--arg",n)==("20" if name==outer and n>0 else "0")
        return dict(compiler=fingerprint(exe),image=pinned,probes=2*len(probes),
                    blocked=expected,observations=24,originalPreserved=True)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    print(json.dumps(check(Path(sys.argv[1]).resolve(strict=True)),ensure_ascii=False))
