"""Read the produced PE import directory without running an external inspector."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
data = (ROOT / "build/omnis.exe").read_bytes()


def u16(offset):
    return struct.unpack_from("<H", data, offset)[0]


def u32(offset):
    return struct.unpack_from("<I", data, offset)[0]


pe = u32(0x3C)
assert data[pe:pe+4] == b"PE\0\0"
coff, optional = pe + 4, pe + 24
assert u16(optional) == 0x20B
sections_start = optional + u16(coff + 16)
sections = []
for i in range(u16(coff + 2)):
    at = sections_start + 40 * i
    sections.append({"rva": u32(at + 12), "size": max(u32(at + 8), u32(at + 16)), "raw": u32(at + 20)})


def file_offset(rva):
    for section in sections:
        if section["rva"] <= rva < section["rva"] + section["size"]:
            return section["raw"] + rva - section["rva"]
    raise ValueError(f"Unmapped RVA: {rva}")


imports = []
offset = file_offset(u32(optional + 112 + 8))
while any(data[offset:offset+20]):
    name_at = file_offset(u32(offset + 12))
    imports.append(data[name_at:data.index(b"\0", name_at)].decode("ascii"))
    offset += 20
report = {"format": "PE32+", "machine": hex(u16(coff)), "sha256": sha256(data).hexdigest(), "direct_dll_imports": imports,
          "python_or_node_import": any("python" in x.lower() or "node" in x.lower() for x in imports),
          "limits": "실행 파일에 기록된 직접 DLL 의존을 읽었다. 운영체제 전체의 간접 의존 목록은 아니다."}
(ROOT / "build/pe-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False))
