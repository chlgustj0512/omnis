"""Check every possible split in selected clusters, invalid UTF-8, long tails and publication."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,sys,subprocess
from text16_vectors import ROOT,SRC,EXE,OUT,read,digest,cli,official,save
IMAGE=OUT/"문자파일.obc"
SOURCES=["문자.omni","문자표.omni","이음표.omni","파일읽기.omni"]

def check():
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="원문 세기 ") as tmp:
        d=Path(tmp)
        src=d/"문자파일.omni"
        src.write_bytes(b'\n'.join((SRC/k).read_bytes() for k in SOURCES))
        assert src.read_bytes()==(OUT/src.name).read_bytes()
        binary=d/IMAGE.name
        cli("build",src,binary)
        assert digest(binary)==digest(IMAGE)
        f=d/"입력 한글.txt"
        dest=d/"결과.json"
        steps=[]
        def run(payload,*extra):
            f.write_bytes(payload)
            p=subprocess.run([EXE,"fold-files",binary,"문자::준비","문자::누적","문자::완료",
                              "--read-file",f,*extra,"--write-text",dest],capture_output=True,timeout=90)
            assert f.read_bytes()==payload
            return p
        def count(word,want):
            raw=word.encode()
            p=run(raw)
            assert not p.returncode and not p.stderr,(p.stdout[:300],p.stderr[:300])
            doc=json.loads(p.stdout)
            assert doc["phase"]=="finish" and doc["sha256"]==digest(dest)
            chunks=max(1,(len(raw)+511)//512)
            assert doc["bytesRead"]==len(raw) and doc["chunks"]==chunks
            value=read(dest)
            assert value==dict(bytes=len(raw),scalars=len(word),graphemes=want),(value,want)
            steps.append(dict(**value,chunks=chunks))
            dest.rename(d/f"검증{len(steps)}.json")
        count("",0)
        count("한"*10000,10000)
        count("가"*100000,100000)
        count("a"+"\u0301"*15102,1)
        count("🇰"*1025,513)
        count("👨‍👩‍👧‍👦"*200,200)
        count("\ufeff한",2)
        # LF is a separate boundary on both sides except after CR. Use a vertical tab instead.
        rows=list(official())
        count("\v".join(s for s,_ in rows),sum(len(v)-1 for _,v in rows)+len(rows)-1)
        long=steps.copy()
        for w,want in [("한",1),("é",1),("👩🏾‍🚀",1),("👨‍👩‍👧‍👦",1),("🇰🇷🇺🇸🇨",3),
                       ("क्ष",1),("क्\u200dष",1),("\r\n",1),("1️⃣",1),("⛹️‍♀️",1)]:
            for start in range(1,len(w.encode())):
                n=512-start
                count("a"*n+w+"z",n+want+1)
        bad=[b"\x80",b"\xc0\xaf",b"\xe0\x80\x80",b"\xed\xa0\x80",b"\xf4\x90\x80\x80",
             b"\xf5\x80\x80\x80",b"\xf0",b"\xf0\x9f",b"\xf0\x9f\x98",b"\xf0\x9f\x98a",b"\x00"]
        errors=0
        for prefix in (0,509,510,511,512):
            for raw in bad:
                p=run(b'a'*prefix+raw)
                assert p.returncode==1 and not dest.exists()
                doc=json.loads(p.stdout)
                assert doc["error"]==("E_TEXT_NUL" if raw==b'\0' else "E_UTF8")
                assert doc["phase"]==("finish" if raw in bad[6:9] else "step")
                errors+=1
        other=d/"두번째.txt";other.write_bytes(b"x")
        p=run(b"first","--read-file",other)
        assert p.returncode==1 and json.loads(p.stdout)["error"]=="E_INPUT_COUNT" and not dest.exists()
        dest.write_bytes(b"keep")
        p=run(b"untouched")
        assert p.returncode and dest.read_bytes()==b"keep"
        return dict(image=digest(binary),chunkBytes=512,examples=long,crossings=len(steps)-len(long),
            wrongInputs=errors,originalPreserved=True,rejectSecondFile=True,noOverwrite=True,officialJoined=len(rows))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check()
    save(OUT/"stream.json",result)
    print(result)
