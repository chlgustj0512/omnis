#requires -Version 7.3
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$exe=Join-Path $PSScriptRoot 'omnis.exe'
$original=Join-Path $PSScriptRoot '표시와알림.ons'
$before=(Get-FileHash -LiteralPath $original).Hash
$rev=(Get-Content -Raw -Encoding utf8 -LiteralPath $original | ConvertFrom-Json).revision
function Invoke-RevisionExample([string[]]$Parameters) {
    $result=& $exe @Parameters
    if ($LASTEXITCODE) {throw "옴니스 명령 실패 $($Parameters[0])"}
    $result
}
$work=New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('대조-'+[guid]::NewGuid().ToString('N')))
$copy=Join-Path $work.FullName '다른 이름.ons'
[IO.File]::Copy($original,$copy,$false)
$first=Join-Path $work.FullName '원래이름.obc'
$second=Join-Path $work.FullName '다른이름.obc'
Write-Output "확인할 판본    $rev"
$one=Invoke-RevisionExample @('build-revision',$original,$rev,$first) | ConvertFrom-Json
$two=Invoke-RevisionExample @('build-revision',$copy,$rev,$second) | ConvertFrom-Json
$proof=Invoke-RevisionExample @('verify-revision',$original,$rev,$second) | ConvertFrom-Json
if ($proof.action -cne 'verified' -or $proof.revision -cne $rev) {throw '대조한 판본이 다릅니다.'}
foreach ($file in $first,$second) {
    $hash=(Get-FileHash -LiteralPath $file).Hash.ToLowerInvariant()
    foreach ($item in $one,$two,$proof) {
        if ($item.imageSha256 -cne $hash -or $item.packageId -cne $proof.packageId) {throw '실행 파일이 일치하지 않습니다.'}
    }
}
Write-Output '이름이 다른 두 패키지에서 만든 실행 파일이 바이트 단위로 일치합니다.'
Write-Output "실행 파일 지문    $hash"
Write-Output "첫 화면과 두 번째 화면    $(Invoke-RevisionExample @('run',$second))"
Write-Output "알림    $(Invoke-RevisionExample @('run',$second,'알림'))"
if ((Get-FileHash -LiteralPath $original).Hash -cne $before) {throw '원본이 달라졌습니다.'}
Write-Output "대조한 파일이 있는 폴더    $($work.FullName)"
