"""Test the OBC1 reader independently of the writer, and the public build path."""
from hashlib import sha256
import json
import os
import subprocess
import unittest

from test_collections import EXE, ROOT, NativeFixture

MAGIC = b"OBC1\r\n\x1a\n"


def seal(body):
    return body + sha256(body).hexdigest().encode()


def instruction(op, type_id, *operands):
    # All fixture numbers fit in one byte.
    return bytes([op, 0, 1, type_id, *operands])


NUMBER = instruction(1, 1, 2, 51, 55)  # 37
RETURN = instruction(9, 1)
END = instruction(17, 0)


def body(*code, locals_=(), iterators=0, name=b"main"):
    origins = b"\x06a.omni\x01\x011\x00\x01"
    signature = bytes([len(name)]) + name + bytes([0, 1, 0, len(locals_), *locals_])
    return (MAGIC + bytes([1, 0]) + origins + bytes([6, 1]) + signature
            + bytes([iterators, len(code)]) + b"".join(code))


class Bytecode(NativeFixture):
    def setUp(self):
        super().setUp()
        self.image = self.base / "선수.obc"

    def launch(self, *args, status=0, cwd=None):
        result = subprocess.run([EXE, *args], cwd=cwd or self.base,
                                env={**os.environ, "PATH": ""}, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertFalse(result.stdout if status else result.stderr)
        return result.stderr if status else result.stdout

    def test_deterministic_relocated_image(self):
        self.source.write_bytes((ROOT / "examples/records/선수.omni").read_bytes())
        self.launch("build", self.source, self.image)
        blob = self.image.read_bytes()
        self.assertEqual(blob, seal(blob[:-64]))
        self.assertTrue(blob.startswith(MAGIC))
        self.assertNotIn(str(self.base).encode(), blob)
        self.assertNotIn(self.source.read_bytes(), blob)
        another = self.base / "other.obc"
        self.launch("build", self.source, another)
        self.assertEqual(another.read_bytes(), blob)
        self.source.unlink()
        folder = self.base / "이동"
        folder.mkdir()
        target = self.image.rename(folder / "game.bin")
        self.launch("check", target.name, cwd=folder)
        for entry, expected in [("득점전후", "[30, 35]"), ("누구", "민지"), ("별명확인", "없음")]:
            self.assertEqual(self.launch("run", target.name, entry, cwd=folder).decode().strip(), expected)

    def test_existing_package_and_output_protection(self):
        self.pkg.write_bytes((ROOT / "examples/package/점수.ons").read_bytes())
        self.launch("build", self.pkg, self.image)
        original = self.image.read_bytes()
        self.launch("build", self.pkg, self.image, status=2)
        self.assertEqual(self.image.read_bytes(), original)
        self.pkg.unlink()
        self.assertEqual(self.launch("run", self.image).strip(), b"5")

    def test_source_error_map_survives(self):
        marker = "249bf0b8-6110-4fb7-ad0f-310f814af393"
        text = ("1 function name:main\n1-1 output type:integer\n1-2 return value:f(0)\n"
                "2 function name:f\n2-1 input name:a type:integer\n2-2 output type:integer\n"
                f'2-3 return value:(\n 9 % a) @id:"{marker}"\n')
        self.source.write_text(text, encoding="utf-8")
        expected = self.launch("run", self.source.name, status=2)
        self.assertIn(b":8 [2-3] E_ZERO_DIVIDE", expected)
        self.assertIn(marker.encode(), expected)
        self.launch("build", self.source, self.image)
        self.source.unlink()
        self.assertEqual(self.launch("run", self.image, status=2), expected)

    def test_library(self):
        self.source.write_text("1 function name:f\n1-1 input name:a type:integer\n"
                               "1-2 output type:integer\n1-3 return value:a\n", encoding="utf-8")
        self.launch("build", self.source, self.image)
        self.launch("check", self.image)
        self.assertIn(b"E_ENTRY", self.launch("run", self.image, "f", status=2))

    def test_independent_file(self):
        self.image.write_bytes(seal(body(NUMBER, RETURN, END)))
        self.assertEqual(self.launch("run", self.image).strip(), b"37")
        self.image.write_bytes(seal(body(NUMBER, bytes([9+32, 1]), bytes([17+32+64]))))
        self.assertEqual(self.launch("run", self.image).strip(), b"37")
        self.reject(seal(body(bytes([32+64]), NUMBER, RETURN, END)))

    def reject(self, blob):
        self.image.write_bytes(blob)
        self.assertIn(b"E_OBC", self.launch("check", self.image, status=2))

    def test_framing(self):
        valid = body(NUMBER, RETURN, END)
        self.reject(seal(valid)[:-1] + b"x")
        for n in range(len(valid)):
            self.reject(seal(valid[:n]))
        for invalid in (valid + b"\x00", MAGIC + b"\x02" + valid[9:],
                        MAGIC + b"\x81\x00" + valid[9:], body(NUMBER, RETURN, END, name=b"\xff"),
                        body(NUMBER, RETURN, END, name="가".encode())):
            self.reject(seal(invalid))

    def test_invalid_instructions_with_valid_checksum(self):
        for code in ([RETURN, END], [NUMBER, RETURN, instruction(99, 0), END],
                     [instruction(10, 0, 6), END], [instruction(10, 0, 0), END],
                     [instruction(2, 1, 0), RETURN, END], [instruction(1, 3, 1), RETURN, END],
                     [instruction(8, 1, 0, 1, 0), RETURN, END], [NUMBER, RETURN]):
            self.reject(seal(body(*code)))

    def test_initialization_required_on_every_path(self):
        branch = instruction(11, 3, 4, 2, 4)
        code = [instruction(1, 3, 1), branch, NUMBER, instruction(3, 1, 0),
                instruction(2, 1, 0), RETURN, END]
        self.reject(seal(body(*code, locals_=[1])))
        self.reject(seal(body(instruction(16, 1, 0, 0, 1), NUMBER, RETURN, END, iterators=1)))
        self.image.write_bytes(seal(body(NUMBER, instruction(3, 1, 31), instruction(2, 1, 31),
                                         RETURN, END, locals_=[1]*32)))
        self.assertEqual(self.launch("run", self.image).strip(), b"37")


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Bytecode))
    report = {"suite": "bytecode", "methods": result.testsRun, "passed": result.wasSuccessful(),
              "executable_sha256": sha256(EXE.read_bytes()).hexdigest()}
    (ROOT / "build" / (EXE.stem + "-bytecode.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
