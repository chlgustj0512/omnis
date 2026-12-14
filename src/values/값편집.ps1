#requires -Version 7.3
[CmdletBinding()]
param([switch]$미리보기, [ValidateSet('첫화면','두번째화면')][string]$화면='첫화면',
    [ValidateRange(1,2)][int]$칸=2, [ValidateSet('준비','시작','완료')][string]$표시='준비')
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$exe=Join-Path $PSScriptRoot 'omnis.exe'
$original=Join-Path $PSScriptRoot '표시와알림.ons'
function Invoke-ValueExample([string[]]$Parameters) {
    $result=& $exe @Parameters
    if ($LASTEXITCODE) {throw "옴니스 명령 실패 $($Parameters[0])"}
    $result
}
$sha=(Get-FileHash -LiteralPath $original).Hash
$revision=(Get-Content -LiteralPath $original -Raw -Encoding utf8 | ConvertFrom-Json).revision
$index=Invoke-ValueExample @('value-sites',$original,$revision,'--uses') | ConvertFrom-Json
$uses=@($index.usage | Where-Object { $_.affectedRoots.name -ccontains $화면 })
if ($uses.Count -ne 1) {throw '화면이 하나의 사용처로 좁혀지지 않습니다.'}
$sites=@($index.sites | Where-Object { $_.owner.id -ceq $uses[0].selected.id -and $_.at -eq $칸 -and $_.kind -ceq 'text' })
if ($sites.Count -ne 1) {throw '한 문장의 한 글자 값만 선택하세요.'}
$site=$sites[0]
$changes=@($site.statement.id,"$칸",'글자','대기',$표시)
$receipt=Invoke-ValueExample (@('plan-value',$original,$revision)+$changes) | ConvertFrom-Json
$change=$receipt.plan.changes[0]
if ($change.statement.id -cne $site.statement.id -or $change.at -ne $칸 -or $change.before[1] -cne '대기' -or $change.after[1] -cne $표시) {throw '검토한 내용이 다릅니다.'}
Write-Output "옴니스    같은 이름과 같은 값 사이에서 한 곳 고르기"
Write-Output "원래 두 화면    $(Invoke-ValueExample @('run',$original))"
Write-Output "연결된 함수    $($site.owner.module)::$($site.owner.name) → $화면"
Write-Output "바꿀 곳    $화면 $칸 번째 칸    대기 → $표시"
Write-Output "나머지 세 칸과 알림 두 개는 그대로 둡니다."
if ($미리보기) {Write-Output '검토만 마쳤습니다.';return}
$answer=Read-Host '사본을 만들려면 1을 입력하세요. 나머지 입력은 취소합니다'
if ($answer -cne '1') {Write-Output '취소했습니다.';return}
$dir=New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('연습-'+[guid]::NewGuid().ToString('N')))
$file=Join-Path $dir.FullName '새화면.ons'
$image=Join-Path $dir.FullName '새화면.obc'
$source=Join-Path $dir.FullName '새화면.omni'
$settings=@($original,$revision,$file,$receipt.ticket)+$changes
$new=Invoke-ValueExample (@('edit-value')+$settings)
$checked=Invoke-ValueExample (@('verify-value')+$settings) | ConvertFrom-Json
if (!$checked.verified -or $checked.revision -cne $new) {throw '저장된 사본이 검토한 내용과 다릅니다.'}
$null=Invoke-ValueExample @('build',$file,$image)
$null=Invoke-ValueExample @('unpack',$file,$source,'--lang','ko','--compact')
$want=@('대기','대기','대기','대기')
$offset=if ($화면 -ceq '첫화면') {0} else {2}
$want[$offset+$칸-1]=$표시
$expected='[["{0}", "{1}"], ["{2}", "{3}"]]' -f $want
foreach ($program in $file,$image,$source) {
    if ((Invoke-ValueExample @('run',$program)) -cne $expected -or (Invoke-ValueExample @('run',$program,'알림')) -cne '[거짓, 거짓]') {throw '다른 위치의 값이 달라졌습니다.'}
}
if ((Get-FileHash -LiteralPath $original).Hash -cne $sha) {throw '원본이 달라졌습니다.'}
Write-Output "검증 통과    $expected"
Write-Output "원문, 정규 패키지와 실행 파일    $($dir.FullName)"
