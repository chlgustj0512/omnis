param([switch]$UsePrepared)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$zig = Join-Path $root '.tools/zig-x86_64-windows-0.17.0/zig.exe'
$src = Join-Path $root 'src/bootstrap/portable'
$dir = Join-Path $root 'build/quantities'
$null = [IO.Directory]::CreateDirectory($dir)
$tool = Join-Path $dir 'omnis.exe'
$oldGlobal = $env:ZIG_GLOBAL_CACHE_DIR
$oldLocal = $env:ZIG_LOCAL_CACHE_DIR
$previousEncoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    if (!$UsePrepared) {
        $seed = Join-Path $root 'build/omnis.exe'
        if (!(Test-Path -LiteralPath $seed)) { & (Join-Path $root 'build.ps1') }
        & (Join-Path $root 'src/bootstrap/lower/prepare_stage.ps1') -Seed $seed -Directory $dir
    }
    $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $root '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR = Join-Path $root '.tools/zig-cache/local'
    $parent = Join-Path $root 'output/alternatives-0.23/omnis.exe'
    $origin = Join-Path $root 'src/tools/수량근거.omni'
    $aux = Join-Path $dir 'quantities.obc'
    if ((Get-FileHash -LiteralPath $parent).Hash -ne 'db8c8534d8f75ab7390b002080e81d60d7a5b81d9001a8f2cb48c0893e5d58b8') { throw '이전 실행기를 확인하세요.' }
    $work = Join-Path $dir ([Guid]::NewGuid().ToString() + '.obc')
    & $parent build $origin $work
    if ($LASTEXITCODE) { throw '수량 근거를 조립하지 못했습니다.' }
    Move-Item -LiteralPath $work -Destination $aux -Force
    $flags = @('-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2')
    $obj = Join-Path $dir 'embedded.o'
    & $zig cc @flags -std=c23 "--embed-dir=$dir" -c (Join-Path $src 'quantity_data.c') -o $obj
    if ($LASTEXITCODE) { throw '옴니스 내장 프로그램을 담지 못했습니다.' }
    $units = foreach ($file in 'quantities','checker','generator','checker_number','generator_number') {
        Join-Path $src "$file.c"
    }
    & $zig cc @flags -std=c11 -DOMNIS_PORTABLE=1 @units (Join-Path $root 'src/seed/number.c') $obj -municode -lnormaliz -lbcrypt -o $tool
    if ($LASTEXITCODE) { throw '단일 파일 제작 실패' }
    & $tool --version
    if ($LASTEXITCODE) { throw '단일 파일 버전 확인 실패' }
    $report = & $tool builtins
    if ($LASTEXITCODE) { throw '내장 조립 결과의 지문을 읽지 못했습니다.' }
    $meta = $report | ConvertFrom-Json
    if ($meta.format -cne 'omnis-portable/1') { throw '내장 프로그램의 규격이 다릅니다.' }
    foreach ($file in 'generator.obc','contracts.obc') {
        $wanted = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $dir $file)).Hash
        if ($meta.$file -ne $wanted) { throw "$file 내장 지문이 조립 결과와 다릅니다." }
    }
    $profile = & $tool profile (Join-Path $dir 'profile.obc') | ConvertFrom-Json
    if ($LASTEXITCODE -or $profile.readerSha256 -ne (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $dir 'profile.obc')).Hash) { throw '실행 규격 판독기 지문을 확인하세요.' }
    $probe = & $tool go (Join-Path $root 'src/tools/첫계산.omni')
    if ($LASTEXITCODE -or $probe -cne '성공(2/3)') { throw '조립 후 계산 검사에 실패했습니다.' }
    Get-FileHash -Algorithm SHA256 -LiteralPath $tool | Select-Object Hash,Path
} finally {
    [Console]::OutputEncoding = $previousEncoding
    $env:ZIG_GLOBAL_CACHE_DIR = $oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR = $oldLocal
}
