"""Build a private compiler with Omnis-generated RV64 field tables and signed bounds."""
from pathlib import Path
from hashlib import sha256
import os
import json
import shutil
import subprocess
import sys
import tempfile

from build_ownership import ROOT, SRC, BUILD, OUT, read, digest, splice

DEST=ROOT/"build/encoding"
BIN=DEST/"omnis.exe"
BASE=ROOT/"output/encoding-0.23"
PARENT=OUT/"omnis.exe"
INPUT=ROOT/"src/targets/rv64"
LAYOUT=INPUT/"명령배치.omni"
INC=INPUT/"fields.inc"


def table(rows,limits,image):
    # Reject extra fields, signed-width or alignment mismatches, aliasing
    # sources, holes, and shifts that C cannot express. Pin the OM-RV1 ABI.
    expected=[[128,32,8,32,0,-2048],[0,32,8,32,32,128],[0,0,8,32,32,-2048],
              [0,32,0,0,0,-1048576],[0,0,8,32,32,-4096]]
    if (type(rows)!=list or len(rows)!=5 or limits!=expected
            or any(type(n)!=int for row in limits for n in row)):
        raise ValueError("E_RV_ABI")
    for i,row in enumerate(rows):
        if (type(row)!=list or not 5<=len(row)<=33 or len(row)%4!=1
                or any(type(x)!=int for x in row) or row[0]!=[0,51,35,111,99][i]):
            raise ValueError("E_RV_SHAPE")
        used=[0]*6
        pos=0
        for j in range(1,len(row),4):
            k,start,mask,offset=row[j:j+4]
            if (not 1<=k<=6 or not 0<=start<32 or not 0<mask<=4095 or mask&(mask+1)
                    or offset!=pos or start+mask.bit_length()>32 or used[k-1]&(mask<<start)):
                raise ValueError("E_RV_SLICE")
            pos+=mask.bit_length()
            used[k-1]|=mask<<start
        widths=[max(0,(n if n>=0 else -2*n)-1) for n in limits[i]]
        widths[0]=127
        if i>=3:
            widths[-1]&=~1
        if pos!=32 or used!=widths or row[1:5]!=[1,0,127,0]:
            raise ValueError("E_RV_BITS")
    def array(v):
        return "{"+",".join(array(e) if isinstance(e,list) else str(e) for e in v)+"}"
    return (f'static const char rv_rules_sha[]="{sha256(image).hexdigest()}";\n'
            f'static const unsigned rv_length[]={array(list(map(len,rows)))};\n'
            f'static const unsigned rv_spec[][33]={array(rows)};\n'
            f'static const int rv_limits[][6]={array(limits)};\n')


def derive(tool,source):
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        obj=Path(d)/"fields.obc"
        def call(*args):
            p=subprocess.run([tool,*args],capture_output=True,env=dict(os.environ,PATH=""),timeout=60)
            if p.returncode or p.stderr:
                raise ValueError(p.stderr.decode())
            return json.loads(p.stdout)
        call("build",source,obj)
        rows,limits=[call("run",obj,name) for name in ("주함수","한도표")]
        blob=obj.read_bytes()
        return blob,table(rows,limits,blob),rows,limits


def stage(dest,source):
    dest.mkdir(parents=True,exist_ok=True)
    if digest(PARENT)!=read(OUT/"assembly.json")["binary"]:
        raise ValueError("E_PARENT")
    def write(path,text):
        f=dest/path
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_bytes(text.encode())
    for key,h in read(OUT/"assembly.json")["files"].items():
        assert digest(BUILD/key)==h
    for name in ["gates_front.inc","gates_net.inc","gate_words.h","readback_words.inc","readback_imports.inc",
                 *(p.relative_to(BUILD) for p in (BUILD/"stage").rglob("*") if p.is_file())]:
        f=BUILD/name
        assert digest(f)==digest(BUILD/"independent"/name)
        write(name,f.read_text("utf8"))
    obj,header,_,_=derive(PARENT,source)
    (dest/"fields.obc").write_bytes(obj)
    write("generated_fields.h",header)
    write("fields.inc",INC.read_text("utf8"))
    normal=(ROOT/"src/seed/rv64.inc").read_text("utf8")
    exact=(ROOT/"src/seed/rv_exact.inc").read_text("utf8")
    normal=splice(normal,"static void rv_i(", '#include "fields.inc"\nstatic void rv_i(')
    for old,new in (
        ("rv_word(e,((unsigned)imm<<20)|(rs<<15)|(fn<<12)|(rd<<7)|opcode);","rv_fields(e,FORM_I,(int)opcode,rd,fn,rs,0,imm);"),
        ("rv_word(e,((unsigned)ext<<25)|(b<<20)|(a<<15)|(fn<<12)|(d<<7)|0x33);","rv_fields(e,FORM_R,0,d,fn,a,b,ext);"),
        ("rv_word(e,((u>>5)<<25)|(reg<<20)|(SP<<15)|(3<<12)|((u&31)<<7)|0x23);","rv_fields(e,FORM_S,0,0,3,SP,reg,(int)u);"),
        ("    unsigned u=(unsigned)delta;\n",""),
        ("rv_word(e,((u&0x100000)<<11)|((u&0x7fe)<<20)|((u&0x800)<<9)|(u&0xff000)|(rd<<7)|0x6f);","rv_fields(e,FORM_J,0,rd,0,0,0,delta);"),
        ("rv_word(e,(b<<20)|(a<<15)|(fn<<12)|(skip<<7)|0x63);","rv_fields(e,FORM_B,0,0,fn,a,b,skip);")):
        normal=splice(normal,old,new)
    exact=splice(exact,"rv_word(e,((off>>5)<<25)|(reg<<20)|(base<<15)|(3<<12)|((off&31)<<7)|0x23);",
                 "rv_fields(e,FORM_S,0,0,3,base,reg,(int)off);")
    for name,s in (("rv64.inc",normal),("rv_exact.inc",exact)):
        s=splice(s,"rv_word(e,RV_BREAK);","rv_fields(e,FORM_I,115,0,0,0,0,1);")
        assert "rv_word(e," not in s
        write(name,s)
    driver="stage/bootstrap/lower/standalone.inc"
    write(driver,splice((dest/driver).read_text("utf8"),"if(map) { rv_map(&machine);return 0; }",
            """if(map) {
            if(rv_explain) rv_details(&machine);
            rv_map(&machine);
            if(rv_explain) puts("}");
            return 0;
        }"""))
    anchor="int wmain(int argc,wchar_t **argv) {"
    write("compiler.c",splice((SRC/"gates.c").read_text("utf8"),anchor,anchor+"""
    if(argc>=2 && !wcscmp(argv[1],L"explain-rv64")) {
        if(argc<3 || !(argc=rv_show_args(argc,argv))) {
            SetConsoleOutputCP(CP_UTF8);
            om_fail("E_RV_PAGE","explain-rv64 [--page 페이지] 원본 [함수]를 확인하세요.");
        }
        return previous_board_main(argc,argv);
    }"""))

def build(dest=DEST,source=LAYOUT):
    stage(dest,source)
    exe=dest/'omnis.exe'
    zig=ROOT/".tools/zig-x86_64-windows-0.17.0/zig.exe"
    env=dict(os.environ,ZIG_GLOBAL_CACHE_DIR=str(ROOT/".tools/zig-cache/global"),
             ZIG_LOCAL_CACHE_DIR=str(ROOT/".tools/zig-cache/local"))
    flags=[zig,"cc","-target","x86_64-windows-gnu","-mcpu=x86_64","-Wall","-Wextra","-Werror","-pedantic","-O2","-g0"]
    obj=dest/"embedded.o"
    subprocess.run([*flags,"-std=c23","--embed-dir="+str(BUILD),"-c",SRC/"logic_data.c","-o",obj],env=env,check=True)
    includes=["-I"+str(x) for x in (dest,SRC,ROOT/"src/seed",ROOT/"src/bootstrap/lower",ROOT/"src")]
    more=[SRC/(k+".c") for k in ("checker","wiring_generator","checker_number","generator_number")]
    subprocess.run([*flags,"-s","-std=c11",*includes,"-DOMNIS_PORTABLE=1",dest/"compiler.c",*more,
                    ROOT/"src/seed/number.c",obj,"-municode","-lnormaliz","-lbcrypt","-o",exe],check=True,env=env)
    print(digest(exe))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    build()
