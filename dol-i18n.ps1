$ErrorActionPreference = 'Stop'
$entry = Join-Path $PSScriptRoot '__main__.py'
if (Get-Command py.exe -ErrorAction SilentlyContinue) {
    & py.exe -3 -X utf8 -B $entry @args
} elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
    & python3 -X utf8 -B $entry @args
} else {
    & python -X utf8 -B $entry @args
}
exit $LASTEXITCODE
