# Register the Pixelz game server as a Windows scheduled task "PixelzServer".
#   powershell -ExecutionPolicy Bypass -File tools\install_server_task.ps1          # start at user logon (no admin)
#   powershell -ExecutionPolicy Bypass -File tools\install_server_task.ps1 -AtBoot  # start at boot as SYSTEM (admin)
#   powershell -ExecutionPolicy Bypass -File tools\install_server_task.ps1 -Remove
param([switch]$AtBoot, [switch]$Remove, [switch]$NoStart)
$ErrorActionPreference = 'Stop'
$name   = 'PixelzServer'
$runner = Join-Path $PSScriptRoot 'server_service.cmd'

if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
}
if ($Remove) { "Removed task $name"; return }

$action = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "--headless cmd.exe /c `"$runner`"" `
    -WorkingDirectory (Split-Path -Parent $PSScriptRoot)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew -StartWhenAvailable

if ($AtBoot) {
    $trigger   = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
} else {
    $user      = "$env:USERDOMAIN\$env:USERNAME"
    $trigger   = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
}
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description 'Pixelz: Fury Survivor local game server (server/run.py)' | Out-Null
"Registered task $name ($(if ($AtBoot) {'at boot, SYSTEM'} else {'at logon'}))"
if (-not $NoStart) { Start-ScheduledTask -TaskName $name; "Started $name" }
