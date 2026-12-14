"""Test the archived Windows tool and its reviewed-only client from an empty folder."""
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from test_standalone_build import single_process
from test_build_members import EXAMPLE,ROOT,STAGE,FILES,OUT,POINTS,BONUS,FINAL,digest,ok,change

NAME="OMNIS_결승점수와입력찾기_Windows-x64.zip"
DEMO=ROOT/"examples/edit/결승체험.ps1"
CLIENT=DEMO.with_name("New-OmnisCandidate.ps1")

def pwsh(stage,code):
    p=subprocess.run(["pwsh","-NoProfile","-Command","$ErrorActionPreference='Stop'\n"+code],cwd=stage,capture_output=True,timeout=90)
    assert not p.returncode and not p.stderr,(p.stdout.decode(),p.stderr.decode())
    return p.stdout.decode()

def clients(stage,revision):
    tests=r"""
$base = './결승점수.ons'
$rev = 'REVISION'
$sel = @{Caller='주함수'; Kind='field'; Owner='기록'; Member='점수'; From='기본'; Value='90'}
$good = $sel.Clone()
$good.OwnerModule = '결승'
$bad = './wrong.ons'
function Get-CandidateState([hashtable[]]$Items) {
    $response = ./New-OmnisCandidate.ps1 -Package $base -Revision $rev -Destination $bad -Requests $Items
    if ($response.status -ne 'hold' -or (Test-Path -LiteralPath $bad)) { throw '잘못된 저장' }
    $response.reason
}
$reasons = @()
$reasons += Get-CandidateState @($good,$sel)
$reasons += Get-CandidateState @($sel + @{OwnerModule='예선'})
$reasons += Get-CandidateState @($sel + @{OwnerModule='없음'})
$reasons += Get-CandidateState @($good + @{FromID='00000000-0000-0000-0000-000000000000'})
$wrong = $good.Clone()
$wrong.From = '추가'
$reasons += Get-CandidateState @($wrong)
$reasons += Get-CandidateState @(@{Caller='주함수'; Kind='input'; Owner='집계'; Member='경기'; OwnerModule='결승'; From='기본'; Value='90'})
$mistakes = 0
foreach ($invalid in @(@{Choice='0'},@{CallerModule='--choice'},@{Extra='hoist'})) {
    try { $null = Get-CandidateState @($good + $invalid) }
    catch { $mistakes++ }
}
if ($mistakes -ne 3 -or (Test-Path -LiteralPath $bad)) { throw '조건 우회' }
$single = ./New-OmnisCandidate.ps1 -Package $base -Revision $rev -Destination ./one.ons -Requests @($good)
if ($single.status -ne 'verified' -or $single.count -ne 1) { throw '단일 수정 실패' }
@{reasons=$reasons; mistakes=$mistakes; one=$single.revision} | ConvertTo-Json -Compress
"""
    result=json.loads(pwsh(stage,tests.replace("REVISION",revision)))
    assert result["reasons"]==["ambiguous","ambiguous","missing","source-id","source","not-direct"]
    assert result["mistakes"]==3 and result["one"]==json.loads((stage/"one.ons").read_bytes())["revision"]
    return result

def run_demo(stage,info):
    done=subprocess.run(["pwsh","-NoProfile","-File",stage/DEMO.name],cwd=stage.parent,capture_output=True,timeout=90)
    assert not done.returncode and not done.stderr,(done.stdout.decode(),done.stderr.decode())
    text=done.stdout.decode().splitlines()
    assert len(text)==7 and "결승변경  [100, 100, 97]" in text and "설정변경  [80, 80, 97]" in text,text
    dest,=stage.glob("결승결과-*")
    for label in ("결승변경","설정변경"):
        assert digest(dest/(label+".ons"))==info[label]["sha256"]
    return {"output":text[:-1],"images":{p.name:digest(p) for p in sorted(dest.glob("*.obc"))}}

def bundle():
    runtime={n:digest(STAGE/n) for n in FILES}
    data=json.loads((OUT/"members.json").read_bytes())
    assert runtime==data["toolSha256"]
    info=data["demo"]
    files=[*(STAGE/n for n in FILES),STAGE/"generator.omni",STAGE/"contracts.omni",
           ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",EXAMPLE,OUT/"결승점수.ons",DEMO,CLIENT]
    dest=OUT/NAME
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        target=work/NAME
        with ZipFile(target,"w") as z:
            for src in files:
                z.writestr(ZipInfo(src.name,(2026,12,12,0,0,0)),src.read_bytes(),compress_type=ZIP_DEFLATED)
        stage=work/"결승 예제와 독립 도구"; stage.mkdir()
        with ZipFile(target) as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for f in files:
                assert z.read(f.name)==f.read_bytes()
                (stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        pkg=stage/"결승점수.ons"
        base=info["결승점수"]["revision"]
        query=[exe,"find-reads",pkg,base,*POINTS,*FINAL,"--and",*BONUS,*FINAL]
        single_process(query,work)
        single_process([*query,"--and"],work,success=False)
        row=json.loads(ok(*query))
        assert row["revision"]==base
        points,bonus=row["queries"]
        temp=work/"changes.ons"
        request=[pkg,base,temp,*change(points,90),*change(bonus,7)]
        single_process([exe,"edit-reads",*request],work)
        single_process([exe,"verify-reads",*request],work)
        single_process([exe,"verify-reads",*request[:-1],"6"],work,success=False)
        assert digest(temp)==info["결승변경"]["sha256"]
        img=work/"scores.obc"
        single_process([exe,"build",temp,img],work)
        single_process([exe,"check",img],work)
        assert json.loads(ok(exe,"run",img))==info["결승변경"]["value"]
        for name in ("generator","contracts"):
            image=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),image],work)
            assert digest(image)==runtime[image.name]
        states=clients(stage,base)
        preview=run_demo(stage,info)
        assert len(preview["images"])==3 and digest(pkg)==info["결승점수"]["sha256"]
        dest.write_bytes(target.read_bytes())
    receipt={"archive":dest.name,"sha256":digest(dest),"bytes":dest.stat().st_size,"client":states,
             "files":{p.name:digest(p) for p in files},"toolSha256":runtime,"preview":preview,
             "recompiled":["generator.obc","contracts.obc"],"activeProcessLimit":1,"path":""}
    (OUT/"archive.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",dest.name,receipt["sha256"],preview["output"])

if __name__=="__main__": bundle()
