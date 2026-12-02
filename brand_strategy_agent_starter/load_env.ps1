# load_env.ps1 — loads .env into the current PowerShell session.
#
# Usage (from this project folder):
#     . .\load_env.ps1
#
# The leading dot is "dot-sourcing" — required so the env vars stick
# in your current shell instead of disappearing when the script exits.
#
# Without the dot it WILL NOT WORK. The vars get set in a child process
# that exits immediately.

$envFile = Join-Path $PSScriptRoot ".env"

if (-not (Test-Path $envFile)) {
    Write-Warning ".env not found at $envFile"
    Write-Host "Create one by copying .env.example to .env and filling in your keys:" -ForegroundColor Yellow
    Write-Host "    Copy-Item .env.example .env" -ForegroundColor Yellow
    Write-Host "    notepad .env" -ForegroundColor Yellow
    return
}

$loaded = 0
Get-Content $envFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -eq '' -or $line.StartsWith('#')) { return }
    if ($line -match '^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$') {
        $name  = $matches[1]
        $value = $matches[2].Trim().Trim('"').Trim("'")
        Set-Item -Path "env:$name" -Value $value
        $loaded++
        # Mask secrets in the confirmation output.
        $display = if ($value.Length -gt 12) { $value.Substring(0, 8) + '...' } else { $value }
        Write-Host "  $name = $display" -ForegroundColor DarkGray
    }
}

Write-Host "Loaded $loaded variables from .env" -ForegroundColor Green
