# Both generations run the same Omnis selection. No generated C, include
# paths or compiler switches from an unchecked program enter the build.
$hostRules=Import-PowerShellDataFile -LiteralPath (Join-Path $PSScriptRoot 'host.psd1')

function New-OmnisInputs([string]$Tool,[string]$Work,[ValidateSet('host','dense','pages')][string]$Profile) {
    $image=Join-Path $Work 'inputs.obc'
    New-OmnisObject $Tool (Join-Path $PSScriptRoot '호스트조립.omni') $image
    if ((Get-OmnisDigest $image) -cne $hostRules.Plan) { throw 'E_HOST_PLAN' }
    $rows=(Invoke-OmnisStep $Tool @('run',$image,'조립대상')) | ConvertFrom-Json -NoEnumerate
    $profiles='host','dense','pages'
    if ($rows.Count -ne $profiles.Count) { throw 'E_HOST_PROFILES' }
    $files=for ($i=0; $i -lt $rows.Count; $i++) {
        $row=$rows[$i]
        $key=$profiles[$i]
        $paths=$hostRules.Paths[$key]
        if ($row.Count -ne $paths.Count+1 -or $row[0] -cne $key) { throw 'E_HOST_PROFILE' }
        for ($j=0; $j -lt $paths.Count; $j++) {
            $path=$row[$j+1]
            if ($path -cne $paths[$j]) { throw 'E_HOST_SOURCE' }
            if ($key -ceq 'host' -or $key -ceq $Profile) {
                if (!(Test-Path -LiteralPath (Join-Path $source $path) -PathType Leaf)) { throw "E_HOST_FILE $path" }
                $path
            }
        }
    }
    $plan=[ordered]@{profile=$Profile;files=$files}
    [IO.File]::WriteAllText((Join-Path $Work 'host-plan.json'),(ConvertTo-Json $plan -Compress),$utf8)
    '-DOMNIS_VERIFIED_HOST=1'
    if ($Profile -ceq 'dense') { '-DOMNIS_DENSE_HOST=1' }
    if ($Profile -ceq 'pages') { '-DOMNIS_PAGES_HOST=1' }
    Join-Path $source $files[0]
}
