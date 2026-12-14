#requires -Version 7.5
$ErrorActionPreference = 'Stop'
$builder = Join-Path $PSScriptRoot 'omnis-build.exe'
$out = Join-Path $PSScriptRoot ('다시만든도구-' + [guid]::NewGuid().ToString('N'))
& (Join-Path $PSScriptRoot 'src/bootstrap/lower/prepare_stage.ps1') -Directory $out -Seed $builder
foreach ($file in 'generator.obc','contracts.obc') {
    $first = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $file) -Algorithm SHA256).Hash
    $next = (Get-FileHash -LiteralPath (Join-Path $out $file) -Algorithm SHA256).Hash
    if ($first -cne $next) { throw "$file 결과가 다릅니다. $out" }
    Write-Output "$file 일치   $next"
}
$sample = Join-Path $out '번호보존.obc'
& $builder build (Join-Path $PSScriptRoot '번호보존.omni') $sample | Out-Null
if ($LASTEXITCODE -ne 0) { throw '예제를 만들지 못했습니다.' }
$result = & $builder run $sample '주함수'
if ($LASTEXITCODE -ne 0 -or $result -cne '-3') { throw '예제의 계산값이 다릅니다.' }
Write-Output "계산값   $result"
Write-Output "새 폴더   $out"
