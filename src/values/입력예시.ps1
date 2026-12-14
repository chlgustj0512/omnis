#requires -Version 7.3
[CmdletBinding()]
param([ValidateSet('전체','주말','평일','공용')][string]$실험='전체')
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$exe=Join-Path $PSScriptRoot 'omnis.exe'
$src=Join-Path $PSScriptRoot '좌석안내.ons'
$original=(Get-FileHash -LiteralPath $src).Hash
$rev='8dde9c444db2aaa45cdc7e024791f427b9fd9c4151624100a291c26d9c5bd3ab'
$examples=Join-Path $PSScriptRoot '좌석안내.examples'
$fingerprint='13c4ff471ca80bb2486627910ab11621a77db98fa85e0fa6cd8be15e2d8af108'
function Invoke-SampleStep([string[]]$Parameters) {
    $result=& $exe @Parameters
    if ($LASTEXITCODE -ne 0) {throw "옴니스 명령 실패 $($Parameters[0])"}
    $result
}
$rows=(Invoke-SampleStep @('value-sites',$src,$rev,'--uses') | ConvertFrom-Json).sites
$folder=New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('대조-'+[guid]::NewGuid().ToString('N')))
Write-Output '목표    주말에 자리가 남을 때만 ‘현장 접수’로 바꿉니다. 평일과 마감 안내는 유지합니다.'
Write-Output "원본    $(Invoke-SampleStep @('run',$src))"
foreach ($mode in '공용','평일','주말') {
    if ($실험 -cne '전체' -and $실험 -cne $mode) { continue }
    if ($mode -ceq '공용') {
        $which=@($rows | Where-Object { $_.owner.name -ceq '앞말' })
        $old=''
        $new='현장 접수 / '
    } else {
        $which=@($rows | Where-Object { $_.owner.name -ceq '안내' -and $_.owner.module -ceq $mode -and $_.before[1] -ceq '예약 가능' })
        $old='예약 가능'
        $new='현장 접수'
    }
    if ($which.Count -ne 1 -or $which[0].before[1] -cne $old) {throw '대상을 한 곳으로 확정하지 못했습니다.'}
    $change=@($which[0].statement.id,[string]$which[0].at,'글자',$old,$new)
    $proposal=Invoke-SampleStep (@('plan-value',$src,$rev)+$change) | ConvertFrom-Json
    $copy=Join-Path $folder.FullName "$mode.ons"
    $edit=@($src,$rev,$copy,$proposal.ticket)+$change
    $next=Invoke-SampleStep (@('edit-value')+$edit)
    $checked=Invoke-SampleStep (@('verify-value')+$edit) | ConvertFrom-Json
    if (!$checked.verified -or $checked.revision -cne $next) {throw '검토한 사본이 아닙니다.'}
    $PSNativeCommandUseErrorActionPreference=$false
    $wire=& $exe compare-examples $src $rev $copy $next $examples $fingerprint --changed-entries 1
    $code=$LASTEXITCODE
    if ($code -notin 0,3) {throw "비교 중단 $code"}
    $r=$wire | ConvertFrom-Json
    if ($r.revision -cne $rev -or $r.afterRevision -cne $next -or $r.entries -ne 2 -or $r.results.Count -ne 6 -or $r.examplesSha256 -cne $fingerprint) {throw '다른 판본의 결과입니다.'}
    Write-Output ''
    Write-Output "바꾼 곳    $mode"
    foreach ($x in $r.results) {
        $what=if ($x.changed) {'변경'} else {'유지'}
        Write-Output "  $($x.entry)  남은 자리 $($x.args[0])    $($x.before) → $($x.after)    $what"
    }
    Write-Output "달라진 예시 $($r.changedCases)개, 달라진 기능 $($r.changedEntries)개"
    $wanted=$true
    foreach ($x in $r.results) {
        $goal=if ($x.args[0] -ceq '0') {'"마감"'} elseif ($x.entry -ceq '주말::안내') {'"현장 접수"'} else {'"예약 가능"'}
        if ($x.after -cne $goal) {$wanted=$false}
    }
    if ($mode -ceq '공용') {
        if ($r.scopePassed -or $code -ne 3 -or $r.changedCases -ne 4 -or $wanted) {throw '공용 예제 결과를 확인하세요.'}
        Write-Output '보류    공통 문구를 바꿔서 두 기능이 함께 달라졌습니다.'
    } elseif ($mode -ceq '평일') {
        if (!$r.scopePassed -or $code -ne 0 -or $r.changedCases -ne 2 -or $wanted) {throw '평일 예제 결과를 확인하세요.'}
        Write-Output '오답    한 곳이 맞지만 평일을 바꿨습니다.'
    } else {
        if (!$r.scopePassed -or $code -ne 0 -or $r.changedCases -ne 2 -or !$wanted) {throw '목표한 문구와 다릅니다.'}
        Write-Output '통과    주말에 자리가 남을 때만 현장 접수를 안내합니다.'
    }
    [IO.File]::WriteAllText((Join-Path $folder.FullName "$mode.json"),$wire,[Text.UTF8Encoding]::new($false))
}
if ((Get-FileHash -LiteralPath $src).Hash -cne $original) {throw '원본이 달라졌습니다.'}
Write-Output ''
Write-Output "사본과 관찰 기록    $($folder.FullName)"
exit 0
