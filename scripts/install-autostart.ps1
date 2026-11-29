# Start the Job Agent worker automatically when you log in to Windows.
#   powershell -ExecutionPolicy Bypass -File scripts\install-autostart.ps1
# Remove it with:  Unregister-ScheduledTask -TaskName JobAgentWorker -Confirm:$false
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$uv = (Get-Command uv).Source

$action   = New-ScheduledTaskAction -Execute $uv -Argument "run jobagent worker" -WorkingDirectory $repo
$trigger  = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Seconds 0)

Register-ScheduledTask -TaskName "JobAgentWorker" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Job Agent laptop worker (see $repo\README.md)" -Force | Out-Null
Write-Host "Installed. The worker starts at your next login. Start it now with:"
Write-Host "  Start-ScheduledTask -TaskName JobAgentWorker"
Write-Host "Logs: $repo\logs\worker.log"
