#Requires -Version 7.5
[CmdletBinding(PositionalBinding=$false)]
param(
    [Alias('File')][string]$파일,
    [Alias('Amount')][string]$숫자열,
    [Alias('Quantity')][string]$곱할열,
    [Alias('Group')][string]$묶을열,
    [Alias('Column')][string[]]$조건열,
    [Alias('Value')][AllowEmptyString()][string[]]$조건값,
    [Alias('MaxGroups')][ValidateRange(1,256)][int]$항목한도,
    [Alias('Output')][ValidateNotNullOrEmpty()][string]$결과,
    [Alias('Exe')][string]$실행기=(Join-Path $PSScriptRoot '../../build/first/omnis.exe')
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$settings=@{}
foreach ($key in $PSBoundParameters.Keys) {
    if ($key -in '파일','숫자열','곱할열','묶을열','조건열','조건값','항목한도') {
        $settings[$key]=$PSBoundParameters[$key]
    }
}
if ($settings.ContainsKey('파일')) {
    if (!$파일 -or !(Test-Path -LiteralPath $파일 -PathType Leaf)) { throw 'E_INPUT_FILE 입력 파일을 찾을 수 없습니다.' }
    $settings.파일=(Get-Item -LiteralPath $파일).FullName
    switch ([IO.Path]::GetExtension($파일)) {
        '.tsv' { $settings.탭=$true }
        '.csv' {}
        default { throw 'E_INPUT_FORMAT UTF-8 CSV 또는 TSV로 저장한 파일을 선택하세요.' }
    }
}
if (!(Test-Path -LiteralPath $실행기 -PathType Leaf)) { throw 'E_RUNNER 실행기가 없습니다. BUILD.md 1단계로 만들어 주세요.' }
if ($결과) {
    $dest=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($결과)
    if (Test-Path -LiteralPath $dest) { throw 'E_OUTPUT_EXISTS 기존 결과를 보존했습니다. 새 파일 이름을 지정하세요.' }
    if ([IO.Path]::GetExtension($dest) -ne '.json') { throw 'E_OUTPUT_FORMAT 결과 파일은 .json으로 지정하세요.' }
    if (![IO.Directory]::Exists([IO.Path]::GetDirectoryName($dest))) { throw 'E_OUTPUT_FOLDER 결과를 둘 폴더가 없습니다.' }
    $settings.원문=$true
}

# Reuse the verified distribution's front end in a clean private directory.
$work=[IO.Directory]::CreateTempSubdirectory('omnis-sum-')
$stage=$null
try {
    $runner=Join-Path $work.FullName 'omnis-build.exe'
    $pkg=Join-Path $work.FullName '합산.ons'
    $image=Join-Path $work.FullName '합산.obc'
    Copy-Item -LiteralPath $실행기 -Destination $runner
    foreach ($file in '표계산.ps1','주문금액.csv') {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $work.FullName
    }
    $sources=foreach ($name in '조건찾기.omni','표누적.omni','수읽기.omni','열합계.omni') {
        Join-Path $PSScriptRoot $name
    }
    & $runner pack $pkg @sources | Out-Null
    if ($LASTEXITCODE) { throw 'E_PACK 정산 원문을 묶을 수 없습니다.' }
    & $runner build $pkg $image | Out-Null
    if ($LASTEXITCODE) { throw 'E_BUILD 정산 프로그램을 만들 수 없습니다.' }
    $answer=& (Join-Path $work.FullName '표계산.ps1') @settings
    if (!$결과) { Write-Output $answer; return }
    $receipt=ConvertFrom-Json -InputObject $answer -DateKind String
    $fields=$receipt.root.payload.fields
    if ($receipt.phase -cne 'finish' -or $receipt.root.tag -cne 'ok' -or
        [string]$receipt.rows -cne $fields.읽은행.value) { throw 'E_SUM_INCOMPLETE 전체 자료를 확인하지 못했습니다.' }
    $temporary=Join-Path ([IO.Path]::GetDirectoryName($dest)) ([IO.Path]::GetRandomFileName())
    $stream=[IO.File]::Open($temporary,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    $stage=$temporary
    try {
        $bytes=[Text.Encoding]::UTF8.GetBytes($answer+[char]10)
        $stream.Write($bytes,0,$bytes.Length)
        $stream.Flush($true)
    } finally { $stream.Dispose() }
    [IO.File]::Move($stage,$dest,$false)
    $stage=$null
    $total=if ($fields.총합.tag -ceq 'some') { $fields.총합.payload.value } else { '없음' }
    Write-Output ("선택한 행 {0}건   총합 {1}   저장한 파일 {2}" -f $fields.선택행.value,$total,$dest)
} finally {
    if ($stage -and [IO.File]::Exists($stage)) { [IO.File]::Delete($stage) }
    # Remove only the known products of this invocation. Never recurse.
    foreach ($name in '표계산.ps1','주문금액.csv','합산.obc','합산.ons','omnis-build.exe') {
        [IO.File]::Delete((Join-Path $work.FullName $name))
    }
    $work.Delete()
}
