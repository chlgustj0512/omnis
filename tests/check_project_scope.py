"""A user chooses a scope outside the model. Test the bundled PS wrapper in isolation."""
from project_market import OUT,ROOT,EXE,DEMO,ENTRY,read,sys,Path,pin,tempfile,digest,json,checked,get,save
from review_value_pairs import Counts
from operand_lookup import wire
import subprocess,shutil,re
SCRIPT=ROOT/"src/tools/Review-OmnisItems.ps1"
def run(w):
    h=w/"첫 화면";h.mkdir()
    for p in [SCRIPT,EXE]:
        assert digest(p)==digest(OUT/p.name)
        shutil.copyfile(p,h/p.name)
    for p in DEMO.iterdir():shutil.copyfile(p,h/p.name)
    script=r"""
$ErrorActionPreference='Stop'
$base=@{Source='주문.omni';Lock='omnis.lock';Library=@('창고.ons','연습.ons');ModuleAlias='판매';FunctionName='수량'}
$cmd='./Review-OmnisItems.ps1'
$view=& $cmd @base|ConvertFrom-Json
$test=@{Session=$view.session;Preview=$true;Old='13';New='808';At='3'}
$plan=& $cmd @base @test -Proposed '판매::수량'|ConvertFrom-Json
$other=@{Source='주문.omni';Lock='omnis.lock';Library=@('연습.ons','창고.ons');ModuleAlias='연습';FunctionName='수량'}
$second=& $cmd @other @test |ConvertFrom-Json
$rejected=@()
foreach($name in 'proposal','untrusted','name','stale','number','zero','intent','same','old','position','multiple','blank'){
    $b=$base.Clone()
    $q=$test.Clone()
    switch ($name){
        'proposal' { $q.Proposed='연습::수량' }
        'untrusted' { $q.Proposed='--out' }
        'name' { $b.FunctionName='없는함수' }
        'stale' { $q.Session='0'*64 }
        'number' { $q.New=808 }
        'zero' { $q.New='01' }
        'intent' { $q.Remove('Preview') }
        'same' { $q.New='13' }
        'old' { $q.Old='814' }
        'position' { $q.At='0' }
        'multiple' { $q.Remove('At') }
        'blank' { $q.Remove('Session') }
    }
    try { $data=& $cmd @b @q 2>$null; throw 'ACCEPTED' }
    catch {
        $message=$_.Exception.Message
        if($message -eq 'ACCEPTED'){throw "Unexpected plan $name"}
        $rejected+=[ordered]@{field=$name;error=$message.Split('.')[0]}
    }
}
[ordered]@{view=$view;plan=$plan;other=$second;rejected=$rejected} | ConvertTo-Json -Depth 12 -Compress
"""
    def ps(s):
        proc=subprocess.run([shutil.which("pwsh"),"-NoLogo","-NoProfile","-NonInteractive","-Command",s],cwd=h,capture_output=True)
        assert proc.returncode==0 and not proc.stderr,(proc.stderr.decode(),proc.stdout.decode())
        return json.loads(proc.stdout)
    baseline={p.name:digest(p)for p in h.iterdir()};r=ps(script)
    assert r["plan"]["target"]=="판매::수량"and r["plan"]["site"]==3 and r["other"]["site"]==1
    assert r["view"]["session"]==get("market")["query"]["session"]
    assert r["plan"]["position"]==3 and r["plan"]["new"]=="808" and r["plan"]["affected"]==3
    assert r["other"]["ticket"]!=r["plan"]["ticket"]and r["other"]["affected"]==2
    assert {p.name:digest(p)for p in h.iterdir()}==baseline
    assert [q["error"]for q in r["rejected"]]==["E_SCOPE","E_SCOPE","E_MISSING","E_LOOKUP","E_INTEGER","E_INTEGER","E_MODE","E_PLAN","E_PLAN","E_INDEX","E_PLAN","E_SESSION"],r
    other=h/"다른모듈.omni"
    other.write_bytes(pin("""1 함수 수량 모듈:상점 범위:공개
1-1 출력 목록<정수>
1-2 상수 처음 값:[13,814,13]
1-3 반환 [13,814,13]""","두목록",1,True).encode())
    checked(EXE,"pack",h/"다른모듈.ons",other)
    checked(EXE,"lock",h/"다른.lock",h/"다른모듈.ons","상점","연습",h/"창고.ons","상점","판매",h/"창고.ons","배송","운송")
    ambiguous=ps(r"""
try {
    & './Review-OmnisItems.ps1' -Source 주문.omni -Lock 다른.lock -Library @('창고.ons','다른모듈.ons') -ModuleAlias 연습 -FunctionName 수량
} catch { $_.Exception.Message.Split('.')[0]|ConvertTo-Json }
""")
    assert ambiguous=="E_AMBIGUOUS"
    return dict(binary=digest(EXE),script=digest(SCRIPT),sample=r,ambiguous=ambiguous)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("scope",r)
    print("PASS",len(r["sample"]["rejected"]),r["ambiguous"])
