# Read the pinned Zig driver's Make rules. Only dependency names are decoded.
# No generated C source, shell command or absolute checkout path is persisted.
function Get-OmnisCompilerInputs($Zig,$Source,$Stage,$Plans,$ExpectedStage) {
    $paths=[Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    $dependencies=[ordered]@{}
    $depfile=[IO.Path]::GetTempFileName()
    try {
        foreach ($plan in $Plans) {
            $options=$plan.options
            foreach ($unit in $plan.units) {
                & $Zig @options -MM -MT omnis -MF $depfile (Join-Path $Source $unit)
                if ($LASTEXITCODE) { throw "E_INPUT_SCAN $unit" }
                $rule=[IO.File]::ReadAllText($depfile)
                if (!$rule.StartsWith('omnis:',[StringComparison]::Ordinal)) { throw "E_INPUT_RULE $unit" }
                $body=[regex]::Replace($rule.Substring(6),'\\\r?\n',' ')
                $seen=[Collections.Generic.SortedSet[string]]::new([StringComparer]::Ordinal)
                foreach ($word in [regex]::Matches($body,'(?:\\[ \t#]|[^\s])+')) {
                    $path=[regex]::Replace($word.Value,'\\([ \t#])','$1').Replace('$$','$')
                    if (![IO.Path]::IsPathFullyQualified($path)) { throw "E_INPUT_PATH $unit" }
                    $full=[IO.Path]::GetFullPath($path)
                    $prefix=''
                    $key=[IO.Path]::GetRelativePath($Source,$full).Replace('\','/')
                    if ($key.StartsWith('../') -or [IO.Path]::IsPathRooted($key)) {
                        $key=[IO.Path]::GetRelativePath($Stage,$full).Replace('\','/')
                        if ($key -cnotin $ExpectedStage) { throw "E_INPUT_OUTSIDE $unit" }
                        $prefix='stage:'
                    }
                    $key=$prefix+$key
                    $paths[$key]=$full
                    $null=$seen.Add($key)
                }
                if (!$seen.Contains($unit)) { throw "E_INPUT_UNIT $unit" }
                $dependencies[$unit]=[string[]]$seen
            }
        }
    } finally {
        [IO.File]::Delete($depfile)
    }
    $current=[ordered]@{}
    $staged=[ordered]@{}
    [string[]]$keys=$paths.Keys
    [Array]::Sort($keys,[StringComparer]::Ordinal)
    foreach ($key in $keys) {
        $hash=(Get-FileHash -LiteralPath $paths[$key]).Hash
        if ($key.StartsWith('stage:')) { $staged[$key.Substring(6)]=$hash }
        else { $current[$key]=$hash }
    }
    foreach ($name in $ExpectedStage) {
        if (!$staged.Contains($name)) { throw "E_INPUT_UNUSED $name" }
    }
    [ordered]@{current=$current;staged=$staged;dependencies=$dependencies}
}
