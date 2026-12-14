# Negative control built in a separate folder. All compiler sources and all other
# embedded modules are identical. The test writer rejects only the final line.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$build = Join-Path $root 'build/logic'
$src = Join-Path $root 'src/bootstrap/portable'
$zig = Join-Path $root '.tools/zig-x86_64-windows-0.17.0/zig.exe'
$probe = Join-Path $build 'probe'
$null = [IO.Directory]::CreateDirectory($probe)
$original = [IO.File]::ReadAllText((Join-Path $root 'src/bootstrap/회로출력.omni'))
$text = $original.Replace('반환 성공("endmodule")','반환 실패("E_PROBE_LAST_LINE")')
if ($text -ceq $original) { throw '마지막 줄을 찾지 못했습니다.' }
$source = Join-Path $probe 'reject.omni'
[IO.File]::WriteAllText($source,$text,[Text.UTF8Encoding]::new($false))
$writer = Join-Path $probe ('reject-' + [Guid]::NewGuid().ToString('N') + '.obc')
& (Join-Path $build 'omnis.exe') build $source $writer
if ($LASTEXITCODE) { throw '대조용 출력기 조립 실패' }
Copy-Item -LiteralPath $writer -Destination (Join-Path $probe 'logic.obc')
foreach ($file in 'contracts','generator','profile','quantities','spans','contrast') {
    Copy-Item -LiteralPath (Join-Path $build "$file.obc") -Destination (Join-Path $probe "$file.obc")
}
$oldGlobal = $env:ZIG_GLOBAL_CACHE_DIR
$oldLocal = $env:ZIG_LOCAL_CACHE_DIR
try {
    $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $root '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR = Join-Path $root '.tools/zig-cache/local'
    $flags = @('-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2','-g0')
    $obj = Join-Path $probe 'embedded.o'
    & $zig cc @flags -std=c23 "--embed-dir=$probe" -c (Join-Path $src 'logic_data.c') -o $obj
    if ($LASTEXITCODE) { throw '대조 프로그램 내장 실패' }
    $units = foreach ($file in 'logic','checker','logic_generator','checker_number','generator_number') {
        Join-Path $src "$file.c"
    }
    & $zig cc @flags -s -std=c11 "-I$build" "-I$src" "-I$(Join-Path $root 'src/bootstrap/lower')" "-I$(Join-Path $root 'src')" -DOMNIS_PORTABLE=1 @units (Join-Path $root 'src/seed/number.c') $obj -municode -lnormaliz -lbcrypt -o (Join-Path $probe 'reject.exe')
    if ($LASTEXITCODE) { throw '대조용 실행기 조립 실패' }
} finally {
    $env:ZIG_GLOBAL_CACHE_DIR = $oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR = $oldLocal
}
