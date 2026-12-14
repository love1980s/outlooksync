function Get-OutlookAiPython {
    $projectRoot = Split-Path -Parent $PSScriptRoot
    $candidates = @()
    if ($env:OUTLOOK_AI_PYTHON) {
        $candidates += $env:OUTLOOK_AI_PYTHON
    }
    $candidates += @(
        (Join-Path $projectRoot ".venv\Scripts\python.exe"),
        (Join-Path ([Environment]::GetFolderPath("MyDocuments")) "outlooksync\.venv-test\Scripts\python.exe"),
        (Join-Path ([Environment]::GetFolderPath("MyDocuments")) "outlooksync\.venv\Scripts\python.exe")
    )
    $python = $candidates |
        Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) } |
        Select-Object -First 1
    if (-not $python) {
        $command = Get-Command python.exe -ErrorAction SilentlyContinue
        if ($command) {
            $python = $command.Source
        }
    }
    if (-not $python) {
        throw "No usable Python was found. Set OUTLOOK_AI_PYTHON to Python with pywin32 installed."
    }
    return $python
}
