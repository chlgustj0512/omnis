"""Check native declaration lookup against the independently stored ONS tree."""
import json
import unicodedata
import unittest

from test_collections import ROOT, NativeFixture


class Find(NativeFixture):
    game = ROOT / "examples/modules/점수.ons"

    def find(self, path, *opts):
        return json.loads(self.cli("find", path, *opts))

    def test_catalog_includes_named_nodes_once_under_stored_root(self):
        doc = json.loads(self.game.read_bytes())
        nodes = {n["id"]: n for n in doc["nodes"]}
        parent = {e["id"]: n["id"] for n in nodes.values() for e in n["children"]}
        report = self.find(self.game)
        self.assertEqual((report["packageId"], report["revision"]), (doc["packageId"], doc["revision"]))
        found = {m["declaration"]["id"]: m for m in report["matches"]}
        self.assertEqual(len(found), len(report["matches"]))
        self.assertEqual(set(found), {uid for uid,n in nodes.items() if "name" in n["attributes"]})
        for uid, row in found.items():
            decl = row["declaration"]
            self.assertEqual((decl["kind"], decl["name"]), (nodes[uid]["kind"], nodes[uid]["attributes"]["name"]))
            root = uid
            while root in parent:
                root = parent[root]
            self.assertEqual(row.get("owner", decl)["id"], root)
        self.assertEqual(len(self.find(self.game, "--name", "보너스", "--kind", "함수")["matches"]), 2)
        args = ["--name", unicodedata.normalize("NFD", "점수"), "--kind", "칸", "--module", "경기"]
        row, = self.find(self.game, *args)["matches"]
        self.assertEqual(row["owner"]["module"], "경기")
        self.assertEqual(self.find(self.game, "--prefix", "점", "--within", row["owner"]["id"])["matches"], [row])
        self.assertEqual(self.find(self.game, "--name", "없는이름")["matches"], [])
        self.assertEqual([r["declaration"]["name"] for r in self.find(self.game, "--kind", "함수", "--module", "")["matches"]], ["주함수"])

    def test_source_sparse_dense_and_keywords_as_identifiers(self):
        self.source.write_text('8 function main\n8-5 output integer\n8-9 const `반환` value:1\n'
                               '8-14 const `return` value:2\n8-15 return `return`+`반환`\n', encoding="utf8")
        sparse = self.find(self.source, "--name", "반환", "--within", "8")
        self.assertNotIn("revision", sparse)
        decl = sparse["matches"][0]["declaration"]
        self.assertNotIn("id", decl)
        self.assertEqual(decl["path"], "8-9")
        dense = self.find(self.source, "--name", "return", "--within", "1", "--dense")
        self.assertEqual(dense["matches"][0]["declaration"]["path"], "1-3")
        self.assertEqual(self.find(self.source, "--name", "Return")["matches"], [])
        self.cli("find", self.source, "--name", "main", "--prefix", "m", error="E_VIEW")
        self.cli("find", self.source, "--kind", error="E_VIEW")
        self.cli("find", self.source, "--within", "999", error="E_ID")
        self.cli("find", self.source, "--banana", "main", error="E_VIEW")

    def test_invalid_source_and_stale_revision_are_rejected(self):
        self.source.write_text("1 function main\n1-1 output integer\n1-2 return false\n",encoding="utf8")
        self.cli("find", self.source, "--name", "main", error="E_TYPE")
        self.pkg.write_bytes(self.game.read_bytes().replace('보너스'.encode(), '변경됨'.encode(), 1))
        self.cli("find", self.pkg, error="E_PACKAGE")


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Find))
    raise SystemExit(not result.wasSuccessful())
