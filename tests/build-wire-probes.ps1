$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$zig=Join-Path $root '.tools/zig-x86_64-windows-0.17.0/zig.exe'
$env:ZIG_GLOBAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/global'
$env:ZIG_LOCAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/local'
foreach ($name in 'instruction','operand') {
    $dir=Join-Path $root "build/wire-profile/probes/$name"
    $base=Join-Path $dir 'src/bootstrap/portable'
    $flags=@('-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2')
    $obj=Join-Path $dir 'embedded.o'
    & $zig cc @flags -std=c23 "--embed-dir=$dir" -c (Join-Path $base 'embedded.c') -o $obj
    if ($LASTEXITCODE) {throw "embedded $name"}
    $units=foreach ($file in 'compiler','checker','generator','checker_number','generator_number'){Join-Path $base "$file.c"}
    $exe=Join-Path $dir 'clock.exe'
    & $zig cc @flags -std=c11 -DOMNIS_PORTABLE=1 @units (Join-Path $dir 'src/seed/number.c') $obj -municode -lnormaliz -lbcrypt -o $exe
    if ($LASTEXITCODE) {throw "probe $name"}
    & $exe builtins
    if ($LASTEXITCODE) {throw "check $name"}
}
