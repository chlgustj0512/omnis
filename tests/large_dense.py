"""Check actual source translation across the old growth cliff and the board's true boundary."""
from build_dense import ROOT,BASE,BIN,PARENT,digest,execute
from check_frames import read,driver
from sums_rom import machine,unpack,raw_image,program
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import json,sys,subprocess

CAP=982864
EXAMPLE=ROOT/"src/dense/목록예제.omni"
HUGE=CAP-8


def length_program(n):
    return program('text.byte_length("'+'b'*n+'")').encode()


def edge(home,n,expected,old=False):
    folder=home/str(n)
    folder.mkdir()
    source=folder/"한도.omni"
    source.write_bytes(length_program(n))
    r=dict(size=n,source=digest(source))
    file=folder/"after.elf"
    if n>HUGE:
        run=subprocess.run([BIN,"build",source,file,"--rv64"],capture_output=True,timeout=240)
        err=run.stderr.decode()
        assert run.returncode and not run.stdout and not file.exists()
        assert all(s in err for s in (":3 [1-2]","E_RV_TEXT_LIMIT","982872","982864")),err
        r["after"]="E_RV_TEXT_LIMIT"
        return r
    execute(BIN,"build",source,file,"--rv64")
    data=file.read_bytes()
    raw=raw_image(data)
    code,pool=unpack(raw)
    assert pool==n.to_bytes(8,"little")+b"b"*n+b"\0"*((-n)%8)
    assert machine(raw)["result"]==execute(BIN,"run-rv64",file)==expected
    meta=json.loads(execute(BIN,"inspect-rv64",file))
    assert meta["text"]["bytes"]==len(pool) and meta["text"]["sha256"]==sha256(pool).hexdigest()
    r.update(after=digest(file),fileBytes=len(data),tableBytes=len(pool),result=expected)
    if old:
        before=folder/"before.elf"
        if n<=524288:
            execute(PARENT,"build",source,before,"--rv64")
            assert data==before.read_bytes()
            r["before"]=digest(before)
        else:
            execute(PARENT,"build",source,before,"--rv64",fail="E_RESOURCE")
            assert not before.exists()
            r["before"]="E_RESOURCE"
    if n==HUGE:
        assert r["source"]=="b6be2c927f178f7084ce74857184a2eb76af21f273c9244b6e862359f9267827"
        assert len(pool)==CAP
        obj=folder/"after.obc"
        execute(BIN,"build",source,obj)
        assert execute(BIN,"run",obj)==expected
        assert execute(BIN,"run",source)==expected
        assert execute(BIN,"verify-rv64",file,source)==expected
        r["object"]=digest(obj)
    return r


def splits(folder):
    rows=[]
    # Byte offsets are relative to the whole statement body passed to Omnis.
    for kind,encoded,decoded in [("ko","한","한"),("symbol","🪐","🪐"),("slash",r"\\","\\"),
                                 ("quote",r"\"","\""),("escape",r"\u0041","A")]:
        for split in range(1,len(encoded.encode())):
            prefix='return text.byte_at("'
            pad=1024-len(prefix.encode())-split
            text="b"*pad+encoded+"z"
            pos=pad+len(decoded.encode())-1
            expected=f"있음({decoded.encode()[-1]})"
            src=folder/f"{kind}-{split}.omni"
            src.write_bytes(program(f'text.byte_at("{text}",{pos})',"option<integer>").encode())
            hashes=[]
            for tool in (PARENT,BIN):
                obj=src.with_suffix(".before.obc" if tool==PARENT else ".after.obc")
                execute(tool,"build",src,obj)
                assert execute(tool,"run",obj)==expected
                hashes.append(digest(obj))
            assert hashes[0]==hashes[1]
            image=src.with_suffix(".elf")
            execute(BIN,"build",src,image,"--rv64")
            raw=raw_image(image.read_bytes())
            assert machine(raw)["result"]==expected==execute(BIN,"run-rv64",image)
            payload=unpack(raw)[1]
            assert payload[8:8+int.from_bytes(payload[:8],"little")]==("b"*pad+decoded+"z").encode()
            rows.append(dict(kind=kind,split=split,source=digest(src),obc=hashes[0],expected=expected))
    return rows


def invalid(home):
    rows=[]
    for key,tail in [("badEscape",b'\\q"'),("missing",b"abc"),("surrogate",b'\\ud800"'),
                     ("utf8",b'\xf0\x9f"'),("wrongType",b'x"+4')]:
        src=home/f"invalid-{key}.omni"
        src.write_bytes(b'1 function main\n1-1 output text\n1-2 return "'+b'b'*1023+tail+b'\n')
        errors=[]
        for tool in (PARENT,BIN):
            file=src.with_suffix(".obc")
            p=subprocess.run([tool,"build",src,file],capture_output=True,timeout=60)
            assert p.returncode and not p.stdout and not file.exists(),(key,p)
            errors.append(p.stderr.decode().replace(str(src),"<input>").strip())
        assert errors[0]==errors[1] and 'E_' in errors[0],errors
        rows.append(dict(name=key,error=errors[0],source=digest(src)))
    return rows


def check():
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        p=Path(tmp)
        small=splits(p)
        errors=invalid(p)
        print("PASS",len(small),"split points",len(errors),"diagnostics",flush=True)
        edges=[]
        for n in (524288,524289,HUGE,HUGE+1):
            edges.append(edge(p,n,str(n),True))
            print(n,edges[-1]["after"],flush=True)
    return dict(binary=digest(BIN),reference=digest(PARENT),edges=edges,errors=errors,splits=small)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    report=check()
    path=BASE/"large.json"
    if "--record" in sys.argv:
        driver.sealed(path,report)
    assert report==read(path)
    print("PASS",digest(path))
