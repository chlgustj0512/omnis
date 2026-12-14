#requires -Version 7.3
[CmdletBinding()]
param([ValidateSet('둘 다','한 곳','공용')][string]$실험='둘 다')
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$exe=Join-Path $PSScriptRoot 'omnis.exe'
$src=Join-Path $PSScriptRoot '공용안내.ons'
$original=(Get-FileHash -LiteralPath $src).Hash
$rev='a25d40ffba01b64c404c28fbb05ca7f7eb6f70bb4d74d4ea465a579a00dae375'
function Invoke-SampleStep([string[]]$Parameters) {
    $result=& $exe @Parameters
    if ($LASTEXITCODE -ne 0) {throw "옴니스 명령 실패 $($Parameters[0])"}
    $result
}
$rows=(Invoke-SampleStep @('value-sites',$src,$rev,'--uses') | ConvertFrom-Json).sites
$folder=New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('대조-'+[guid]::NewGuid().ToString('N')))
Write-Output '목표    오후반만 마감하고 오전반은 계속 신청을 받습니다.'
Write-Output "원본    $(Invoke-SampleStep @('run',$src))"
foreach ($mode in '공용','한 곳') {
    if ($실험 -cne '둘 다' -and $실험 -cne $mode) { continue }
    if ($mode -ceq '공용') {
        $which=@($rows | Where-Object { $_.owner.name -ceq '안내앞말' })
        $old=''
        $new='마감 / '
    } else {
        $which=@($rows | Where-Object { $_.owner.name -ceq '신청상태' -and $_.owner.module -ceq '오후' })
        $old='신청 가능'
        $new='마감'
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
    $wire=& $exe compare-revisions $src $rev $copy $next --case 오전반 --keep --case 오후반 --change
    $code=$LASTEXITCODE
    if ($code -notin 0,3) {throw "비교 중단 $code"}
    $r=$wire | ConvertFrom-Json
    if ($r.beforeRevision -cne $rev -or $r.afterRevision -cne $next -or $r.checks -ne 2) {throw '다른 판본의 결과입니다.'}
    Write-Output ''
    Write-Output "바꾼 곳    $mode"
    foreach ($x in $r.results) {
        $what=if ($x.changed) {'변경'} else {'유지'}
        Write-Output "  $($x.entry)    $($x.before) → $($x.after)    $what"
    }
    $ids=ConvertTo-Json -InputObject @($r.results.id) -Compress
    $changed=ConvertTo-Json -InputObject @($r.results.changed) -Compress
    $countCheck=Invoke-SampleStep @('run',(Join-Path $PSScriptRoot '관찰범위.omni'),'관찰범위::확인','--arg',$ids,'--arg',$changed,'--arg','1')
    Write-Output "한 기능만 바뀌었나    $countCheck"
    $wanted=$r.results[0].after -ceq '"신청 가능"' -and $r.results[1].after -ceq '"마감"'
    if ($mode -ceq '공용') {
        if ($countCheck -cne '실패("E_CHANGED_COUNT")' -or $code -ne 3 -or $r.failed -ne 1 -or $r.changed -ne 2 -or $wanted) {throw '공용 예제 결과를 확인하세요.'}
        Write-Output '보류    오전반도 바뀌었습니다. 오후반의 정확한 문구도 다릅니다.'
    } else {
        if ($countCheck -cne '성공(1)' -or $code -ne 0 -or $r.failed -ne 0 -or $r.changed -ne 1 -or !$wanted) {throw '목표한 문구와 다릅니다.'}
        Write-Output '통과    오후반만 마감했습니다.'
    }
    [IO.File]::WriteAllText((Join-Path $folder.FullName "$mode.json"),$wire,[Text.UTF8Encoding]::new($false))
}
if ((Get-FileHash -LiteralPath $src).Hash -cne $original) {throw '원본이 달라졌습니다.'}
Write-Output ''
Write-Output "사본과 관찰 기록    $($folder.FullName)"
exit 0
