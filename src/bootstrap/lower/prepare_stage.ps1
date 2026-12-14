param([Parameter(Mandatory)][string]$Directory, [Parameter(Mandatory)][string]$Seed)
$ErrorActionPreference = 'Stop'
$bootstrap = [IO.Path]::GetFullPath((Split-Path $PSScriptRoot))
$Directory = [IO.Path]::GetFullPath($Directory)
$Seed = [IO.Path]::GetFullPath($Seed)
$stage = Join-Path $Directory ('stage-' + [guid]::NewGuid().ToString('N'))
$previousEncoding = [Console]::OutputEncoding

# Omnis owns both the ordered fragment list and the source transformation.
# This wrapper only grants files inside the bootstrap tree and stages outputs.
function Invoke-StageTool([string[]]$Arguments) {
    $reply = & $Seed @Arguments
    if ($LASTEXITCODE -ne 0) { throw "옴니스 원문 조립 실패 ($LASTEXITCODE) $reply" }
    return $reply
}
function Build-StageTool([string]$Name) {
    $inputPath = Join-Path $stage "$Name.omni"
    $outputPath = Join-Path $stage "$Name.obc"
    $null = Invoke-StageTool @('build',$inputPath,$outputPath)
}
function Join-StageSource([string]$Name, [string]$Image, [string]$Plan, [string]$Reducer) {
    $names = (Invoke-StageTool @('run',$Image,"$($Plan)목록")) | ConvertFrom-Json -NoEnumerate
    if ($names -isnot [array] -or !$names.Count) { throw '조립할 원본 목록을 확인하세요.' }
    $arguments = @('fold-files',$Image,"$($Plan)시작","$($Reducer)누적","$($Reducer)완료")
    foreach ($relative in $names) {
        if ($relative -isnot [string] -or [IO.Path]::IsPathRooted($relative)) { throw '상대 원본 이름이 필요합니다.' }
        $source = [IO.Path]::GetFullPath($relative,$bootstrap)
        if (!$source.StartsWith(($bootstrap + [IO.Path]::DirectorySeparatorChar),[StringComparison]::OrdinalIgnoreCase) -or
            ![string]::Equals([IO.Path]::GetExtension($source),'.omni',[StringComparison]::OrdinalIgnoreCase)) {
            throw "원문 조립 범위를 벗어났습니다. $relative"
        }
        $arguments += @('--read-file',$source)
    }
    $out = Join-Path $stage "$Name.omni"
    $receipt = (Invoke-StageTool ($arguments + @('--write-text',$out))) | ConvertFrom-Json
    if ($receipt.format -cne 'omnis-fold-files/1' -or $receipt.files -ne $names.Count -or
        $receipt.sha256 -ne (Get-FileHash -Algorithm SHA256 -LiteralPath $out).Hash) {
        throw "조립 결과가 일치하지 않습니다. $Name"
    }
    Build-StageTool $Name
}

$null = [IO.Directory]::CreateDirectory($stage)
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $initial = Join-Path $stage '첫조립.obc'
    $null = Invoke-StageTool @('build',(Join-Path $PSScriptRoot '첫조립.omni'),$initial)
    Join-StageSource '조립' $initial '첫' '첫'
    $assembler = Join-Path $stage '조립.obc'
    Join-StageSource 'generator' $assembler '생성기' '조립'
    Join-StageSource 'contracts' $assembler '검사기' '조립'
    $null = Invoke-StageTool @('build',(Join-Path $PSScriptRoot '실행규격.omni'),(Join-Path $stage 'profile.obc'))
    # Don't replace either installed kernel if any assembly or build failed.
    foreach ($file in 'generator.omni','contracts.omni','generator.obc','contracts.obc','profile.obc') {
        [IO.File]::Move((Join-Path $stage $file),(Join-Path $Directory $file),$true)
    }
} finally {
    [Console]::OutputEncoding = $previousEncoding
    foreach ($file in '첫조립.obc','조립.omni','조립.obc','generator.omni','contracts.omni','generator.obc','contracts.obc','profile.obc') {
        $path = Join-Path $stage $file
        if ([IO.File]::Exists($path)) { [IO.File]::Delete($path) }
    }
    [IO.Directory]::Delete($stage,$false)
}
