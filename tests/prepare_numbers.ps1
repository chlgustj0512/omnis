$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot)
$globalCache = $env:ZIG_GLOBAL_CACHE_DIR
$localCache = $env:ZIG_LOCAL_CACHE_DIR
try {
    $zip = 'output/seed-0.11-2026-12-05/baseline.zip'
    if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne '180EB03AAF45CB4FCFAFC500B32A08497FF2E6EDAE3B7D1AE5DDDD78F685F9BC') {
        throw '0.11 기준 판본이 일치하지 않습니다.'
    }
    Expand-Archive $zip -DestinationPath 'build/baseline11' -Force
    $env:ZIG_GLOBAL_CACHE_DIR = (Resolve-Path .tools/zig-cache/global).Path
    $env:ZIG_LOCAL_CACHE_DIR = (Resolve-Path .tools/zig-cache/local).Path
    $cc = '.tools/zig-x86_64-windows-0.17.0/zig.exe'
    $opts = @('cc','-target','x86_64-windows-gnu','-mcpu=x86_64','-std=c11','-g','-Wall','-Wextra','-Werror','-pedantic')
    foreach ($kind in 'base','current','debug') {
        $src = if ($kind -eq 'base') { 'build/baseline11/src/seed' } else { 'src/seed' }
        $opt = if ($kind -eq 'debug') { '-O0' } else { '-O2' }
        & $cc @opts $opt "-I$src" tests/number_probe.c "$src/number.c" -o "build/num-$kind.exe"
        if ($LASTEXITCODE) { throw "시험기 제작 실패 ($kind)" }
    }
    & $cc @opts -O2 -Isrc/seed tests/bench_seed.c src/seed/number.c -municode -lnormaliz -lbcrypt -lpsapi -o build/omnis-bench-core.exe
    if ($LASTEXITCODE) { throw '측정기 제작 실패' }
} finally {
    $env:ZIG_GLOBAL_CACHE_DIR = $globalCache
    $env:ZIG_LOCAL_CACHE_DIR = $localCache
    Pop-Location
}
