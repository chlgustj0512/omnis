$ErrorActionPreference = 'Stop'
$omnisRoot = Split-Path -Parent $PSScriptRoot
$omnisToolRoot = Join-Path $omnisRoot '.tools/zig-x86_64-windows-0.17.0'
$omnisCompiler = Join-Path $omnisToolRoot 'zig.exe'
$omnisArguments = @('--analyze', '-target', 'x86_64-windows-gnu', '-std=c11', '-Wall', '-Wextra',
    '-nostdinc', '-D__MSVCRT_VERSION__=0xE00', '-D_WIN32_WINNT=0x0a00', '-D__CRT__NO_INLINE',
    '-Wno-pragma-pack', '-Xanalyzer', '-analyzer-output=text')
foreach ($omnisInclude in @('lib/include', 'lib/libc/include/x86_64-windows-gnu',
    'lib/libc/include/generic-mingw', 'lib/libc/include/x86_64-windows-any', 'lib/libc/include/any-windows-any')) {
    $omnisArguments += @('-isystem', (Join-Path $omnisToolRoot $omnisInclude))
}
$omnisResults = @()
foreach ($omnisUnit in @('main', 'number')) {
    $omnisLog = Join-Path $omnisRoot "build/$omnisUnit-analysis.log"
    & $omnisCompiler clang @omnisArguments (Join-Path $omnisRoot "src/seed/$omnisUnit.c") `
        -o (Join-Path $omnisRoot "build/$omnisUnit-analysis.plist") *> $omnisLog
    $omnisStatus = $LASTEXITCODE
    $omnisWarnings = @(Select-String -LiteralPath $omnisLog -Pattern 'warning:').Count
    $omnisInputs = @{}
    $omnisSourceDir = Join-Path $omnisRoot 'src/seed'
    foreach ($omnisInput in (Get-ChildItem -LiteralPath $omnisSourceDir -File)) {
        if ($omnisInput.Extension -eq '.h' -or $omnisInput.BaseName -eq $omnisUnit -or
            ($omnisUnit -eq 'main' -and $omnisInput.Extension -eq '.inc')) {
            $omnisInputs[$omnisInput.Name] = (Get-FileHash -LiteralPath $omnisInput.FullName).Hash.ToLowerInvariant()
        }
    }
    $omnisResults += @{unit=$omnisUnit; exit=$omnisStatus; warnings=$omnisWarnings; inputs=$omnisInputs}
    if ($omnisStatus -ne 0 -or $omnisWarnings -gt 0) {
        Get-Content -LiteralPath $omnisLog
        throw "Analysis failed: $omnisUnit"
    }
}
$omnisResults | ConvertTo-Json | Set-Content -Encoding utf8 -LiteralPath (Join-Path $omnisRoot 'build/analysis-report.json')
Write-Output 'PASS: 2 translation units, no analyzer diagnostics'
