# The Omnis plan selects project-relative files and header search order.
# Keep command options, filesystem grants and path resolution on the host.
function Read-OmnisCompilerPlan($Tool,$Reader) {
    $rows=& $Tool run $Reader 컴파일목록 | ConvertFrom-Json -NoEnumerate
    if ($LASTEXITCODE -or $rows -isnot [array] -or $rows.Count -ne 3) { throw 'E_INPUT_PLAN' }
    foreach ($i in 0..2) {
        if ($rows[$i] -isnot [array] -or !$rows[$i].Count) { throw 'E_INPUT_PLAN' }
        $seen=[Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        foreach ($item in $rows[$i]) {
            if ($item -isnot [string] -or !$seen.Add($item)) { throw 'E_INPUT_PLAN' }
            if ($i -lt 2) {
                if ($item -cnotmatch '\A(?:[a-z가-힣0-9_-]+/)*[a-z가-힣0-9_-]+\.c\z') { throw 'E_INPUT_PLAN' }
            } elseif (![StringComparer]::Ordinal.Equals($item,'.') -and
                      $item -cnotmatch '\A[a-z가-힣0-9_-]+(?:/[a-z가-힣0-9_-]+)*\z') {
                throw 'E_INPUT_PLAN'
            }
        }
    }
    if ($rows[1].Count -ne 1 -or [Array]::IndexOf($rows[0],$rows[1][0]) -ge 0) { throw 'E_INPUT_PLAN' }
    [ordered]@{units=[string[]]$rows[0];data=$rows[1][0];includes=[string[]]$rows[2]}
}

# One rule per explicit file grant. A blank line closes each nonempty group.
# Decode only LF boundaries. Unicode whitespace may be part of a filename.
function Read-OmnisDependencyGroups($Zig,$Source,$Plans,$Tool,$Reader) {
    $temp=[IO.Directory]::CreateTempSubdirectory('omnis-inputs-').FullName
    $files=[Collections.Generic.List[string]]::new()
    $output=Join-Path $temp 'paths.txt'
    try {
        $arguments=@('fold-files',$Reader,'의존시작','의존누적','의존완료')
        foreach ($plan in $Plans) {
            $options=$plan.options
            foreach ($unit in $plan.units) {
                $depfile=Join-Path $temp ($files.Count.ToString()+'.d')
                $files.Add($depfile)
                $null=& $Zig @options -MM -MT omnis -MF $depfile (Join-Path $Source $unit)
                if ($LASTEXITCODE) { throw "E_INPUT_SCAN $unit" }
                $arguments+=@('--read-file',$depfile)
            }
        }
        $receipt=& $Tool @arguments --write-text $output | ConvertFrom-Json -AsHashtable
        if ($LASTEXITCODE) {
            $units=@(foreach ($plan in $Plans) { $plan.units })
            if ($receipt -and $receipt['file'] -ge 1 -and $receipt['file'] -le $units.Count) {
                throw "E_INPUT_RULE $($units[$receipt.file-1]) $($receipt['error'])"
            }
            throw 'E_INPUT_RULE'
        }
        if ($receipt.format -cne 'omnis-fold-files/1' -or $receipt.files -ne $files.Count) { throw 'E_INPUT_RULE' }
        $bytes=[IO.File]::ReadAllBytes($output)
        if ($bytes.Length -ne $receipt.bytesWritten -or
            [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne $receipt.sha256) {
            throw 'E_INPUT_RESULT'
        }
        $text=[Text.UTF8Encoding]::new($false,$true).GetString($bytes)
        $groups=$text.Split("`n`n",[StringSplitOptions]::None)
        if ($groups.Count -ne $files.Count+1 -or $groups[-1] -cne '') { throw 'E_INPUT_GROUPS' }
        foreach ($i in 0..($files.Count-1)) {
            if (!$groups[$i]) { throw 'E_INPUT_GROUPS' }
            $groups[$i]
        }
    } finally {
        foreach ($path in $files) { [IO.File]::Delete($path) }
        [IO.File]::Delete($output)
        [IO.Directory]::Delete($temp,$false)
    }
}

function Get-OmnisCompilerInputs($Zig,$Source,$Stage,$Plans,$ExpectedStage,$Tool,$Reader,$Handles) {
    $paths=[Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    $dependencies=[ordered]@{}
    $groups=@(Read-OmnisDependencyGroups $Zig $Source $Plans $Tool $Reader)
    $index=0
    foreach ($plan in $Plans) {
        foreach ($unit in $plan.units) {
            $seen=[Collections.Generic.SortedSet[string]]::new([StringComparer]::Ordinal)
            foreach ($path in $groups[$index].Split([char]10)) {
                if (![IO.Path]::IsPathFullyQualified($path)) { throw "E_INPUT_PATH $unit" }
                $full=[IO.Path]::GetFullPath($path)
                $prefix=''
                $key=[IO.Path]::GetRelativePath($Source,$full).Replace('\','/')
                if ($key.StartsWith('../') -or [IO.Path]::IsPathRooted($key)) {
                    $key=[IO.Path]::GetRelativePath($Stage,$full).Replace('\','/')
                    if ([Array]::IndexOf($ExpectedStage,$key) -lt 0) { throw "E_INPUT_OUTSIDE $unit" }
                    $prefix='stage:'
                }
                $key=$prefix+$key
                $paths[$key]=$full
                $null=$seen.Add($key)
            }
            if (!$seen.Contains($unit)) { throw "E_INPUT_UNIT $unit" }
            $dependencies[$unit]=[string[]]$seen
            $index++
        }
    }
    $current=[ordered]@{}
    $staged=[ordered]@{}
    [string[]]$keys=$paths.Keys
    [Array]::Sort($keys,[StringComparer]::Ordinal)
    foreach ($key in $keys) {
        $hash=Get-OmnisInputHash $paths[$key] $Handles
        if ($key.StartsWith('stage:')) { $staged[$key.Substring(6)]=$hash }
        else { $current[$key]=$hash }
    }
    foreach ($name in $ExpectedStage) {
        if (!$staged.Contains($name)) { throw "E_INPUT_UNUSED $name" }
    }
    [ordered]@{current=$current;staged=$staged;dependencies=$dependencies}
}
