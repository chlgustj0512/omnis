param([switch]$Debug, [switch]$FullLink, [switch]$GcStress, [switch]$FileProbe, [switch]$LayoutProbe, [switch]$LexerProbe, [switch]$FieldProbe, [switch]$TypeProbe, [switch]$SourceSyntax, [switch]$BootstrapExpr, [switch]$BootstrapFlow, [switch]$BootstrapBind, [switch]$BootstrapBuild)
$ErrorActionPreference = 'Stop'
$omnisRoot = $PSScriptRoot
$omnisCompiler = Join-Path $omnisRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'
if (-not (Test-Path -LiteralPath $omnisCompiler)) {
    throw 'Zig 0.17.0 제작 도구가 없습니다. README.md의 제작 도구 안내를 확인하세요.'
}
$omnisBuild = Join-Path $omnisRoot 'build'
if ($BootstrapBuild) {
    if ($Debug -or $FullLink -or $GcStress -or $FileProbe -or $LayoutProbe -or $LexerProbe -or $FieldProbe -or $TypeProbe -or $SourceSyntax -or $BootstrapExpr -or $BootstrapFlow -or $BootstrapBind) {
        throw '독립 빌드 도구는 -BootstrapBuild로 별도 제작합니다.'
    }
    $omnisSeed = Join-Path $omnisBuild 'omnis.exe'
    if (-not (Test-Path -LiteralPath $omnisSeed)) { & $PSCommandPath }
    $BootstrapBind = $true
    $omnisBuild = Join-Path $omnisBuild 'standalone'
}
New-Item -ItemType Directory -Force -Path $omnisBuild | Out-Null
$omnisOldGlobalCache = $env:ZIG_GLOBAL_CACHE_DIR
$omnisOldLocalCache = $env:ZIG_LOCAL_CACHE_DIR
try {
    $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $omnisRoot '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR = Join-Path $omnisRoot '.tools/zig-cache/local'
    $omnisOptimization = if ($Debug) { '-O0' } else { '-O2' }
    $omnisOutput = Join-Path $omnisBuild $(if ($Debug) { 'omnis-debug.exe' } else { 'omnis.exe' })
    $omnisFlags = @()
    $omnisLibraries = @()
    $omnisMain = Join-Path $omnisRoot 'src/seed/main.c'
    $omnisCheck = @('--version')
    if ($BootstrapExpr -or $BootstrapFlow -or $BootstrapBind) {
        if ($Debug -or $FullLink -or $GcStress -or $FileProbe -or $LayoutProbe -or $LexerProbe -or $FieldProbe -or $TypeProbe -or $SourceSyntax) { throw '자체 식 생성기의 연결 도구는 별도로 만듭니다.' }
        $omnisOutput = Join-Path $omnisBuild 'omnis-expr-link.exe'
        if ($BootstrapFlow) {
            $omnisFlags = @('-DOMNIS_BOOTSTRAP_FLOW=1')
            $omnisOutput = Join-Path $omnisBuild 'omnis-flow-link.exe'
        }
        $omnisMain = Join-Path $omnisRoot 'src/bootstrap/lower/expr_link.c'
        $omnisCheck = @('--sites', (Join-Path $omnisRoot 'examples/01-혼용-더하기.omni'))
        if ($BootstrapBind) {
            $omnisImport = Join-Path $omnisBuild 'omnis-local-vm.lib'
            & $omnisCompiler cc -target x86_64-windows-gnu -mcpu=x86_64 -std=c11 -Wall -Wextra -Werror -pedantic $omnisOptimization -shared `
                (Join-Path $omnisRoot 'src/bootstrap/bind/local_vm.c') (Join-Path $omnisRoot 'src/seed/number.c') `
                -lnormaliz -lbcrypt "-Wl,--out-implib,$omnisImport" -o (Join-Path $omnisBuild 'omnis-local-vm.dll')
            if ($LASTEXITCODE -ne 0) { throw "지역 계약 가상기계 제작 실패: $LASTEXITCODE" }
            $omnisFlags = @('-DOMNIS_BOOTSTRAP_FLOW=1','-DOMNIS_BOOTSTRAP_BIND=1')
            $omnisLibraries = @($omnisImport)
            $omnisOutput = Join-Path $omnisBuild 'omnis-bind-link.exe'
            $omnisCheck = @('--version')
            if ($BootstrapBuild) {
                & (Join-Path $omnisRoot 'src/bootstrap/lower/prepare_stage.ps1') -Directory $omnisBuild -Seed $omnisSeed
                $generatorImport = Join-Path $omnisBuild 'omnis-generator-vm.lib'
                & $omnisCompiler cc -target x86_64-windows-gnu -mcpu=x86_64 -std=c11 -Wall -Wextra -Werror -pedantic $omnisOptimization -shared `
                    (Join-Path $omnisRoot 'src/bootstrap/lower/generator_vm.c') (Join-Path $omnisRoot 'src/seed/number.c') `
                    -lnormaliz -lbcrypt "-Wl,--out-implib,$generatorImport" -o (Join-Path $omnisBuild 'omnis-generator-vm.dll')
                if ($LASTEXITCODE -ne 0) { throw "문장 생성 가상기계 제작 실패: $LASTEXITCODE" }
                $omnisFlags += '-DOMNIS_BOOTSTRAP_NATIVE=1'
                $omnisLibraries += $generatorImport
                $omnisOutput = Join-Path $omnisBuild 'omnis-build.exe'
            }
        }
    }
    if ($SourceSyntax) {
        if ($Debug -or $FullLink -or $GcStress -or $FileProbe -or $LayoutProbe -or $LexerProbe -or $FieldProbe -or $TypeProbe) { throw '이름 연결용 원문 분석기는 별도로 만듭니다.' }
        $omnisOutput = Join-Path $omnisBuild 'omnis-source-syntax.exe'
        $omnisMain = Join-Path $omnisRoot 'src/bootstrap/bind/source_syntax.c'
        $omnisCheck = @('--syntax', (Join-Path $omnisRoot 'examples/01-혼용-더하기.omni'))
    }
    if ($TypeProbe) {
        if ($Debug -or $FullLink -or $GcStress -or $FileProbe -or $LayoutProbe -or $LexerProbe -or $FieldProbe) { throw '자료형 대조기는 별도로 만듭니다.' }
        $omnisOutput = Join-Path $omnisBuild 'omnis-type-probe.exe'
        $omnisMain = Join-Path $omnisRoot 'tests/source_type_probe.c'
        $omnisCheck = @((Join-Path $omnisRoot 'tests/두좌표.omni'))
    }
    if ($FieldProbe) {
        if ($Debug -or $FullLink -or $GcStress -or $FileProbe -or $LayoutProbe -or $LexerProbe) { throw '문장 속성 대조기는 별도로 만듭니다.' }
        $omnisOutput = Join-Path $omnisBuild 'omnis-field-probe.exe'
        $omnisMain = Join-Path $omnisRoot 'tests/source_field_probe.c'
        $omnisCheck = @((Join-Path $omnisRoot 'examples/01-혼용-더하기.omni'))
    }
    if ($LexerProbe) {
        if ($Debug -or $FullLink -or $GcStress -or $FileProbe -or $LayoutProbe) { throw '낱말 대조기는 별도로 만듭니다.' }
        $omnisOutput = Join-Path $omnisBuild 'omnis-lexer-probe.exe'
        $omnisMain = Join-Path $omnisRoot 'tests/source_lexer_probe.c'
        $omnisCheck = @((Join-Path $omnisRoot 'examples/01-혼용-더하기.omni'))
    }
    if ($LayoutProbe) {
        if ($Debug -or $FullLink -or $GcStress -or $FileProbe) { throw '원문 위치 대조기는 별도로 만듭니다.' }
        $omnisOutput = Join-Path $omnisBuild 'omnis-layout-probe.exe'
        $omnisMain = Join-Path $omnisRoot 'tests/source_layout_probe.c'
        $omnisCheck = @((Join-Path $omnisRoot 'examples/01-혼용-더하기.omni'))
    }
    if ($FileProbe) {
        if ($Debug -or $FullLink -or $GcStress) { throw '파일 관찰판은 별도로 만듭니다.' }
        $omnisOutput = Join-Path $omnisBuild 'omnis-file-probe.exe'
        $omnisMain = Join-Path $omnisRoot 'tests/file_probe.c'
        $omnisCheck = @('real', 'check', (Join-Path $omnisRoot 'examples/files/읽기인계.omni'))
    }
    if ($FullLink) {
        if ($Debug) { throw 'FullLink 비교 실행기는 일반판과 같은 최적화로 만듭니다.' }
        $omnisFlags = @('-DOMNIS_FULL_LINK=1')
        $omnisOutput = Join-Path $omnisBuild 'omnis-full-link.exe'
    }
    if ($GcStress) {
        if ($FullLink -or $Debug) { throw 'GcStress는 별도 시험기로 만듭니다.' }
        $omnisFlags = @('-DOMNIS_GC_STRESS=1')
        $omnisOutput = Join-Path $omnisBuild 'omnis-gc-stress.exe'
    }
    & $omnisCompiler cc -target x86_64-windows-gnu -mcpu=x86_64 `
        -std=c11 -Wall -Wextra -Werror -pedantic $omnisOptimization -g @omnisFlags `
        $omnisMain (Join-Path $omnisRoot 'src/seed/number.c') `
        -municode -lnormaliz -lbcrypt @omnisLibraries -o $omnisOutput
    if ($LASTEXITCODE -ne 0) { throw "제작 실패: $LASTEXITCODE" }
    & $omnisOutput @omnisCheck
    if ($LASTEXITCODE -ne 0) { throw '실행 파일 판본 확인 실패' }
    Get-FileHash -Algorithm SHA256 -LiteralPath $omnisOutput | Select-Object Hash,Path
} finally {
    $env:ZIG_GLOBAL_CACHE_DIR = $omnisOldGlobalCache
    $env:ZIG_LOCAL_CACHE_DIR = $omnisOldLocalCache
}
