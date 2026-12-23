# The compiler needs none of these apps. A developer build can supply one
# optional program for both operations. Keep the per-operation fallback so
# editing an unrelated tool cannot break an otherwise valid command.
function Get-OmnisLineSources([string]$Mode) {
    $lib=Join-Path $PSScriptRoot '../stdlib/text16'
    foreach ($name in '문자.omni','문자표.omni','이음표.omni','파일읽기.omni') {
        Join-Path $lib $name
    }
    if ($Mode -ne 'Find') {
        Join-Path $PSScriptRoot '글자편집.omni'
        Join-Path $PSScriptRoot '원문줄.omni'
    }
    if ($Mode -ne 'Read') { Join-Path $PSScriptRoot '문구찾기.omni' }
}

function New-OmnisLineProgram([string]$Runner,[string]$OutputPath,[string[]]$Inputs) {
    $parts=foreach ($item in $Inputs[1..($Inputs.Length-1)]) { '--source'; $item }
    $null=& $Runner build $Inputs[0] $OutputPath @parts
    if ($LASTEXITCODE) { throw '원문 줄 도구를 제작하지 못했습니다.' }
}

function Get-OmnisLineDigest([string]$Path,[Collections.Generic.List[IO.FileStream]]$Held) {
    $file=[IO.File]::OpenRead($Path)
    $Held.Add($file)
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($file))
}

# Input names and order affect diagnostics. Hold the same inputs read-only
# until the build or the use of the prepared program has finished.
function Get-OmnisLineRevision([string[]]$Inputs,[Collections.Generic.List[IO.FileStream]]$Held) {
    $rows=foreach ($item in $Inputs) {
        [IO.Path]::GetFileName($item) + '=' + (Get-OmnisLineDigest $item $Held)
    }
    $rows -join '|'
}

function New-OmnisLineBundle([string]$Runner,[string]$Directory) {
    $held=[Collections.Generic.List[IO.FileStream]]::new()
    try {
        $inputs=Get-OmnisLineSources Both
        $revision=Get-OmnisLineRevision $inputs $held
        $image=Join-Path $Directory 'lines.obc'
        New-OmnisLineProgram $Runner $image $inputs
        [ordered]@{revision=$revision;image=(Get-OmnisLineDigest $image $held)}
    } finally { foreach ($file in $held) { $file.Dispose() } }
}

function Open-OmnisLineBundle([string]$Runner,[Collections.Generic.List[IO.FileStream]]$Held) {
    # Take no path or command from metadata. The selected installation is
    # trusted as a unit. Missing, changed or older builds use a private build.
    $dir=[IO.Path]::GetDirectoryName($Runner)
    $image=Join-Path $dir 'lines.obc'
    if (![IO.File]::Exists($image)) { return }
    try {
        $record=[IO.File]::ReadAllText((Join-Path $dir 'rebuild.json')) | ConvertFrom-Json -AsHashtable
        if ($record.format -cne 'omnis-trace-build/1' -or !$record.lineProgram) { return }
        $actual=Get-OmnisLineDigest $Runner $Held
        if ($record.compiler.Count -ne 2 -or $actual -cne $record.compiler[0] -or $actual -cne $record.compiler[1]) { return }
        if ((Get-OmnisLineRevision (Get-OmnisLineSources Both) $Held) -cne $record.lineProgram.revision) { return }
        if ((Get-OmnisLineDigest $image $Held) -cne $record.lineProgram.image) { return }
        return @{path=$image;sha256=$record.lineProgram.image}
    } catch { Write-Verbose "원문 줄 도구를 다시 제작합니다. $($_.Exception.Message)" }
}
