"""Public lookup modes and failure states, including reads whose type is still unknown."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "experiments/ai_view/source_bindings.py"
sys.path.insert(0, str(CLIENT.parent))
from binding_table import expand_targets, field_usage, target_table


class BindingViewTests(unittest.TestCase):
    def query(self, file, row, *options, code=0):
        proc = subprocess.run([sys.executable, "-X", "utf8", CLIENT, file, row, *options], capture_output=True)
        self.assertEqual(proc.returncode, code, proc.stderr.decode())
        return json.loads(proc.stdout)

    def test_cli_preserves_exact_receipt_and_revision(self):
        file = ROOT / "output/source-binding-0.23/점수원문.omni"
        original = file.read_bytes()
        full = self.query(file, "2-3")
        table = self.query(file, "2-3", "--target-table", "--expect-sha256", full["review"])
        self.assertEqual(expand_targets(table), full)
        result = self.query(file, "2-3", "--field-occurrence", "1")
        only, = [r for r in full["bindings"] if r["role"] == "field"]
        self.assertEqual(result["selection"], only)
        self.assertIn("id", only["declaration"])
        self.assertEqual(result["count"], {"state":"exact","known":1,"unresolved":0})
        self.assertEqual(self.query(file, "2-3", "--field-occurrence","2",code=1)["selection"], "missing")
        for args in (("--target-table",), ("--field-occurrence","1")):
            stale = self.query(file, "2-3", *args, "--expect-sha256", "0"*64, code=1)
            self.assertEqual(stale["status"], "stale")
            self.assertNotIn("selection",stale)
            self.assertNotIn("targets",stale)
        self.assertEqual(file.read_bytes(), original)
        self.assertEqual(full["review"], sha256(original).hexdigest())

    def test_unresolved_does_not_become_no_reads(self):
        src = ("1 function main\n1-1 output integer\n1-2 const r value:R(x:2)\n"
               "1-3 match list.at([R(x:3)],1)\n1-3-1 case some(v)\n1-3-1-1 return r.x+v.x\n"
               "1-3-2 case none\n1-3-2-1 return 0\n2 record R\n2-1 field x type:integer\n")
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "칸.omni"
            file.write_bytes(src.encode())
            opts = file,"1-3-1-1"
            selected = self.query(*opts,"--field-occurrence","2")
            self.assertEqual(selected["count"],{"state":"exact","known":2,"unresolved":0})
            self.assertEqual(selected["selection"]["declaration"]["path"],"2-1")
            # No record supplies the element type of an empty, unannotated list.
            file.write_bytes(src.replace("[R(x:3)]","[]").encode())
            full = self.query(*opts, code=1)
            self.assertEqual(full["status"], "incomplete")
            self.assertEqual(expand_targets(self.query(*opts,"--target-table",code=1)),full)
            known = self.query(*opts,"--field-occurrence","1",code=1)
            unknown = self.query(*opts,"--field-occurrence","2",code=1)
            self.assertEqual(known["count"], {"state":"lower-bound","known":1,"unresolved":1})
            self.assertEqual(unknown["count"], {"state":"unknown"})
            file.write_bytes(src.replace("r.x+v.x","r.absent").encode())
            rejected = self.query(*opts,code=2)
            self.assertEqual(expand_targets(self.query(*opts,"--target-table",code=2)),rejected)
            self.assertEqual(self.query(*opts,"--field-occurrence","1",code=2)["status"], "unresolved")

    def test_table_indexes_complete_records_and_keeps_candidate_role(self):
        target = {"source":0,"path":"1-1","name":"점수","kind":"field"}
        bindings = [{"role":"field","state":"found","declaration":target},
                    {"role":"field","state":"E_FIELD","candidate":target},
                    {"role":"field","state":"found","declaration":{**target,"source":1}},
                    {"role":"field","state":"found","declaration":{**target,"id":"from-source"}}]
        full = {"status":"unresolved","bindings":bindings}
        original = copy.deepcopy(full)
        table = target_table(full)
        self.assertEqual(len(table["targets"]),3)
        self.assertEqual(table["bindings"][0]["declaration"], table["bindings"][1]["candidate"])
        self.assertEqual(expand_targets(json.loads(json.dumps(table))),full)
        self.assertEqual(full,original)
        self.assertEqual(field_usage(table,1),field_usage(full,1))
        for value in (-1,True,3,None,"0"):
            damaged = copy.deepcopy(table)
            damaged["bindings"][0]["declaration"] = value
            with self.assertRaises(ValueError):
                expand_targets(damaged)
        with self.assertRaises(ValueError):
            expand_targets({**table,"format":"newer-format"})


if __name__ == "__main__":
    unittest.main()
