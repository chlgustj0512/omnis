#Requires -Version 7.3
# Forward values as separate arguments, including spaces and non-ASCII paths.
& python -B -X utf8 (Join-Path $PSScriptRoot 'src/tools/refactor.py') @args
exit $LASTEXITCODE
