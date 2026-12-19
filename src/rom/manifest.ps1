# Shared by pages, dense and ROM. Verify the pinned rule before executing it.
function New-OmnisManifest([string]$Tool,[string]$Work) {
    $check=Join-Path $Work 'doctor.obc'
    New-OmnisObject $Tool (Join-Path $PSScriptRoot '구성검사.omni') $check
    $seal=Get-OmnisDigest $check
    if ($seal -cne '9260d938269b2c652f1af7c779b4fcc81953fd0145774832f702a449acf420a8') { throw 'E_COMPONENT_RULE' }
    $names='generator','contracts','profile','spans','quantities','contrast','logic','relocation','doctor'
    $entries='om_builtin_generator','om_builtin_contracts','om_builtin_profile','om_span_code','om_quantity_code','om_contrast_code','om_logic_code','om_address_data','om_doctor_data'
    $rows=(Invoke-OmnisStep $Tool @('run',$check,'구성목록')) | ConvertFrom-Json -NoEnumerate
    if ($rows.Count -ne 8) { throw 'E_COMPONENT_COUNT' }
    $rows+=,@('doctor.obc','구성검사',[string](Get-Item -LiteralPath $check).Length,$seal)
    $lines=for ($i=0; $i -lt $rows.Count; $i++) {
        $row=$rows[$i]
        $file=$names[$i]+'.obc'
        $path=Join-Path $Work $file
        if ($row.Count -ne 4 -or $row[0] -cne $file -or $row[1] -cnotmatch '^[가-힣]+\z' -or
            $row[2] -cne [string](Get-Item -LiteralPath $path).Length -or $row[3] -cne (Get-OmnisDigest $path)) {
            throw "E_COMPONENT_SOURCE $file"
        }
        '{L"'+$file+'","'+$file+'","'+$row[1]+'",'+$row[2]+',"'+$row[3]+'",'+$entries[$i]+'},'
    }
    [IO.File]::WriteAllText((Join-Path $Work 'component_ids.h'),($lines -join [char]10)+[char]10,$utf8)
}
