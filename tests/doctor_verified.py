"""Check every independent diagnostic state, read-only scope and host transform boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import json,subprocess,sys
from check_frames import read,driver
from bootstrap_host import check_plan, direct_seed
from build_verified import ROOT,BASE,BIN,DEST,execute,digest,verify_predecessor


def invoke(*args):
    return subprocess.run([BIN,*args],capture_output=True,timeout=45)


def doctor():
    manifest=read(DEST/"doctor.json")
    assert manifest["engine"]=="omnis" and manifest["mode"]=="embedded" and manifest["ok"]
    assert manifest==json.loads(execute(BIN,"doctor","--json"))
    names=[r["file"] for r in manifest["items"]]
    assert names=="generator.obc contracts.obc profile.obc spans.obc quantities.obc contrast.obc logic.obc relocation.obc doctor.obc".split()
    assert "9개 중 9개 일치" in execute(BIN,"doctor")
    for item in manifest["items"]:
        f=DEST/item["file"]
        assert item["expectedBytes"]==item["actualBytes"]==f.stat().st_size
        assert item["expectedSha256"]==item["actualSha256"]==digest(f)
        assert item["state"]=="ok"
    invalid=[["--dir"],["--dir",""],["--dir","--json"],["--dir",DEST,"--dir",DEST],["--json","--json"],["unknown"]]
    for args in invalid:
        r=invoke("doctor",*args)
        assert r.returncode and b"E_ARGUMENT" in r.stderr and not r.stdout
    outcomes=[]
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="구성 사본 ") as tmp:
        def test(errors):
            folder=Path(tmp)/str(len(outcomes))
            folder.mkdir()
            expected=[]
            for i,item in enumerate(manifest["items"]):
                name=item["file"]
                state=errors.get(i,"ok")
                blob=(DEST/name).read_bytes()
                path=folder/name
                if state=="changed":
                    blob=bytes([blob[0]^1])+blob[1:]
                if state=="size":
                    blob=blob[:-1]
                if state=="unreadable":
                    path.mkdir()
                elif state!="missing":
                    path.write_bytes(blob)
                actual=None if state in ("missing","unreadable") else len(blob)
                h=sha256(blob).hexdigest() if state in ("changed","ok") else None
                expected.append(dict(item,state=state,actualBytes=actual,actualSha256=h))
            (folder/"다른파일.obc").write_bytes(b"unrelated")
            def snapshot():
                return {f.name:digest(f) if f.is_file() else None for f in folder.iterdir()}
            before=snapshot()
            r=invoke("doctor","--dir",folder,"--json")
            doc=json.loads(r.stdout)
            assert (r.returncode!=0)==bool(errors)==(b"E_COMPONENT" in r.stderr)
            assert doc==dict(manifest,items=expected,ok=not errors,mode="folder"),doc
            assert snapshot()==before
            outcomes.append([item for item in doc["items"] if item["state"]!="ok"])
        test({})
        for state in ("missing","size","changed","unreadable"):
            for i in range(9):
                test({i:state})
        test({0:"changed",1:"size",3:"missing",8:"unreadable"})
        r=invoke("doctor","--json","--dir",Path(tmp)/"없음")
        assert r.returncode and [v["state"] for v in json.loads(r.stdout)["items"]]==["missing"]*9
    return dict(manifest=manifest,folders=outcomes,nonexistent=True,badArguments=len(invalid))


def views():
    profile=direct_seed(read(DEST.parent/"rebuild.json"))
    if profile:
        return dict(plan=check_plan(DEST,profile),views=[],failures=[])
    rows=read(DEST/"views.json")
    source=ROOT/"src/assembly/호스트조립.omni"
    source_lines=(ROOT/"src/seed/circuit.inc").read_bytes().splitlines(keepends=True)
    def changed(line):
        lines=source_lines.copy()
        lines[line-1]=b"replaced\n"
        return b"".join(lines)
    circuit=b"".join(source_lines)
    bad=[]
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="조립 오류 ") as tmp:
        p=Path(tmp)
        def check(data,reason,repeat=False,program=DEST/"view.obc"):
            origin=p/"입력.inc"
            origin.write_bytes(data)
            dst=p/"발행.inc"
            r=invoke("fold-files",program,"회로","누적","완성",*(["--read-file",origin]*(1+repeat)),"--write-text",dst)
            assert r.returncode and not dst.exists(),r
            row=json.loads(r.stdout)
            assert row["error"]=="E_VIEW_"+reason,row
            bad.append(dict(error=row["error"],phase=row["phase"],published=False))
        check(changed(29),"START")
        check(changed(70),"END")
        check(circuit[:85],"INCOMPLETE")
        check(circuit[:-1],"INCOMPLETE")
        check(circuit,"COUNT",True)
        altered=source.read_text("utf8").replace("첫줄:75,끝줄:84","첫줄:70,끝줄:84")
        (p/"겹침.omni").write_bytes(altered.encode())
        execute(BIN,"build",p/"겹침.omni",p/"겹침.obc")
        check(circuit,"ORDER",program=p/"겹침.obc")
    return dict(views=rows,failures=bad)


def check():
    verify_predecessor()
    return dict(binary=digest(BIN),**doctor(),**views())


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    result=check()
    path=BASE/"diagnostics.json"
    if "--record" in sys.argv:
        driver.sealed(path,result)
    assert result==read(path)
    print("PASS",len(result["folders"]),len(result["failures"]),len(result["manifest"]["items"]))
