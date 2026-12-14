"""Exercise semantic editing through the installed CLI, including failed saves."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import uuid
from runtime_compare import run_cli

ROOT = Path(__file__).resolve().parents[1]
EXE = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT / "build/omnis.exe"
SOURCE = '''1 function 이름:"차이"
1-1 입력 이름:a 종류:정수
1-2 입력 이름:b 종류:정수
1-3 출력 종류:정수
1-4 변수 이름:x 종류:정수 값:a
1-5 바꾸기 대상:x 값:(x-b)
1-6 반환 값:x
2 함수 이름:"main"
2-1 출력 종류:정수
2-2 상수 이름:x 값:"x"
2-3 반환 값:차이(b:4,a:9)
'''
TAG = re.compile(r'@id:"([^"]+)"')


class Editing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / "tmp")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.plain = self.base / "첫 문서.omni"
        self.plain.write_bytes(b"\xef\xbb\xbf"+SOURCE.replace("\n","\r\n").encode())
        self.saved = self.base / "저장.omni"
        self.cli("stamp",self.plain,self.saved)
        self.raw = self.saved.read_text(encoding="utf-8-sig")
        self.ids = {line.split()[0]:TAG.search(line)[1] for line in self.raw.splitlines()}

    def cli(self,*args,error=None):
        run = run_cli([str(EXE),*map(str,args)],timeout=12)
        if error:
            self.assertEqual(run.returncode,2,run.stderr)
            self.assertIn(error,run.stderr.decode())
            self.assertFalse(run.stdout)
        else:
            self.assertEqual(run.returncode,0,run.stderr.decode(errors="replace"))
        return run.stdout.decode().strip()

    def check_rejected(self,text,error):
        src = self.base / "수정본.omni"
        src.write_text(text,encoding="utf-8")
        out = self.base / "불가.omni"
        self.cli("stamp",src,out,error=error)
        self.assertFalse(out.exists())

    def test_preserved_format_and_idempotent_stamp(self):
        for value in self.ids.values():
            u=uuid.UUID(value)
            self.assertEqual((u.version,u.variant),(4,uuid.RFC_4122))
        self.assertEqual(len(self.ids),len(set(self.ids.values())))
        data=self.saved.read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(data.count(b"\r\n"),SOURCE.count("\n"))
        self.assertEqual(self.cli("run",self.saved),"5")
        out=self.base / "다시.omni"
        self.cli("stamp",self.saved,out)
        self.assertEqual(data,out.read_bytes())
        # Stamping inserts tags. The UTF-8 signature counts toward the reader's
        # byte budget, even when the body alone would just fit.
        newline_length=len(self.plain.read_bytes())
        padding=b" "*(1024*1024-len(data)+1)
        oversized_result=self.base/"확장.omni"
        self.plain.write_bytes(self.plain.read_bytes()+padding)
        self.assertLess(newline_length+len(padding),1024*1024)
        rejected=subprocess.run([str(EXE),"stamp",self.plain,oversized_result],capture_output=True,timeout=12)
        self.assertEqual(rejected.returncode,3)
        self.assertIn(b"E_RESOURCE",rejected.stderr)
        self.assertFalse(oversized_result.exists())

    def test_fresh_document_fresh_nodes(self):
        out=self.base / "신규.omni"
        self.cli("stamp",self.plain,out)
        self.assertTrue(set(self.ids.values()).isdisjoint(TAG.findall(out.read_text(encoding="utf-8-sig"))))

    def test_readable_view_preserves_text_and_line_endings(self):
        run=subprocess.run([str(EXE),"show",self.saved],capture_output=True,check=True)
        self.assertEqual(run.stdout,self.plain.read_bytes()[3:])
        dest=self.base/"표시.omni"
        self.cli("rename",self.saved,"1","차액",dest)
        view=self.cli("show",dest)
        self.assertIn('값:차액(b:4,a:9)',view)
        self.assertNotIn('@id:',view)
        self.assertIn('이름:x 값:"x"',view)

    def test_rename_every_reference_kind(self):
        src=self.saved
        for i,(path,name) in enumerate([("1","새 함수"),("1-1","왼쪽"),("1-2","오른쪽"),("1-4","합 계")]):
            dest=self.base / f"{i}.omni"
            self.cli("rename",src,self.ids[path],name,dest)
            text=dest.read_text(encoding="utf-8-sig")
            self.assertEqual(set(TAG.findall(text)),set(self.ids.values()))
            self.assertEqual(self.cli("run",dest),"5")
            self.assertIn('이름:x 값:"x"',text)
            self.assertIn('이름:"'+name+'"',text)
            src=dest
        self.assertEqual(text.count(chr(96)+'합 계'+chr(96)+'@"'),3)

    def test_beginner_path_selection_from_plain_source(self):
        out=self.base / "간단.omni"
        self.cli("rename",self.plain,"1","차액",out)
        self.assertIn('차액',out.read_text(encoding="utf-8-sig"))
        self.assertEqual(self.cli("run",out),"5")

    def test_stale_labels_and_input_reordering(self):
        swapped=self.raw.replace("1-1 입력","1-A 입력").replace("1-2 입력","1-1 입력").replace("1-A 입력","1-2 입력")
        src=self.base/"이동.omni"
        src.write_text(swapped.replace('a@"','b@"').replace('차이@"','다른함수@"'),encoding="utf-8")
        self.assertEqual(self.cli("run",src),"5")
        out=self.base/"수정.omni"
        self.cli("stamp",src,out)
        self.assertNotIn('다른함수',out.read_text(encoding="utf-8"))
        self.assertEqual(self.cli("run",out),"5")

    def test_invalid_id_targets_and_tags(self):
        for bad in [str(uuid.uuid4()),self.ids["2-2"],self.ids["1-4"],self.ids["1"]]:
            self.check_rejected(self.raw.replace('a@"'+self.ids["1-1"],'a@"'+bad),"E_ID")
        self.check_rejected(self.raw.replace('차이@"'+self.ids["1"],'차이@"'+self.ids["1-1"]),"E_ID")
        self.check_rejected(self.raw.replace('대상:x@"'+self.ids["1-4"],'대상:x@"'+self.ids["2-2"]),"E_ID")
        self.check_rejected(self.raw.replace(self.ids["1-2"],self.ids["1-1"]),"E_ID")
        self.check_rejected(self.raw.replace(self.ids["1"],"not-a-uuid"),"E_ID")
        self.check_rejected(self.raw.replace(self.ids["1"],str(uuid.uuid1())),"E_ID")

    def test_deleted_definition_does_not_rebind_by_spelling(self):
        self.check_rejected(self.raw.replace('@id:"'+self.ids["1"]+'"','@id:"'+str(uuid.uuid4())+'"'),"E_ID")

    def test_collisions_and_refused_saves(self):
        original=self.saved.read_bytes()
        out=self.base/"결과.omni"
        self.cli("rename",self.saved,"1-1","b",out,error="E_NAME")
        self.cli("rename",self.saved,"2","다른시작",out,error="E_ENTRY")
        self.cli("rename",self.saved,"1-3","다른이름",out,error="E_ID")
        self.assertFalse(out.exists())
        self.cli("stamp",self.saved,self.saved,error="E_IO")
        self.assertEqual(self.saved.read_bytes(),original)
        out.write_bytes(b"existing")
        self.cli("rename",self.saved,"1","새 이름",out,error="E_IO")
        self.assertEqual(out.read_bytes(),b"existing")
        self.assertEqual(list(self.base.glob("*.omnis-*")),[])

    def test_unicode_names_escape_and_normalize(self):
        for i,name in enumerate(['참', 'and', '1+2', '두 단어', 'a"b', 'a'+chr(96)+'b', 'a\\b', '가']):
            dest=self.base/f"escape{i}.omni"
            self.cli("rename",self.saved,"1-4",name,dest)
            self.assertEqual(self.cli("run",dest),"5")

    def test_one_writer_wins(self):
        out=self.base/"공동.omni"
        def save(name):
            return subprocess.run([str(EXE),"rename",str(self.saved),"1",name,str(out)],capture_output=True,timeout=12).returncode
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(save,["첫째","둘째"])),[0,2])
        self.assertEqual(self.cli("run",out),"5")

    def test_single_input_shorthand_and_nested_calls(self):
        self.plain.write_text('1 함수 이름:두배\n1-1 입력 이름:x 종류:정수\n1-2 출력 종류:정수\n1-3 반환 값:(x*2)\n'
                              '2 함수 이름:main\n2-1 출력 종류:정수\n2-2 반환 값:두배(두배(3))\n',encoding="utf-8")
        out=self.base/"중첩.omni"
        self.cli("stamp",self.plain,out)
        self.assertEqual(self.cli("run",out),"12")
        self.assertEqual(out.read_text(encoding="utf-8").count('":'),2)

    def test_scope_siblings_not_renamed_together(self):
        self.plain.write_text('1 함수 이름:main\n1-1 출력 종류:정수\n1-2 조건 값:거짓\n1-2-1 참일때\n'
                              '1-2-1-1 상수 이름:x 값:3\n1-2-1-2 반환 값:x\n1-2-2 거짓일때\n'
                              '1-2-2-1 상수 이름:x 값:4\n1-2-2-2 반환 값:x\n',encoding="utf-8")
        out=self.base/"두갈래.omni"
        self.cli("rename",self.plain,"1-2-1-1","왼쪽",out)
        self.assertEqual(out.read_text(encoding="utf-8").count("왼쪽"),2)
        self.assertEqual(self.cli("run",out),"4")


if __name__=="__main__":
    result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Editing))
    report={"suite":"semantic-edit","methods":result.testsRun,"passed":result.wasSuccessful(),
            "executable_sha256":hashlib.sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-identity.json")).write_text(json.dumps(report,indent=2),encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
