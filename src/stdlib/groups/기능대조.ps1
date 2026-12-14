#requires -Version 7.3
[CmdletBinding()]
param([ValidateSet('전체','상설','빈자리','기획')][string]$실습='전체')
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$PSNativeCommandArgumentPassing='Standard'
$PSNativeCommandUseErrorActionPreference=$false
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$exe=Join-Path $PSScriptRoot 'omnis.exe'
$package=Join-Path $PSScriptRoot '전시요금.ons'
$inputs=Join-Path $PSScriptRoot '전시요금.examples'
$revision='a7224bb6ec4ee653de1a54aa131be997bda76f9ed0027153e2a9c1aeb0d686a3'
$manifest='4c89d8549f1e8fea06e5492cd2b62576d77f7c36e159f37f20e954a0a70f72a5'
function Invoke-OmnisExampleStep([string[]]$Parts) {
    $text=& $exe @Parts
    if ($LASTEXITCODE -ne 0) {throw "옴니스 명령을 마치지 못했습니다. $($Parts[0])"}
    $text
}
function Test-OmnisExampleInputs {
    if ((Get-FileHash -LiteralPath $package).Hash -ne '142219c7baaf43e2d27b226f8a3c7bceb3d901396b6e48b9f9ba2472994f71f0' -or
        (Get-FileHash -LiteralPath $inputs).Hash -ne $manifest) {throw '실습 원본 또는 입력 예시가 바뀌었습니다.'}
}
Test-OmnisExampleInputs
$roles=(Invoke-OmnisExampleStep @('value-roles',$package,$revision) | ConvertFrom-Json).sites
$dir=New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('전시대조-'+[guid]::NewGuid().ToString('N')))
'목표    기획전시는 한 명 이상일 때만 500원입니다. 상설전시는 계속 무료입니다.'
foreach ($kind in '상설','빈자리','기획') {
    if ($실습 -ne '전체' -and $kind -ne $실습) {continue}
    $owner=if ($kind -eq '상설') {'일반'} else {'특별'}
    $items=@($roles | Where-Object { $_.owner.name -ceq '기본요금' -and $_.owner.module -ceq $owner })
    if ($items.Count -ne 1) {throw '기본요금 대상을 확인할 수 없습니다.'}
    if ($kind -ceq '빈자리') {
        $empty=@($roles | Where-Object { $_.owner.name -ceq '기획전시요금' -and $_.statement.kind -ceq 'return' })
        if ($empty.Count -ne 1) {throw '빈자리 대상을 확인할 수 없습니다.'}
        $items+=$empty
    }
    $changes=foreach ($row in $items) {
        if ($row.kind -cne 'integer' -or $row.before[1] -cne '0') {throw '기존 값이 다릅니다.'}
        $row.statement.id
        [string]$row.at
        'integer'
        '0'
        '500'
    }
    $proposal=Invoke-OmnisExampleStep (@('plan-value',$package,$revision)+$changes) | ConvertFrom-Json
    $copy=Join-Path $dir.FullName "$kind.ons"
    $op=@($package,$revision,$copy,$proposal.ticket)+$changes
    $next=Invoke-OmnisExampleStep (@('edit-value')+$op)
    $proof=Invoke-OmnisExampleStep (@('verify-value')+$op) | ConvertFrom-Json
    if (!$proof.verified -or $proof.revision -cne $next) {throw '사본의 변경 내역이 일치하지 않습니다.'}
    $raw=Invoke-OmnisExampleStep @('group-examples',$package,$revision,$copy,$next,$inputs,$manifest,'--changed-entries','1')
    $table=$raw | ConvertFrom-Json
    if ($table.groups.Count -ne 2 -or $table.results.Count -ne 6 -or !$table.scopePassed -or $table.revision -cne $revision -or
        $table.afterRevision -cne $next -or $table.examplesSha256 -cne $manifest) {throw '검사한 대조표와 판본이 다릅니다.'}
    $main=Invoke-OmnisExampleStep @('run',$copy)
    ''
    "사본    $kind   ·   1명일 때 대표 결과   $main"
    $wrong=0
    $seen=[Collections.Generic.HashSet[int]]::new()
    foreach ($group in $table.groups) {
        "  $($group.entry)"
        foreach ($num in $group.cases) {
            if ($num -lt 1 -or $num -gt 6 -or !$seen.Add($num)) {throw '예시 순번이 유효하지 않습니다.'}
            $row=$table.results[$num-1]
            if ($row.id -cne $group.id) {throw '기능 식별자가 바뀌었습니다.'}
            $expected=if ($row.entry -ceq '기획전시요금' -and [long]$row.args[0] -gt 0) {'500'} else {'0'}
            $verdict=if ($row.after -cne $expected) {$wrong++; "불일치 (기대 $expected)"} elseif ($row.changed) {'변경'} else {'유지'}
            "    $($row.args[0])명    $($row.before) → $($row.after)   $verdict"
        }
    }
    $count=@{상설=4;빈자리=1;기획=0}[$kind]
    if ($seen.Count -ne 6 -or $wrong -ne $count) {throw '예시별 판정이 예상과 다릅니다.'}
    if (!$wrong) {'요청 일치    여섯 입력 모두 확인했습니다.'} else {"요청 불일치    여섯 입력 중 $($wrong)개가 다릅니다."}
    [IO.File]::WriteAllText((Join-Path $dir.FullName "$kind.json"),$raw+[char]10,[Text.UTF8Encoding]::new($false))
    Test-OmnisExampleInputs
}
"원본 유지    사본과 대조표가 있는 곳   $($dir.FullName)"
