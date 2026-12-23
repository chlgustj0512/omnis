#requires -Version 7.3
[CmdletBinding(DefaultParameterSetName='Read')]
param(
    [Parameter(Mandatory,Position=0)][Alias('원문')][string]$Source,
    [Parameter(Mandatory,Position=1,ParameterSetName='Read')][ValidateRange('Positive')][Alias('첫줄')][int]$Line,
    [Parameter(ParameterSetName='Read')][ValidateRange('Positive')][Alias('줄수')][int]$Count=1,
    [Parameter(Mandatory,ParameterSetName='Run')][Alias('실행')][switch]$Run,
    [Parameter(ParameterSetName='Run')][ValidatePattern('^[^-]')][Alias('함수')][string]$Entry,
    [Parameter(Mandatory,ParameterSetName='Find')][ValidateNotNullOrEmpty()][Alias('찾기')][string]$Find,
    [Parameter(ParameterSetName='Find')][Parameter(ParameterSetName='Run')][Alias('추가원문')][string[]]$AdditionalSource=@(),
    [Parameter(ParameterSetName='Run')][Alias('인자')][string[]]$Argument=@(),
    [Alias('실행기')][string]$Exe=(Join-Path $PSScriptRoot 'build/first/omnis.exe')
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false

function Get-OmnisLines([IO.FileStream[]]$Sources, [int]$First, [int]$Length, [string]$Needle) {
    $lib=Join-Path $PSScriptRoot 'src/stdlib/text16'
    $stream=Join-Path $PSScriptRoot 'src/stream'
    $tmp=[IO.Directory]::CreateTempSubdirectory('omnis-lines-')
    $image=Join-Path $tmp.FullName 'lines.obc'
    try {
        $parts=@('--source',"$lib/문자표.omni",'--source',"$lib/이음표.omni",'--source',"$lib/파일읽기.omni")
        if ($Needle) { $parts+=@('--source',"$stream/문구찾기.omni") }
        else { $parts+=@('--source',"$stream/글자편집.omni",'--source',"$stream/원문줄.omni") }
        $null=& $Exe build "$lib/문자.omni" $image @parts
        if ($LASTEXITCODE) { throw '원문 줄 도구를 제작하지 못했습니다.' }
        if ($Needle) {
            # Build once. Only the search program runs, even for invalid source code.
            $literal=ConvertTo-Json -InputObject $Needle -Compress
            $hits=[Collections.Generic.List[string]]::new()
            foreach ($sourceFile in $Sources) {
                $response=& $Exe plan-stream $image 문자::검색준비 문자::묶어검색 문자::검색완료 --read-file $sourceFile.Name --arg $literal
                if ($LASTEXITCODE) { throw "원문 검색 실패 · $($sourceFile.Name)" }
                $plan=($response | ConvertFrom-Json).plan
                if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($sourceFile)) -ne $plan.inputSha256) {
                    throw '검색한 원문 판본이 일치하지 않습니다.'
                }
                foreach ($number in $plan.summary.Split("`n",[StringSplitOptions]::RemoveEmptyEntries)) {
                    $hits.Add("$($sourceFile.Name):$number")
                }
            }
            # Nothing is published if a later file failed.
            return $hits
        }
        $File=$Sources[0]
        $call=@($image,'문자::줄준비','문자::줄발췌','문자::줄완료','--read-file',$File.Name,'--arg',$First,'--arg',$Length)
        $response=& $Exe plan-stream @call
        if ($LASTEXITCODE) { throw '요청한 원문 줄을 읽지 못했습니다.' }
        $plan=($response | ConvertFrom-Json).plan
        $range=$plan.summary | ConvertFrom-Json
        # Only Omnis determines the range. Match both the held source and the
        # exact proposed bytes before displaying anything from this file.
        $sha=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($File))
        if ($sha -ne $plan.inputSha256 -or $range.endByte-$range.startByte -ne $plan.outputBytes) {
            throw '원문 판본이나 발췌 범위가 일치하지 않습니다.'
        }
        $File.Position=$range.startByte
        $bytes=[byte[]]::new($plan.outputBytes)
        $File.ReadExactly($bytes,0,$bytes.Length)
        if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne $plan.outputSha256) {
            throw '발췌한 원문이 미리보기와 다릅니다.'
        }
        # A single CR, ESC or other control must not rewrite the terminal.
        $text=[Text.Encoding]::UTF8.GetString($bytes)
        return $text -replace '\r(?!\n)|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', { '\u{0:x4}' -f [int][char]$_.Value }
    } finally {
        [IO.File]::Delete($image)
        $tmp.Delete()
    }
}

$Exe=(Get-Item -LiteralPath $Exe).FullName
$files=[Collections.Generic.List[IO.FileStream]]::new()
$encoding=[Console]::OutputEncoding
try {
    [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
    foreach ($item in (@($Source) + $AdditionalSource)) {
        $path=(Get-Item -LiteralPath $item).FullName
        if ([IO.Path]::GetExtension($path) -ne '.omni') { throw '옴니스 원문(.omni)을 지정하세요.' }
        $files.Add([IO.File]::Open($path,'Open','Read','Read'))
    }
    if ($PSCmdlet.ParameterSetName -ne 'Run') {
        try {
            if ($PSCmdlet.ParameterSetName -eq 'Find') { Get-OmnisLines -Sources $files.ToArray() -Needle $Find }
            else { [Console]::Out.Write((Get-OmnisLines $files[0] $Line $Count)) }
        }
        catch {
            [Console]::Error.WriteLine($_.Exception.Message)
            if ((Get-Variable LASTEXITCODE -ValueOnly -ErrorAction SilentlyContinue) -eq 3) { exit 3 }
            exit 2
        }
        exit 0
    }
    if (!$Run) { throw '실행하려면 -Run을 지정하세요.' }
    # Keep stdout and the exit code of run. Never open a path from stderr.
    $start=[Diagnostics.ProcessStartInfo]::new($Exe)
    $start.UseShellExecute=$false
    $start.RedirectStandardError=$true
    $start.StandardErrorEncoding=[Text.Encoding]::UTF8
    $start.ArgumentList.Add('run')
    $start.ArgumentList.Add($files[0].Name)
    if ($Entry) { $start.ArgumentList.Add($Entry) }
    for ($i=1; $i -lt $files.Count; $i++) {
        $start.ArgumentList.Add('--source')
        $start.ArgumentList.Add($files[$i].Name)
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
        $owners=@($files | Where-Object { $_.Name -ceq $label -or [IO.Path]::GetFileName($_.Name) -ceq $label })
        if ($owners.Count -eq 1) {
            try {
                $excerpt=Get-OmnisLines $owners[0] $number 1
                [Console]::Error.WriteLine("  $number | " + ($excerpt -replace '\r?\n\z',''))
            } catch { [Console]::Error.WriteLine($_.Exception.Message) }
        }
    }
    exit $status
} finally {
    foreach ($file in $files) { $file.Dispose() }
    [Console]::OutputEncoding=$encoding
}
