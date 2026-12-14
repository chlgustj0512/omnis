$root=Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $root
try {
$ErrorActionPreference='Stop'
$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/global'
$env:ZIG_LOCAL_CACHE_DIR = Join-Path $PWD '.tools/zig-cache/local'
$dir = (Resolve-Path 'build/type-table').Path
$src = (Resolve-Path 'src/bootstrap/portable').Path
$units = foreach ($file in 'compiler','checker','generator','checker_number','generator_number'){Join-Path $src "$file.c"}
& ./.tools/zig-x86_64-windows-0.17.0/zig.exe cc -target x86_64-windows-gnu -mcpu=x86_64 -std=c11 -Wall -Wextra -Werror -pedantic -O2 -DOMNIS_PORTABLE=1 -DOMNIS_STREAM_ONLY=1 @units ./src/seed/number.c (Join-Path $dir 'embedded.o') -municode -lnormaliz -lbcrypt -o (Join-Path $dir 'stream.exe')
if ($LASTEXITCODE) {throw 'failed'} 
} finally {
    Pop-Location
}


