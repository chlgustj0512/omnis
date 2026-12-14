#requires -Version 7.3
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$PSNativeCommandArgumentPassing='Standard'
$PSNativeCommandUseErrorActionPreference=$false
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$exe=Join-Path $PSScriptRoot 'omnis.exe'
$lib=Join-Path $PSScriptRoot '경로.obc'
$app=Join-Path $PSScriptRoot '전시요금.ons'
$examples=Join-Path $PSScriptRoot '전시요금.examples'
$rev='a7224bb6ec4ee653de1a54aa131be997bda76f9ed0027153e2a9c1aeb0d686a3'
$manifest='4c89d8549f1e8fea06e5492cd2b62576d77f7c36e159f37f20e954a0a70f72a5'
function Test-OmnisVisitDemo {
    if ((Get-FileHash -LiteralPath $app).Hash -ne '142219c7baaf43e2d27b226f8a3c7bceb3d901396b6e48b9f9ba2472994f71f0' -or
        (Get-FileHash -LiteralPath $lib).Hash -ne '91918497938626ec028f49b7ac7f16c750719054fd999be5343d80b358900d4f' -or
        (Get-FileHash -LiteralPath $examples).Hash -ne $manifest) {throw '실습 원본, 예시 또는 경로 프로그램이 달라졌습니다.'}
}
function Invoke-OmnisVisitDemo([string[]]$Parts) {
    $raw=& $exe @Parts
    if ($LASTEXITCODE -ne 0) {throw "옴니스 명령을 확인하세요. $($Parts[0])"}
    $raw
}
Test-OmnisVisitDemo
$raw=Invoke-OmnisVisitDemo @('trace-examples',$app,$rev,$examples,$manifest)
$report=$raw | ConvertFrom-Json
if ($report.revision -cne $rev -or $report.examplesSha256 -cne $manifest -or $report.results.Count -ne 6) {throw '다른 판본입니다.'}
$matrix=[Collections.Generic.List[object]]::new()
foreach ($stmt in $report.trace.statements) {
    $readCases=@(foreach ($v in $stmt.visits) {if ($v[2] -gt 0) {$v[0]}})
    $matrix.Add($readCases)
}
$mask=@()
foreach ($sample in $report.results) {
    if ($sample.entry -ceq '기획전시요금' -and [int]$sample.args[0] -gt 0) {$mask+='포함'} else {$mask+='제외'}
}
$hits=Invoke-OmnisVisitDemo @('run',$lib,'경로::선별','--arg',(ConvertTo-Json -InputObject $mask -Compress),
    '--arg',(ConvertTo-Json -InputObject $matrix -Depth 5 -Compress))
if ($hits -cnotmatch '^성공\(\[([1-9][0-9]*)\]\)$') {throw '후보 문장이 하나로 정해지지 않았습니다.'}
$position=[int]$Matches[1]-1
if ($position -ge $report.trace.statements.Count) {throw '문장 번호가 잘못되었습니다.'}
$target=$report.trace.statements[$position]
$roles=Invoke-OmnisVisitDemo @('value-roles',$app,$rev) | ConvertFrom-Json
$items=@($roles.sites | Where-Object {$_.statement.id -ceq $target.id})
if ($items.Count -ne 1 -or $items[0].owner.id -cne $target.functionId -or $items[0].kind -cne 'integer' -or
    $items[0].before[1] -cne '0') {throw '한 문장 안에서 바꿀 값을 다시 골라야 합니다.'}
$change=@($target.id,[string]$items[0].at,'integer','0','500')
$plan=Invoke-OmnisVisitDemo (@('plan-value',$app,$rev)+$change) | ConvertFrom-Json
$dir=New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('실행경로-'+[guid]::NewGuid().ToString('N')))
$copy=Join-Path $dir.FullName '사본.ons'
$parts=@($app,$rev,$copy,$plan.ticket)+$change
$newRev=Invoke-OmnisVisitDemo (@('edit-value')+$parts)
$proof=Invoke-OmnisVisitDemo (@('verify-value')+$parts) | ConvertFrom-Json
if (!$proof.verified -or $proof.revision -cne $newRev) {throw '변경 내역이 다릅니다.'}
$compared=Invoke-OmnisVisitDemo @('group-examples',$app,$rev,$copy,$newRev,$examples,$manifest,'--changed-entries','1')
$check=$compared | ConvertFrom-Json
if (!$check.scopePassed -or $check.results.Count -ne 6 -or $check.afterRevision -cne $newRev -or
    $check.revision -cne $rev -or $check.examplesSha256 -cne $manifest) {throw '사본의 관찰 범위가 다릅니다.'}
"기획전시에 관람객이 있을 때만 500원을 받습니다."
"실행 입력으로 찾은 후보    $($target.module)::$($target.function)    $($target.path)"
for ($i=0; $i -lt $mask.Count; ++$i) {
    $line=$check.results[$i]
    $expected=if ($mask[$i] -ceq '포함') {'500'} else {'0'}
    if ($line.id -cne $report.results[$i].id -or $line.args[0] -cne $report.results[$i].args[0] -or
        $line.before -cne '0' -or $line.after -cne $expected) {throw '기대 요금과 다릅니다.'}
    "  $($line.entry)   $($line.args[0])명   $($line.before) → $($line.after)원"
}
Test-OmnisVisitDemo
[IO.File]::WriteAllText((Join-Path $dir.FullName '실행기록.json'),$raw,[Text.UTF8Encoding]::new($false))
[IO.File]::WriteAllText((Join-Path $dir.FullName '전후비교.json'),$compared,[Text.UTF8Encoding]::new($false))
"6개 확인 완료    $($dir.FullName)"
