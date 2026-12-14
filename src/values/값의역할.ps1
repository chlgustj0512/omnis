#requires -Version 7.3
[CmdletBinding()]
param(
    [string]$패키지,
    [string]$판본,
    [ValidateSet('모두','혼동','요금')][string]$실험='모두'
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$exe=Join-Path $PSScriptRoot 'omnis.exe'
function Invoke-OmnisRoleStep([string[]]$Parameters) {
    $reply=& $exe @Parameters
    if ($LASTEXITCODE -ne 0) {throw "옴니스 명령 실패 $($Parameters[0])"}
    $reply
}
function Get-OmnisRoleRows([string]$Source,[string]$Revision) {
    $doc=Invoke-OmnisRoleStep @('value-roles',$Source,$Revision) | ConvertFrom-Json -AsHashtable -Depth 100
    if ($doc.format -cne 'omnis-value-roles/1' -or $doc.revision -cne $Revision) {throw '판본을 확인하세요.'}
    $doc
}
function Show-OmnisRoleRows($Document) {
    $byId=@{}
    foreach ($c in $Document.contexts) {$byId[$c.statement.id]=$c}
    $labels=@{'if'='조건식';'then'='참일 때';'else'='거짓일 때';'unknown'='모름일 때';'match'='대조';'case'='경우';'loop'='반복';'return'='반환';'var'='변수';'const'='상수';'set'='대입';'call'='호출'}
    $parts=@{'left'='앞 항';'right'='뒤 항';'field'='필드';'argument'='인자';'element'='항목';'replacement'='바꿀 값'}
    foreach ($x in $Document.sites) {
        $loc=$x.statement.path
        $name=$x.owner.name
        if ($x.owner['module']) {$name=$x.owner.module+'::'+$name}
        $trail=@()
        $c=$byId[$x.statement.id]
        while ($c.statement.kind -cne 'function') {
            $trail=@($labels[$c.statement.kind])+$trail
            $c=$byId[$c.parent]
        }
        foreach ($step in $x.steps) {
            $text=$parts[$step.part]
            if ($step['position']) {$text="$($step.position)번째 $text"}
            if ($step['binding']) {$text="$($step.binding.name) $text"}
            if ($step['operator']) {$text="$($step.operator) $text"}
            $trail+=$text
        }
        $val=ConvertTo-Json -InputObject $x.before -Compress
        Write-Output ("{0} 문장 {1}번째 값   {2}   {3}   {4}" -f $loc,$x.at,$name,($trail -join ' → '),$val)
    }
}
if ($패키지 -or $판본) {
    if (!$패키지 -or !$판본) {throw '조회할 패키지와 판본을 함께 지정하세요.'}
    Show-OmnisRoleRows (Get-OmnisRoleRows $패키지 $판본)
    exit 0
}
$q=Join-Path $PSScriptRoot '전시요금.ons'
$f=Join-Path $PSScriptRoot '전시요금.examples'
$rev='a7224bb6ec4ee653de1a54aa131be997bda76f9ed0027153e2a9c1aeb0d686a3'
$sha='4c89d8549f1e8fea06e5492cd2b62576d77f7c36e159f37f20e954a0a70f72a5'
$hash=(Get-FileHash -LiteralPath $q).Hash
$doc=Get-OmnisRoleRows $q $rev
Write-Output '목표   기획전시 관람객이 있을 때만 500원, 나머지는 0원입니다.'
Show-OmnisRoleRows $doc
$folder=New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('요금비교-'+[guid]::NewGuid().ToString('N')))
foreach ($mode in '혼동','요금') {
    if ($실험 -cne '모두' -and $mode -cne $실험) {continue}
    if ($mode -ceq '혼동') {
        $picked=@($doc.sites | Where-Object {$_.owner.name -ceq '기획전시요금'})
    } else {
        $picked=@($doc.sites | Where-Object {$_.owner['module'] -ceq '특별' -and $_.owner.name -ceq '기본요금'})
    }
    if ($picked.Count -ne $(if ($mode -ceq '혼동') {2} else {1})) {throw '대상 확인 실패'}
    $change=@()
    foreach ($x in $picked) {
        if ($x.before[1] -cne '0') {throw '원래 값 불일치'}
        $change+=@($x.statement.id,[string]$x.at,$x.kind,'0','500')
    }
    $ticket=(Invoke-OmnisRoleStep (@('plan-value',$q,$rev)+$change) | ConvertFrom-Json).ticket
    $target=Join-Path $folder.FullName "$mode.ons"
    $params=@($q,$rev,$target,$ticket)+$change
    $next=Invoke-OmnisRoleStep (@('edit-value')+$params)
    $verified=Invoke-OmnisRoleStep (@('verify-value')+$params) | ConvertFrom-Json
    if (!$verified.verified -or $verified.revision -cne $next) {throw '사본 검증 실패'}
    $wire=Invoke-OmnisRoleStep @('compare-examples',$q,$rev,$target,$next,$f,$sha,'--changed-entries','1')
    $report=$wire | ConvertFrom-Json
    $main=Invoke-OmnisRoleStep @('run',$target)
    if ($main -cne '[0, 500]' -or !$report.scopePassed -or $report.results.Count -ne 6) {throw '실습 결과 불일치'}
    Write-Output ""
    Write-Output "사본   $mode   대표 출력 $main   바뀐 기능 $($report.changedEntries)개"
    $miss=0
    foreach ($r in $report.results) {
        $goal=if ($r.entry -ceq '기획전시요금' -and [int]$r.args[0] -gt 0) {'500'} else {'0'}
        if ($r.after -cne $goal) {$miss++}
        Write-Output "  $($r.entry)  $($r.args[0])명    $($r.after)원    기대 $($goal)원"
    }
    if ($mode -ceq '혼동' -and $miss -eq 1) {Write-Output '오답   0명일 때도 500원을 청구합니다.'}
    elseif ($mode -ceq '요금' -and !$miss) {Write-Output '통과   관람객이 있을 때만 500원입니다.'}
    else {throw '입력별 결과 불일치'}
    [IO.File]::WriteAllText((Join-Path $folder.FullName "$mode.json"),$wire,[Text.UTF8Encoding]::new($false))
}
if ((Get-FileHash -LiteralPath $q).Hash -cne $hash) {throw '원본 변경 감지'}
Write-Output "사본과 비교 기록   $($folder.FullName)"
