param([switch]$UsePrepared,[switch]$Writer,[switch]$Layout,[switch]$Instruction,[switch]$Operand,[switch]$WireProfile,[switch]$Requirements,[switch]$TypeTable,[switch]$Signature,[switch]$ListEdit,[switch]$ProjectItems,[switch]$ItemActions,[switch]$Literals,[switch]$Probes)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$zig = Join-Path $root '.tools/zig-x86_64-windows-0.17.0/zig.exe'
$src = Join-Path $root 'src/bootstrap/portable'
if (([int]$Writer.IsPresent + [int]$Layout.IsPresent + [int]$Instruction.IsPresent + [int]$Operand.IsPresent + [int]$WireProfile.IsPresent + [int]$Requirements.IsPresent + [int]$TypeTable.IsPresent + [int]$Signature.IsPresent + [int]$ListEdit.IsPresent + [int]$ProjectItems.IsPresent + [int]$ItemActions.IsPresent + [int]$Literals.IsPresent + [int]$Probes.IsPresent) -gt 1) { throw '한 번에 한 출력 폴더만 선택하세요.' }
$dir = Join-Path $root $(if ($Probes) { 'build/probes' } elseif ($Literals) { 'build/literals' } elseif ($ItemActions) { 'build/item-actions' } elseif ($ProjectItems) { 'build/project-items' } elseif ($ListEdit) { 'build/list-edit' } elseif ($Signature) { 'build/signature' } elseif ($TypeTable) { 'build/type-table' } elseif ($Requirements) { 'build/requirements' } elseif ($WireProfile) { 'build/wire-profile' } elseif ($Operand) { 'build/operand' } elseif ($Instruction) { 'build/instruction' } elseif ($Layout) { 'build/layout' } elseif ($Writer) { 'build/writer' } else { 'build/portable' })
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
    $flags = @('-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2')
    $obj = Join-Path $dir 'embedded.o'
    & $zig cc @flags -std=c23 "--embed-dir=$dir" -c (Join-Path $src 'embedded.c') -o $obj
    if ($LASTEXITCODE) { throw '옴니스 내장 프로그램을 담지 못했습니다.' }
    $units = foreach ($file in 'compiler','checker','generator','checker_number','generator_number') {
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
