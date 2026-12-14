param([switch]$UsePrepared, [switch]$CheckBuild)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$zig = Join-Path $root '.tools/zig-x86_64-windows-0.17.0/zig.exe'
$src = Join-Path $root 'src/bootstrap/portable'
$dir = Join-Path $root 'build/wiring'
if ($CheckBuild) { $dir = Join-Path $dir 'independent' }
$null = [IO.Directory]::CreateDirectory($dir)
$bin = $dir
$tool = Join-Path $bin 'omnis.exe'
$oldGlobal = $env:ZIG_GLOBAL_CACHE_DIR
$oldLocal = $env:ZIG_LOCAL_CACHE_DIR
$previousEncoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    # One earlier portable compiler is enough to assemble all seven embedded programs.
    $parent = Join-Path $root 'output/logic-0.23/omnis.exe'
    if ((Get-FileHash -LiteralPath $parent).Hash -ne '0f80780a384eaea3c493c28f881c49610485de5db8af8b51360b205bf6b0262c') { throw '앞 판의 실행기를 확인하세요.' }
    $cores = $dir
    if (!$UsePrepared) {
        $cores = Join-Path $dir ('cores-' + [Guid]::NewGuid().ToString('N'))
        $report = & $parent rebuild (Join-Path $root 'src/bootstrap') $cores
        if ($LASTEXITCODE -or ($report | ConvertFrom-Json).passes -ne 2) { throw '옴니스 검사기와 생성기 재조립 실패' }
        foreach ($spec in 'profile:src/bootstrap/lower/실행규격.omni','quantities:src/tools/수량근거.omni','spans:src/bootstrap/원문구간.omni','contrast:src/bootstrap/구별입력.omni','logic:src/bootstrap/wiring/회로출력.omni') {
            $name, $origin = $spec.Split(':')
            $null = & $parent build (Join-Path $root $origin) (Join-Path $cores "$name.obc")
            if ($LASTEXITCODE) { throw "$name 조립 실패" }
        }
        $report | Set-Content -Encoding utf8NoBOM -LiteralPath (Join-Path $dir 'rebuild.json')
    }
    foreach ($name in 'generator.obc','contracts.obc','generator.omni','contracts.omni','profile.obc','quantities.obc','spans.obc','contrast.obc','logic.obc') {
        $from = Join-Path $cores $name
        $dest = Join-Path $dir $name
        if ($from -cne $dest) { Copy-Item -LiteralPath $from -Destination $dest }
        if (!(Test-Path -LiteralPath $dest -PathType Leaf)) { throw "$dest 준비 파일이 없습니다." }
    }
    $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $root '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR = Join-Path $root '.tools/zig-cache/local'
    $flags = @('-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2')
    $flags += '-g0'
    # Bind the frozen frontend to the new writer without editing any archived source.
    $stage = Join-Path $dir 'stage'
    foreach ($part in 'bootstrap/portable','bootstrap/lower','seed') {
        $null = [IO.Directory]::CreateDirectory((Join-Path $stage $part))
    }
    foreach ($part in 'bootstrap/portable/board.c','bootstrap/lower/expr_link.c') {
        Copy-Item -LiteralPath (Join-Path $root "src/$part") -Destination (Join-Path $stage $part)
    }
    Copy-Item -LiteralPath (Join-Path $src 'wiring_seed.h') -Destination (Join-Path $stage 'seed/main.c')
    # Bind the new selector after graph construction. Refuse a changed splice point.
    $source = Join-Path $src 'board.inc'
    if ((Get-FileHash -LiteralPath $source).Hash -ne 'C40C78B6D11948844B992C511DA31230D8B0AB12BBBF46D8F48604FE4417B753') { throw '이전 상태 회로 생성기 확인 필요' }
    $board = [IO.File]::ReadAllText($source)
    $marker = '    n->output=net_call(n,step,n->inputs,NULL,0);'
    $start = $board.IndexOf($marker,[StringComparison]::Ordinal) + $marker.Length
    $end = $board.IndexOf('    return d;', $start,[StringComparison]::Ordinal)
    if ($start -lt $marker.Length -or $end -le $start) { throw '상태 회로 연결 위치 확인 필요' }
    $code = $board.Substring(0,$start) + "`n    wiring_select(n,f,&d);`n" + $board.Substring($end) + "`n#define wmain previous_board_main`n"
    [IO.File]::WriteAllText((Join-Path $stage 'bootstrap/portable/board.inc'),$code,[Text.UTF8Encoding]::new($false))
    $obj = Join-Path $bin 'embedded.o'
    & $zig cc @flags -std=c23 "--embed-dir=$dir" -c (Join-Path $src 'logic_data.c') -o $obj
    if ($LASTEXITCODE) { throw '옴니스 내장 프로그램을 담지 못했습니다.' }
    $units = foreach ($file in 'logic','checker','wiring_generator','checker_number','generator_number') {
        Join-Path $src "$file.c"
    }
    $flags += '-s'
    & $zig cc @flags -std=c11 "-I$dir" "-I$src" "-I$(Join-Path $root 'src/bootstrap/lower')" "-I$(Join-Path $root 'src')" -DOMNIS_PORTABLE=1 @units (Join-Path $root 'src/seed/number.c') $obj -municode -lnormaliz -lbcrypt -o $tool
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
    $program = Join-Path $root 'examples/circuits'
    $bit = & $tool sim-circuit (Join-Path $program '한자리덧셈.omni') 한자리덧셈 0b1 0b1 0b0
    if ($LASTEXITCODE -or $bit -cne '0b10') { throw '조합 회로 계산 실패' }
    $states = & $tool sim-clock (Join-Path $program '점수기록.omni') (Join-Path $program '점수기록.clock') (Join-Path $program '점수기록.wave')
    if ($LASTEXITCODE -or $states.Count -ne 9 -or (($states[-1] | ConvertFrom-Json).after -join ',') -cne '0b0010,0b0001') { throw '상태 회로 계산 실패' }
    $trace = & $tool trace-circuit (Join-Path $program '한자리덧셈.omni') 한자리덧셈 | ConvertFrom-Json
    if ($LASTEXITCODE -or $trace.writerSha256 -ne (Get-FileHash -LiteralPath (Join-Path $dir 'logic.obc')).Hash -or $trace.lines[-1].text -cne 'endmodule') { throw '회로 출력기 확인 실패' }
    Get-FileHash -Algorithm SHA256 -LiteralPath $tool | Select-Object Hash,Path
} finally {
    [Console]::OutputEncoding = $previousEncoding
    $env:ZIG_GLOBAL_CACHE_DIR = $oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR = $oldLocal
}
