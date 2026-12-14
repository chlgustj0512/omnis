"""Run identical native words on the seed board and Unicorn. No host syscalls."""
import hashlib
import json
import os
import operator
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/".tools/rv-check"))
import unicorn as uc
import elftools
from unicorn.riscv_const import UC_RISCV_REG_A0,UC_RISCV_REG_A1,UC_RISCV_REG_A2,UC_RISCV_REG_PC,UC_RISCV_REG_SP,UC_RISCV_REG_S2
from elftools.elf.elffile import ELFFile

EXE=Path(sys.argv[1] if len(sys.argv)>1 else ROOT/"build/omnis.exe").resolve()
R=0x10000
MIN,MAX=-(1<<63),(1<<63)-1
runs=[]
def digest(raw): return hashlib.sha256(raw).hexdigest()
def program(expr,typ="integer"): return f"1 function main\n1-1 output {typ}\n1-2 return {expr}\n"

def independent(raw):
    u=uc.Uc(uc.UC_ARCH_RISCV,uc.UC_MODE_RISCV64)
    u.mem_map(R,(len(raw)+4095)&~4095,uc.UC_PROT_READ|uc.UC_PROT_EXEC)
    u.mem_write(R,raw)
    u.mem_map(0x200000,0x20000,uc.UC_PROT_READ|uc.UC_PROT_WRITE)
    try:
        u.emu_start(R,R+len(raw),timeout=4000000,count=32000000)
    except uc.UcError as e:
        assert e.errno==uc.UC_ERR_INSN_INVALID,e
    else:
        raise AssertionError("expected EBREAK")
    pc=u.reg_read(UC_RISCV_REG_PC)
    assert R<=pc<R+len(raw) and bytes(u.mem_read(pc,4))==b"\x73\0\x10\0"
    a,tag=(u.reg_read(r) for r in (UC_RISCV_REG_A0,UC_RISCV_REG_A1))
    assert tag in (0,1,2,3,4,5,7,8,9,10,11,12) or 64<=tag<=191
    if tag==0: value=str(a-(1<<64) if a>MAX else a)
    elif tag<=2:
        assert a<=tag
        value=["거짓","참","모름"][a]
    elif tag>=64:
        w=1+tag%64
        failed=u.reg_read(UC_RISCV_REG_A2) if tag>=128 else 0
        assert failed in (0,1)
        if failed: value='실패("E_RANGE")'
        else:
            assert a<2**w
            bits="0b"+format(a,f"0{w}b")
            value=f"성공({bits})" if tag>=128 else bits
    elif tag==7: value=str(a)
    elif tag in (8,9):
        failed=u.reg_read(UC_RISCV_REG_A2)
        assert failed in (0,1)
        value='실패("E_RANGE")' if failed else f'성공({a-2**64 if tag==8 and a>MAX else a})'
    elif tag==11:
        # Read raw limbs independently. No compiler or board routines are used.
        import math
        assert 0x208160<=a<0x21c000 and a%8==0
        limit=0x20c000 if a<0x20c000 else 0x214000 if a<0x214000 else 0x21c000
        def cell():
            nonlocal a
            assert a<limit
            a+=8
            return int.from_bytes(u.mem_read(a-8,8),"little")
        def magnitude():
            n=cell()
            assert n<=456
            digits=[cell() for _ in range(n)]
            assert all(0<=v<10**9 for v in digits) and (not digits or digits[-1])
            total=sum(x*10**(9*k) for k,x in enumerate(digits))
            assert total<10**4096
            return total
        sign=cell()
        if sign==2**64-1:sign=-1
        x=magnitude();y=magnitude()
        assert y>=1 and sign in (-1,0,1) and (sign==0)==(x==0) and math.gcd(x,y)==1
        value=str(sign*x)+(f"/{y}" if y!=1 else "")
    elif tag==12: value="E_DOMAIN"
    elif tag==10: value="E_ZERO_DIVIDE"
    else: value=["E_RV_RANGE","E_DOMAIN","E_RESOURCE"][tag-3]
    if tag<=2 or tag in (7,8,9,11) or tag>=64: assert u.reg_read(UC_RISCV_REG_SP)==0x220000
    return value,pc,u.reg_read(UC_RISCV_REG_S2)

def segment(path):
    with open(path,"rb") as f:
        elf=ELFFile(f)
        assert elf.elfclass==64 and elf.little_endian and elf.num_segments()==1
        assert elf["e_entry"]==R and elf["e_machine"]=="EM_RISCV" and elf["e_type"]=="ET_EXEC"
        p=elf.get_segment(0)
        assert (p["p_type"],p["p_flags"],p["p_offset"],p["p_vaddr"],p["p_align"])==("PT_LOAD",5,4096,R,4096)
        assert p["p_memsz"]==p["p_filesz"]==path.stat().st_size-4096
        return p.data()

class Rv(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/"build")
        self.addCleanup(self.tmp.cleanup)
        self.w=Path(self.tmp.name)
        self.src=self.w/"원본.omni"
        self.out=self.w/"계산.elf"

    def cli(self,*args,error=None):
        p=subprocess.run([EXE,*args],env=dict(os.environ,PATH=""),capture_output=True,timeout=15)
        if error:
            self.assertIn(p.returncode,(2,3),p)
            self.assertIn(error,p.stderr.decode())
            self.assertFalse(p.stdout)
            return p.stderr.decode().strip()
        self.assertEqual(p.returncode,0,p.stderr.decode())
        self.assertFalse(p.stderr)
        return p.stdout.decode().strip()

    def check(self,src,want,err=None,entry=None):
        self.src.write_bytes(src.encode())
        extra=[entry] if entry else []
        expected=str(want)
        out=self.w/(str(len(runs))+".elf")
        self.cli("build-rv64",self.src,out,*extra)
        raw=segment(out)
        value,pc,budget=independent(raw)
        self.assertEqual(value,err or expected,src)
        row=dict(source=digest(src.encode()),image=digest(raw),bytes=len(raw),value=value,stop=pc,budget=budget)
        if not err:
            stats=json.loads(self.cli("run-rv64",out,"--stats"))
            self.assertEqual(stats["value"],expected)
            self.assertEqual(self.cli("run",self.src,*extra),expected)
            row.update(stats)
        else:
            reason=self.cli("verify-rv64",out,self.src,*extra,error=err)
            self.assertIn(hex(pc),reason)
            self.assertNotIn("[-]",reason)
            if want is not None: self.assertEqual(self.cli("run",self.src,*extra),expected)
            elif err!="E_RV_RANGE": self.cli("run",self.src,*extra,error=err)
        runs.append(row)
        return row

    def test_examples(self):
        for file,want in [("01-혼용-더하기.omni",5),("03-함수와-분기.omni",10),("rv64/연속득점.omni",140)]:
            self.check((ROOT/"examples"/file).read_text(encoding="utf-8-sig"),want)
        self.check("1 function unused\n1-1 output rational\n1-2 return 1/3\n"
                   "2 function alt\n2-1 output integer\n2-2 return -18",-18,entry="alt")

    def test_signed(self):
        for n in [0,1,-1,2047,2048,2**32,MIN,MAX]: self.check(program(str(n)),n)
        pairs=[(MIN,-1),(MIN,1),(MIN,MIN),(MIN,MAX),(MAX,1),(MAX,2),(-1,0),
               (-3037000499,3037000499),(3037000500,3037000500)]
        rng=Random(836443)
        for _ in range(25):
            bits=rng.choice((31,48,63))
            pairs.append(tuple(rng.randrange(-2**bits,2**bits) for _ in range(2)))
        for a,b in pairs:
            for op,n in (("+",a+b),("-",a-b),("*",a*b)):
                self.check(program(f"({a}){op}({b})"),n,None if MIN<=n<=MAX else "E_RV_RANGE")
        self.check(program(f"-({MIN})"),-MIN,"E_RV_RANGE")

    def test_logic(self):
        for op,fn in zip(("<","<=",">",">=","=","!="),(operator.lt,operator.le,operator.gt,operator.ge,operator.eq,operator.ne)):
            for a,b in ((MIN,MAX),(9,9),(17,-9)):
                self.check(program(f"({a}){op}({b})","boolean"),"참" if fn(a,b) else "거짓")
        for a,x in enumerate(["false","true","논리.모름"]):
            self.check(program("not "+x,"logic"),["참","거짓","모름"][a])
            for b,y in enumerate(["false","true","논리.모름"]):
                for op in ("and","or","=","!="):
                    if op=="and": k=0 if 0 in (a,b) else max(a,b)
                    elif op=="or": k=1 if 1 in (a,b) else max(a,b)
                    else: k=2 if 2 in (a,b) else int((a==b)==(op=="="))
                    self.check(program(x+" "+op+" "+y,"logic"),["거짓","참","모름"][k])
        self.check(program("false and ((9223372036854775807 + 1) = 0)","boolean"),"거짓")
        self.check("""1 function main
1-1 output integer
1-2 if 논리.모름
1-2-1 then
1-2-1-1 return 1
1-2-2 else
1-2-2-1 return 2
1-2-3 모름일때
1-2-3-1 return 3""",3)

    def test_calls(self):
        src="""1 function sum
1-1 input n type:integer
1-2 output integer
1-3 if n=0
1-3-1 then
1-3-1-1 return 0
1-3-2 else
1-3-2-1 return n + sum(n-1)
2 function main
2-1 output integer
2-2 return sum(COUNT)"""
        self.check(src.replace("COUNT","62"),1953)
        self.check(src.replace("COUNT","63"),None,"E_RESOURCE")
        s="1 function take\n"+"".join(f"1-{i} input p{i} type:integer\n" for i in range(1,9))
        s+="1-9 output integer\n1-10 return "+"+".join(f"{i}*p{i}" for i in range(1,9))
        s+="\n2 function one\n2-1 output integer\n2-2 return 1\n3 function main\n3-1 output integer\n"
        self.check(s+"3-2 return 100+take("+",".join(f"p{i}:{i}*one()" for i in range(8,0,-1))+")",304)

    def test_loops(self):
        self.check("""1 function main
1-1 output integer
1-2 var x type:integer value:0
1-3 loop mode:while test:(x < 8)
1-3-1 set target:x value:x+1
1-3-2 loop mode:times count:5
1-3-2-1 if (x=3)
1-3-2-1-1 then
1-3-2-1-1-1 break target:"1-3"
1-3-2-1-2 else
1-3-2-1-2-1 continue target:"1-3"
1-4 return x""",3)
        src="1 function main\n1-1 output integer\n1-2 loop mode:times count:COUNT\n1-2-1 continue\n1-3 return 5"
        self.check(src.replace("COUNT","0"),5)
        self.check(src.replace("COUNT","-1"),None,"E_DOMAIN")
        self.check(src.replace("COUNT","1000000"),None,"E_RESOURCE")

    def test_long_jumps(self):
        src=("1 function main\n1-1 output integer\n1-2 var n type:integer value:9\n"
             "1-3 loop mode:times count:2\n"+"".join(
            f"1-3-{i} set target:n value:n+1\n" for i in range(1,121))+"1-4 return n")
        row=self.check(src,249)
        self.assertGreater(row["bytes"],8192)

    def test_raw_map_and_rebuild(self):
        self.src.write_text(program("9223372036854775807+1"),encoding="utf8")
        packed=self.w/"집.ons"
        self.cli("pack",packed,self.src)
        self.cli("build-rv64",packed,self.out)
        raw=self.w/"복사.bin"
        self.cli("build-rv64",packed,raw)
        self.assertEqual(raw.read_bytes(),segment(self.out))
        m=json.loads(self.cli("map-rv64",packed))
        self.assertEqual(m["sha256"],digest(raw.read_bytes()))
        tag,pc,_=independent(raw.read_bytes())
        self.assertEqual(tag,"E_RV_RANGE")
        f,=m["functions"]
        site=next(s for s in f["sites"][::-1] if s["pc"]<=pc)
        err=self.cli("verify-rv64",raw,packed,error=tag)
        self.assertIn(site["id"],err)
        self.assertIn(site["path"],err)
        self.cli("build-rv64",packed,raw,error="E_IO")
        self.assertEqual(raw.read_bytes(),segment(self.out))
        self.src.write_text(program("41"),encoding="utf8")
        self.cli("verify-rv64",raw,self.src,error="E_RV_MISMATCH")

    def test_six_views(self):
        packed=self.w/"게임.ons"
        # Unstamped declarations get random IDs. ONS sorts independent
        # roots by ID, so pin them before comparing across compiler builds.
        text=(ROOT/"examples/rv64/연속득점.omni").read_text(encoding="utf8")
        self.src.write_text("\n".join(line+f' @id:"10000000-0000-4000-8000-{n:012x}"'
                                      for n,line in enumerate(text.splitlines(),1) if line),encoding="utf8")
        self.cli("pack",packed,self.src)
        codes=[]
        for lang in ("ko","en","both"):
            for style in ("--compact","--explicit"):
                view=self.cli("show",packed,"--lang",lang,style)
                codes.append(self.check(view,140)["image"])
        self.assertEqual(len(set(codes)),1)

    def test_rejects_without_output(self):
        for src,kind in [(program("1/3","rational"),"E_RV_TYPE"),
                         (program("2^5"),"E_RV_OP"),(program(str(MAX+1)),"E_RV_RANGE"),
                         (program(str(MIN-1)),"E_RV_RANGE"),(program(str(2**128)),"E_RV_RANGE"),
                         (program("[1]","list<integer>"),"E_RV_TYPE")]:
            self.src.write_text(src,encoding="utf8")
            self.cli("build-rv64",self.src,self.out,error=kind)
            self.assertFalse(self.out.exists())

    def test_bad_files(self):
        self.src.write_text(program("5"),encoding="utf8")
        self.cli("build-rv64",self.src,self.out)
        good=self.out.read_bytes()
        for k in (0,4,18,24,32,56,64,68,72,80,96,112,4095):
            bad=bytearray(good)
            bad[k]^=1
            self.out.write_bytes(bad)
            self.cli("run-rv64",self.out,error="E_RV_FILE")
        raw=self.w/"bad.bin"
        # Illegal, ECALL, jump outside ROM, LD and SD outside RAM, jump to self.
        for word in (0,0x73,0x67,0x3003,0x3023,0x6f):
            raw.write_bytes(word.to_bytes(4,"little"))
            self.cli("run-rv64",raw,error="E_RESOURCE" if word==0x6f else "E_RV_BOARD")
        for content in (b"",b"123"):
            raw.write_bytes(content)
            self.cli("run-rv64",raw,error="E_RV_FILE")

if __name__=="__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Rv))
    report={"methods":result.testsRun,"passed":result.wasSuccessful(),"unicorn":uc.__version__,
            "pyelftools":elftools.__version__,"executable_sha256":digest(EXE.read_bytes()),"comparisons":runs}
    (ROOT/"build"/(EXE.stem+"-rv64.json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("independent comparisons",len(runs))
    raise SystemExit(not result.wasSuccessful())
