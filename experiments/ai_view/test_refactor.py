"""Verify source identity, exact structure, impact, execution and the public protocol."""
from concurrent.futures import ThreadPoolExecutor
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import unicodedata
from unittest.mock import patch

from omnis_view import native
from refactor import Refactor, summary
from refactor_cases import held_out, oracle, prepare, tasks


class Edits(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work=Path(work.name)
        self.fixtures={t.name:t for t in tasks()+held_out()}

    def open(self,name,mode="id",scope=None):
        task=self.fixtures[name]
        folder=self.work/name
        folder.mkdir(exist_ok=True)
        pkg=folder/"base.ons"
        if not pkg.exists():
            prepare(task,folder)
        session=Refactor(pkg,task.operation,scope,mode)
        handles={v:k for k,v in session.handles.items()}
        if task.operation=="rename":
            uid,=task.targets
            cmd={"row":handles[uid],"old":session.nodes[uid]["attributes"]["name"],"new":task.new_name}
        else:
            cmd={"rows":[handles[k] for k in task.targets],"place":task.place,"anchor":handles[task.anchor]}
        return task,session,cmd

    def test_three_addresses_make_identical_packages(self):
        for task in self.fixtures.values():
            with self.subTest(task=task.name):
                results=[]
                for address in ("id","number","path"):
                    _,view,cmd=self.open(task.name,address)
                    new=self.work/(task.name+"-"+address+".ons")
                    before=view.package.read_bytes()
                    reply=summary(view.apply(cmd,new))
                    self.assertEqual(view.package.read_bytes(),before)
                    self.assertEqual(reply["base"],view.doc["revision"])
                    oracle(task,view.package,new,reply["changed"])
                    results.append((new.read_bytes(),reply))
                self.assertEqual(results,[results[0]]*3)

    def test_same_name_other_module_is_structurally_valid_but_wrong(self):
        task,view,cmd=self.open("field","path")
        alternate=next(k for k,uid in view.handles.items()
                       if view.nodes[uid]["kind"]=="field" and uid!=task.targets[0])
        wrong=self.work/"wrong.ons"
        report=view.apply({**cmd,"row":alternate},wrong)
        self.assertEqual(native("run",wrong,task.entry).strip(),task.after)
        with self.assertRaisesRegex(ValueError,"different declaration"):
            oracle(task,view.package,wrong,summary(report)["changed"])
        scope_ids={n["id"] for n in view.nodes.values() if n["attributes"].get("module")=="경기"}
        self.assertTrue(scope_ids.isdisjoint(report["affectedRoots"]))

    def test_impact_matches_modules_and_unicode_name(self):
        task,view,cmd=self.open("field")
        dest=self.work/"nfc.ons"
        receipt=view.apply({**cmd,"new":unicodedata.normalize("NFD",task.new_name)},dest)
        a,b=receipt["changes"][0]["before"],receipt["changes"][0]["after"]
        self.assertEqual((a["selected"]["name"],b["selected"]["name"]),("점수","득점"))
        self.assertEqual({(row.get("module"),row["name"]) for row in b["affectedRoots"]},
                         {("경기","기록"),("경기","계산"),(None,"주함수")})
        self.assertEqual({r["id"] for r in a["directUses"]},{r["id"] for r in b["directUses"]})

    def test_inline_control_keeps_every_line_and_binding(self):
        for task in self.fixtures.values():
            _,table,cmd=self.open(task.name)
            inline=Refactor(table.package,task.operation,address="id",layout="inline")
            self.assertEqual(inline.handles,table.handles)
            self.assertEqual(inline.view_id,table.view_id)
            rows=inline.packet["lines"]
            self.assertEqual("".join(line+"\n" for _,line in rows),table.packet["code"])
            self.assertEqual({k for k,_ in rows if k is not None},set(table.handles))

    def test_explicit_selection_cannot_be_changed_by_a_reply(self):
        for task in self.fixtures.values():
            _,full,cmd=self.open(task.name,"path")
            locked=Refactor(full.package,task.operation,address="path",selection=task.targets)
            cmd=({"new":task.new_name} if task.operation=="rename" else {"place":task.place,"anchor":cmd["anchor"]})
            target=self.work/(task.name+"-locked.ons")
            with self.assertRaisesRegex(ValueError,"unexpected edit fields"):
                locked.apply({**cmd,"row":"1"},target)
            with self.assertRaisesRegex(ValueError,"different view"):
                locked.replay({"view":full.view_id,"edit":cmd},target)
            self.assertFalse(target.exists())
            result=summary(locked.apply(cmd,target))
            oracle(task,full.package,target,result["changed"])
        _,view,_=self.open("two","path")
        for bad in (["1"],["1-30","1-30-10"],["1-30-10","1-30-10"],["9999"]):
            with self.assertRaises(ValueError):
                Refactor(view.package,"move",selection=bad)

    def test_legal_first_last_and_cross_parent_moves(self):
        _,view,cmd=self.open("two","path")
        final=self.work/"outside.ons"
        # Equivalent destination by anchoring to the loop instead of the return.
        rc=view.apply({**cmd,"place":"after","anchor":"1-30"},final)
        self.assertEqual(len(rc["changes"]),2)
        self.assertEqual(native("run",final).strip(),"34")
        for place,pick,value in [("first","1-30-30","58"),("last","1-30-10","73")]:
            dest=self.work/(place+".ons")
            view.apply({"rows":[pick],"place":place,"anchor":"1-30"},dest)
            self.assertEqual(native("run",dest).strip(),value)

    def test_duplicate_descendant_and_out_of_scope_anchors(self):
        _,view,cmd=self.open("two","path")
        dest=self.work/"existing.ons"
        dest.write_bytes(b"existing")
        for update in ({"rows":[]},{"rows":[cmd["rows"][0]]*2},{"rows":["1-30","1-30-20"]},
                       {"rows":["1-30"],"anchor":"1-30-10"},{"rows":["1"]},{"anchor":False},
                       {"place":"around"},{"rows":[{}]},{"extra":0}):
            with self.subTest(update=update),self.assertRaises(ValueError):
                view.apply({**cmd,**update},dest)
        scoped=Refactor(view.package,"move","1-30","path")
        with self.assertRaises(ValueError):
            scoped.apply({"rows":["1-30-20"],"place":"before","anchor":"1-40"},dest)
        with self.assertRaises(ValueError):
            scoped.apply({"rows":["1-30-20"],"place":"before","anchor":"1-30"},dest)
        with self.assertRaisesRegex(ValueError,"already present"):
            view.apply({"rows":["1-30-20"],"place":"before","anchor":"1-30-30"},dest)
        self.assertEqual(dest.read_bytes(),b"existing")

    def test_collisions_unreachable_and_stale_source_leave_destination_alone(self):
        _,view,cmd=self.open("ticket")
        dest=self.work/"candidate.ons"
        dest.write_bytes(b"prior")
        for new in ("파스타표","",cmd["old"]):
            with self.assertRaises(ValueError):
                view.apply({**cmd,"new":new},dest)
        _,move,cmd=self.open("score","path")
        with self.assertRaisesRegex(ValueError,"E_UNREACHABLE"):
            move.apply({**cmd,"place":"after","anchor":"1-50"},dest)
        moved=self.work/"move.ons"
        move.apply(cmd,moved)
        move.package.write_bytes(moved.read_bytes())
        with self.assertRaisesRegex(ValueError,"stale"):
            move.apply(cmd,dest)
        self.assertEqual(dest.read_bytes(),b"prior")

    def test_validator_catches_behaviorally_invisible_metadata_changes(self):
        _,view,cmd=self.open("two","path")
        dest=self.work/"candidate.ons"
        view.apply(cmd,dest)
        candidate=json.loads(dest.read_bytes())
        order=view.plan(cmd)[3]
        bad=copy.deepcopy(candidate)
        bad["extensions"]["unrelated"]="changed"
        with self.assertRaisesRegex(ValueError,"unexpected change"):
            view.validate(bad,order)
        bad=copy.deepcopy(candidate)
        parent=next(n for n in bad["nodes"] if n["id"]==view.doc["roots"][0])
        parent["children"][-3:-1]=reversed(parent["children"][-3:-1])
        with self.assertRaisesRegex(ValueError,"order"):
            view.validate(bad,order)

    def test_native_rank_redistribution_preserves_unrelated_lists(self):
        _,view,cmd=self.open("two","path")
        source=view.package.parent/"source.omni"
        # Consecutive keys leave no gap between the anchor and its previous sibling.
        text=source.read_text(encoding="utf8").replace("1-10 ","1-1 ").replace("1-20 ","1-2 ").replace("1-40 ","1-4 ").replace("1-30","1-3")
        alternate=self.work/"dense.omni"
        alternate.write_text(text,encoding="utf8")
        pkg=self.work/"dense.ons"
        native("pack",pkg,alternate)
        session=Refactor(pkg,"move",address="path")
        dest=self.work/"dense-out.ons"
        session.apply({"rows":["1-3-20","1-3-30"],"place":"before","anchor":"1-4"},dest)
        self.assertEqual(native("run",dest).strip(),"34")

    def test_stale_at_publication_idempotent_and_conflicting_writers(self):
        _,view,cmd=self.open("field")
        safe=self.work/"safe.ons"
        view.apply(cmd,safe)
        def submit(name):
            try:
                return view.apply({**cmd,"new":name},self.work/"race.ons")["revision"]
            except ValueError as err:
                self.assertIn("E_CONFLICT",str(err))
                return None
        with ThreadPoolExecutor(4) as pool:
            answers=list(pool.map(submit,["득점","골수","득점","골수"]))
        self.assertEqual(len([a for a in answers if a]),2)
        self.assertEqual(len({a for a in answers if a}),1)
        def change_before_publish(op,*args):
            if op=="patch" and args[0]==view.package:
                view.package.write_bytes(safe.read_bytes())
            return native(op,*args)
        dest=self.work/"late.ons"
        with patch("refactor.native",side_effect=change_before_publish),self.assertRaisesRegex(ValueError,"E_REVISION"):
            view.apply(cmd,dest)
        self.assertFalse(dest.exists())

    def test_public_cli_both_packet_styles_and_rejected_json(self):
        _,view,cmd=self.open("score","path")
        dest=self.work/"cli.ons"
        call=[sys.executable,"-X","utf8",str(Path(__file__).with_name("refactor.py")),"move",str(view.package),str(dest),"--address","path"]
        p=subprocess.run(call,input=json.dumps(cmd).encode(),capture_output=True,check=True)
        info,receipt=map(json.loads,p.stdout.splitlines())
        self.assertEqual(info["base"],view.doc["revision"])
        self.assertNotIn("addresses",info)
        self.assertEqual(receipt["changed"],list(self.fixtures["score"].targets))
        p=subprocess.run([*call,"--impact"],input=json.dumps(cmd).encode(),capture_output=True,check=True)
        self.assertIn("after",json.loads(p.stdout.splitlines()[-1])["changes"][0])
        p=subprocess.run(call,input=b'{"rows":[],"rows":[]}',capture_output=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn(b"duplicate edit key",p.stderr)

    def test_saved_request_rejects_other_view_and_replays_exact_candidate(self):
        task,view,cmd=self.open("field","path")
        job={"view":view.view_id,"edit":cmd}
        dest=self.work/"synced.ons"
        self.assertEqual(view.replay(job,dest),view.replay(job,dest))
        for pkg,op,scope,address in ((view.package,"rename",None,"id"),(view.package,"move",None,"path"),
                                     (view.package,"rename","1","path"),(dest,"rename",None,"path")):
            other=Refactor(pkg,op,scope,address)
            with self.assertRaisesRegex(ValueError,"different view"):
                other.replay(job,self.work/"stale.ons")
        self.assertFalse((self.work/"stale.ons").exists())
        call=[sys.executable,"-X","utf8",str(Path(__file__).with_name("refactor.py")),"rename",str(view.package)]
        packet=json.loads(subprocess.check_output([*call,"--address","path","--describe"]))
        self.assertEqual(packet["view"],view.view_id)
        request=self.work/"job.json"
        request.write_text(json.dumps(job,ensure_ascii=False),encoding="utf8")
        out=json.loads(subprocess.check_output([*call,str(dest),"--address","path","--request",str(request)]))
        self.assertEqual(out["changed"],list(task.targets))


if __name__=="__main__":
    unittest.main(verbosity=2)
