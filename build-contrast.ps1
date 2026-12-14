param([switch]$UsePrepared)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$zig = Join-Path $root '.tools/zig-x86_64-windows-0.17.0/zig.exe'
$src = Join-Path $root 'src/bootstrap/portable'
$dir = Join-Path $root 'build/contrast'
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
    $parent = Join-Path $root 'output/choices-0.23/omnis.exe'
    $origin = Join-Path $root 'src/tools/수량근거.omni'
    $aux = Join-Path $dir 'quantities.obc'
    if ((Get-FileHash -LiteralPath $parent).Hash -ne '8207c9638b1544d802d5f2977c32ce79d941366dfb3e9ebf3206938ac9750101') { throw '이전 실행기를 확인하세요.' }
    $work = Join-Path $dir ([Guid]::NewGuid().ToString() + '.obc')
    & $parent build $origin $work
    if ($LASTEXITCODE) { throw '수량 근거를 조립하지 못했습니다.' }
    Move-Item -LiteralPath $work -Destination $aux -Force
    $parent = Join-Path $root 'output/batch-0.23/omnis.exe'
    if ((Get-FileHash -LiteralPath $parent).Hash -ne '8df3e69ab0a6913c0c2c97eb1c5a853436cf5e36cac7bc2f4ad6034f6f813a03') { throw '묶음 실행기를 확인하세요.' }
    $work = Join-Path $dir ([Guid]::NewGuid().ToString() + '.obc')
    & $parent build (Join-Path $root 'src/bootstrap/원문구간.omni') $work
    if ($LASTEXITCODE) { throw '원문 구간을 조립하지 못했습니다.' }
    Move-Item -LiteralPath $work -Destination (Join-Path $dir 'spans.obc') -Force
    $parent = Join-Path $root 'output/spans-0.23/omnis.exe'
    if ((Get-FileHash -LiteralPath $parent).Hash -ne '7a34cfe413d06ac8665a9892a5398ce66111dc8169e5d8287712a21ea767983f') { throw '원문 실행기를 확인하세요.' }
    $work = Join-Path $dir ([Guid]::NewGuid().ToString() + '.obc')
    & $parent build (Join-Path $root 'src/bootstrap/구별입력.omni') $work
    if ($LASTEXITCODE) { throw '비교 예시 선택기를 조립하지 못했습니다.' }
    Move-Item -LiteralPath $work -Destination (Join-Path $dir 'contrast.obc') -Force
    $flags = @('-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2')
    $obj = Join-Path $dir 'embedded.o'
    & $zig cc @flags -std=c23 "--embed-dir=$dir" -c (Join-Path $src 'contrast_data.c') -o $obj
    if ($LASTEXITCODE) { throw '옴니스 내장 프로그램을 담지 못했습니다.' }
    $units = foreach ($file in 'contrast','checker','generator','checker_number','generator_number') {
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
    $sample = & $tool spans --text 'aaaa' --find 'aa' --limit 2 | ConvertFrom-Json
    if ($LASTEXITCODE -or $sample.next.byte -ne 2 -or $sample.engine -ne (Get-FileHash -LiteralPath (Join-Path $dir 'spans.obc')).Hash) { throw '내장 구간 검사 실패' }
    $demo = Join-Path $dir ([Guid]::NewGuid().ToString() + '.obc')
    & $tool build (Join-Path $root 'src/tools/계산비교.omni') $demo
    if ($LASTEXITCODE) { throw '예제 조립 실패' }
    $diff = & $tool contrast $demo --fn 보관::시작비 --fn 보관::상자당 --fn 보관::하루당 --fn 보관::상자하루당 --case --arg 1 --arg 1 --case --arg 2 --arg 1 --case --arg 1 --arg 3 | ConvertFrom-Json
    if ($LASTEXITCODE -or ($diff.selected -join ',') -ne '2,3' -or $diff.selectorSha256 -ne (Get-FileHash -LiteralPath (Join-Path $dir 'contrast.obc')).Hash) { throw '내장 비교 검사 실패' }
    Move-Item -LiteralPath $demo -Destination (Join-Path $dir 'demo.obc') -Force
    Get-FileHash -Algorithm SHA256 -LiteralPath $tool | Select-Object Hash,Path
} finally {
    [Console]::OutputEncoding = $previousEncoding
    $env:ZIG_GLOBAL_CACHE_DIR = $oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR = $oldLocal
}
