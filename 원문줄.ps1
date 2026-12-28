#requires -Version 7.3
[CmdletBinding(DefaultParameterSetName='Read')]
param(
    [Parameter(Mandatory,Position=0)][Alias('원문')][string]$Source,
    [Parameter(Mandatory,Position=1,ParameterSetName='Read')][ValidateRange('Positive')][Alias('첫줄')][int]$Line,
    [Parameter(ParameterSetName='Read')][ValidateRange('Positive')][Alias('줄수')][int]$Count=1,
    [Parameter(Mandatory,ParameterSetName='Run')][Alias('실행')][switch]$Run,
    [Parameter(ParameterSetName='Run')][ValidatePattern('^[^-]')][Alias('함수')][string]$Entry,
    [Parameter(Mandatory,ParameterSetName='Find')][ValidateNotNullOrEmpty()][Alias('찾기')][string]$Find,
    [Parameter(ParameterSetName='Find')][Alias('내용')][switch]$ShowLine,
    [Parameter(ParameterSetName='Find')][Parameter(ParameterSetName='Run')][Alias('추가원문')][string[]]$AdditionalSource=@(),
    [Parameter(ParameterSetName='Run')][Alias('인자')][string[]]$Argument=@(),
    [Alias('실행기')][string]$Exe=(Join-Path $PSScriptRoot 'build/first/omnis.exe')
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false

function Get-OmnisLinePlan($Tool,[IO.FileStream]$File,[string[]]$Entries,[string[]]$Values,[string]$Failure,
                          [string]$Access='--read-file') {
    $response=& $Exe plan-stream $Tool.path @Entries $Access $File.Name @Values
    if ($LASTEXITCODE) { throw $Failure }
    $plan=($response | ConvertFrom-Json).plan
    if ($plan.imageSha256 -ne $Tool.sha256 -or
        $plan.inputSha256 -ne [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($File))) {
        throw '실행한 줄 도구나 원문 판본이 일치하지 않습니다.'
    }
    return $plan
}

# Always read from the same held file whose full digest the plan matched.
# Search ranges include LF when present. A lone CR is part of the source.
function Read-OmnisExcerpt([IO.FileStream]$File, [long]$StartByte, [long]$EndByte,
                          [string]$Digest, [switch]$SingleLine) {
    if ($StartByte -lt 0 -or $StartByte -ge $EndByte -or $EndByte -gt $File.Length) {
        throw '원문 발췌 범위가 올바르지 않습니다.'
    }
    if ($File.Position -ne $StartByte) { $File.Position=$StartByte }
    $bytes=[byte[]]::new($EndByte-$StartByte)
    $File.ReadExactly($bytes,0,$bytes.Length)
    if (!$SingleLine -and [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne $Digest) {
        throw '발췌한 원문이 미리보기와 다릅니다.'
    }
    $text=[Text.Encoding]::UTF8.GetString($bytes)
    # Keep original line endings in excerpts. Never print a second line
    # or a direction override in a single search result.
    $controls='\r(?!\n)|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]'
    if ($SingleLine) {
        $text=$text -replace '\r?\n\z',''
        $controls+='|[\r\n\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]'
    }
    return $text -replace $controls, { '\u{0:x4}' -f [int][char]$_.Value }
}

function Get-OmnisInputLabel($Member) {
    if ($Member.PSObject.Properties['file']) { return $Member.file }
    return $Member.path
}

function Get-OmnisLines([IO.FileStream[]]$Sources, [int]$First, [int]$Length, [string]$Needle, $Listed, [switch]$IncludeLine) {
    . (Join-Path $PSScriptRoot 'src/stream/line-program.ps1')
    $held=[Collections.Generic.List[IO.FileStream]]::new()
    $tmp=$null
    try {
        $tool=Open-OmnisLineBundle $Exe $held
        if (!$tool) {
            $tmp=[IO.Directory]::CreateTempSubdirectory('omnis-lines-')
            $image=Join-Path $tmp.FullName 'lines.obc'
            $mode=if ($Needle) { 'Find' } else { 'Read' }
            New-OmnisLineProgram $Exe $image (Get-OmnisLineSources $mode)
            $tool=@{path=$image;sha256=(Get-OmnisLineDigest $image $held)}
        }
        $access=if ($Listed) { '--read-exact' } else { '--read-file' }
        if ($Needle) {
            # Only the search program runs, even for invalid source code.
            $literal=ConvertTo-Json -InputObject $Needle -Compress
            $hits=[Collections.Generic.List[string]]::new()
            $entries=if ($IncludeLine) {
                @('문자::범위준비','문자::범위검색','문자::범위완료')
            } else {
                @('문자::검색준비','문자::묶어검색','문자::검색완료')
            }
            for ($i=0; $i -lt $Sources.Count; $i++) {
                $sourceFile=$Sources[$i]
                $name=if ($Listed) { Get-OmnisInputLabel $Listed.sources[$i] } else { $sourceFile.Name }
                $plan=Get-OmnisLinePlan $tool $sourceFile $entries @('--arg',$literal) "원문 검색 실패 · $name" $access
                foreach ($hit in $plan.summary.Split("`n",[StringSplitOptions]::RemoveEmptyEntries)) {
                    if (!$IncludeLine) {
                        $hits.Add("${name}:$hit")
                        continue
                    }
                    if ($hit -cnotmatch '\A([1-9][0-9]*) ([0-9]+) ([0-9]+)\z') { throw '검색 구간을 읽지 못했습니다.' }
                    $number=$Matches[1]
                    $excerpt=Read-OmnisExcerpt $sourceFile $Matches[2] $Matches[3] -SingleLine
                    $hits.Add("${name}:$number | $excerpt")
                }
            }
            # Nothing is published if a later file failed.
            return $hits
        }
        $File=$Sources[0]
        $entries=@('문자::줄준비','문자::줄발췌','문자::줄완료')
        $plan=Get-OmnisLinePlan $tool $File $entries @('--arg',$First,'--arg',$Length) '요청한 원문 줄을 읽지 못했습니다.' $access
        $range=$plan.summary | ConvertFrom-Json
        # Only Omnis determines the range. Match both the held source and the
        # exact proposed bytes before displaying anything from this file.
        if ($range.endByte-$range.startByte -ne $plan.outputBytes) {
            throw '원문 발췌 범위가 일치하지 않습니다.'
        }
        return Read-OmnisExcerpt $File $range.startByte $range.endByte -Digest $plan.outputSha256
    } finally {
        foreach ($handle in $held) { $handle.Dispose() }
        if ($tmp) {
            [IO.File]::Delete($image)
            $tmp.Delete()
        }
    }
}

$Exe=(Get-Item -LiteralPath $Exe).FullName
$files=[Collections.Generic.List[IO.FileStream]]::new()
$manifest=$null
$encoding=[Console]::OutputEncoding
try {
    [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
    $listed=$null
    try {
        if ($PSCmdlet.ParameterSetName -ne 'Read' -and [IO.Path]::GetExtension($Source) -eq '.omapp') {
            if ($AdditionalSource.Count) { throw '입력 목록과 추가 원문을 함께 사용할 수 없습니다.' }
            $manifest=[IO.File]::OpenRead((Get-Item -LiteralPath $Source).FullName)
            $result=& $Exe read-source --inputs $manifest.Name
            if ($LASTEXITCODE) { exit $LASTEXITCODE }
            $listed=$result | ConvertFrom-Json
            if ($listed.format -cnotin @('omnis-source-paths/1','omnis-source-paths/2') -or !$listed.sources.Count) {
                throw '원문 목록을 확인하지 못했습니다.'
            }
            foreach ($member in $listed.sources) { $files.Add([IO.File]::OpenRead($member.resolved)) }
        } else {
            foreach ($item in (@($Source) + $AdditionalSource)) {
                $path=(Get-Item -LiteralPath $item).FullName
                if ([IO.Path]::GetExtension($path) -ne '.omni') { throw '옴니스 원문(.omni)을 지정하세요.' }
                $files.Add([IO.File]::Open($path,'Open','Read','Read'))
            }
        }
        if ($PSCmdlet.ParameterSetName -eq 'Find') {
            Get-OmnisLines -Sources $files.ToArray() -Needle $Find -Listed $listed -IncludeLine:$ShowLine
        } elseif ($PSCmdlet.ParameterSetName -eq 'Read') {
            [Console]::Out.Write((Get-OmnisLines $files[0] $Line $Count))
        }
    } catch {
        [Console]::Error.WriteLine($_.Exception.Message)
        if ((Get-Variable LASTEXITCODE -ValueOnly -ErrorAction SilentlyContinue) -eq 3) { exit 3 }
        exit 2
    }
    if ($PSCmdlet.ParameterSetName -ne 'Run') { exit 0 }
    if (!$Run) { throw '실행하려면 -Run을 지정하세요.' }
    # Keep stdout and the exit code of run. Never open a path from stderr.
    $start=[Diagnostics.ProcessStartInfo]::new($Exe)
    $start.UseShellExecute=$false
    $start.RedirectStandardError=$true
    $start.StandardErrorEncoding=[Text.Encoding]::UTF8
    $start.ArgumentList.Add('run')
    if ($listed) {
        # The native loader owns lock and library checks, including the root boundary.
        $start.ArgumentList.Add('--inputs')
        $start.ArgumentList.Add($manifest.Name)
    } else { $start.ArgumentList.Add($files[0].Name) }
    if ($Entry) { $start.ArgumentList.Add($Entry) }
    if (!$listed) {
        for ($i=1; $i -lt $files.Count; $i++) {
            $start.ArgumentList.Add('--source')
            $start.ArgumentList.Add($files[$i].Name)
        }
    }
    foreach ($value in $Argument) {
        $start.ArgumentList.Add('--arg')
        $start.ArgumentList.Add($value)
    }
    $process=[Diagnostics.Process]::Start($start)
    try {
        $diagnostic=$process.StandardError.ReadToEnd()
        $process.WaitForExit()
        $status=$process.ExitCode
    } finally { $process.Dispose() }
    [Console]::Error.Write($diagnostic)
    # [-] can be a default location for an entry error, not a source statement.
    if ($status -and $diagnostic -cmatch "\A([^\r\n]+?):([1-9][0-9]*) \[[0-9]+(?:-[0-9]+)*\] E_[A-Z0-9_]+: ") {
        $label=$Matches[1]
        $number=[int]$Matches[2]
        $owners=@(for ($i=0; $i -lt $files.Count; $i++) {
            $name=if ($listed) { Get-OmnisInputLabel $listed.sources[$i] } else { $files[$i].Name }
            if ($name -ceq $label -or [IO.Path]::GetFileName($name) -ceq $label) { $files[$i] }
        })
        if ($owners.Count -eq 1) {
            try {
                $excerpt=Get-OmnisLines $owners[0] $number 1 -Listed $listed
                [Console]::Error.WriteLine("  $number | " + ($excerpt -replace '\r?\n\z',''))
            } catch { [Console]::Error.WriteLine($_.Exception.Message) }
        }
    }
    exit $status
} finally {
    foreach ($file in $files) { $file.Dispose() }
    if ($manifest) { $manifest.Dispose() }
    [Console]::OutputEncoding=$encoding
}
