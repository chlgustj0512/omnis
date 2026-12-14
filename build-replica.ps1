#Requires -Version 7.3
[CmdletBinding()]
param(
    [string]$ZigPath=(Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'),
    [string]$Destination=(Join-Path $PSScriptRoot 'build/replica'),
    [string]$Runner=(Join-Path $PSScriptRoot 'build/first/omnis.exe'),
    [switch]$FaultTests
)
$ErrorActionPreference='Stop'
$compiler=(Get-Item -LiteralPath $ZigPath).FullName
if ((Get-FileHash -LiteralPath $compiler).Hash -cne 'F54B14F02A4D7D8AC62A94A0663486EB166BBA3745D85B466238C1B93E723D46') {
    throw 'E_ZIG Windows x64용 Zig 0.17.0 실행 파일 지문이 다릅니다.'
}
$dir=[IO.Path]::GetFullPath($Destination,$PWD.Path)
if (!(Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
$exe=(Get-Item -LiteralPath $Runner).FullName
$targets=@('omnis-replica.exe')
if ($FaultTests) { $targets+='omnis-replica-test.exe' }
foreach ($name in $targets) {
    $out=Join-Path $dir $name
    if (Test-Path -LiteralPath $out) { throw "E_DESTINATION $out 파일이 이미 있습니다." }
    $flags=@('-target','x86_64-windows-gnu','-mcpu=x86_64','-std=c17','-Wall','-Wextra','-Werror','-Wno-unused-function','-O2','-g0','-s','-municode')
    $source=Join-Path $PSScriptRoot 'src/replication/replica.c'
    if ($name -like '*-test.exe') { $flags+='-DOMNIS_STORE_TESTING' }
    & $compiler cc @flags $source -lbcrypt -lws2_32 -o $out
    if ($LASTEXITCODE) { throw 'E_REPLICA_BUILD' }
    Write-Output "$name SHA-256 $((Get-FileHash -LiteralPath $out).Hash)"
}
$service=Join-Path $dir '주문보상.obc'
if (Test-Path -LiteralPath $service) { throw "E_DESTINATION $service" }
& $exe build (Join-Path $PSScriptRoot 'examples/data/주문보상.omni') $service
if ($LASTEXITCODE) { throw 'E_SERVICE_BUILD' }
