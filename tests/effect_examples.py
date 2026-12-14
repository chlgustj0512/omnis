"""Build deterministic public packages for the two independent file-reading calls."""
from pathlib import Path
import subprocess
import tempfile

from source_fixture import pin

ROOT=Path(__file__).resolve().parents[1]
EXAMPLES=ROOT/"examples/effects"


def build_packages(exe, destination):
    shared=("1 function 읽기 module:경기\n1-1 input 원본 type:file.source\n"
            "1-2 output result<option<integer>,file.error>\n"
            "1-3 const 표 value:propagate(file.open_read(원본))\n1-4 return file.byte_at(표,0)\n"
            "2 function 기존 module:경기 visibility:public\n2-1 input 원본 type:file.source\n"
            "2-2 output result<option<integer>,file.error>\n2-3 return 읽기(원본)\n"
            "3 function 예상 module:경기 visibility:public\n3-1 input 원본 type:file.source\n"
            "3-2 output result<option<integer>,file.error>\n3-3 return ")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as work:
        src=Path(work)/"effect.omni"
        for name,body in (("기준","ok(있음(65))"),("후보","읽기(원본)")):
            src.write_bytes(pin(shared+body+"\n","effect-score",1,True).encode())
            lib=destination/(name+".ons")
            subprocess.run([exe,"pack",lib,src],check=True,capture_output=True)
            subprocess.run([exe,"lock",destination/(name+".lock"),lib,"경기","리그"],check=True,capture_output=True)


if __name__=="__main__":
    build_packages(ROOT/"build/omnis.exe",EXAMPLES)
