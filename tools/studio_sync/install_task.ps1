# Runs tools/studio_sync/sync.py every 15 minutes in the background (no window), so Ignaris Digital follows Ignaris Card Studio.
# Run once from this copy of the client:  powershell -ExecutionPolicy Bypass -File tools\studio_sync\install_task.ps1
# Remove:  schtasks /Delete /TN "Ignaris Digital - Card Studio sync" /F
$name = 'Ignaris Digital - Card Studio sync'
$sync = Join-Path $PSScriptRoot 'sync.py'
$pyw = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\pythonw3.12.exe'
if (-not (Test-Path $pyw)) { $pyw = (Get-Command pythonw.exe -ErrorAction Stop).Source }
$action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$sync`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Description 'Keeps Ignaris Digital in step with Ignaris Card Studio: redraws changed cards, copies card data and programmed effects, pushes to GitHub.' -Force | Out-Null
"Scheduled '$name' every 15 minutes: $pyw $sync"
