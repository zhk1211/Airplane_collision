param([Parameter(Mandatory=$true)] [ValidatePattern('^[a-z][a-z0-9_]{0,20}$')] [string] $Label)
$ErrorActionPreference='Stop'
$root='C:\workspace\Airplane_collision'
$dir=Join-Path $root "Apron17_Rivet7\$Label"
if ((Get-Location).Path -ne $dir) {throw 'Working directory does not match'}
$exe=Join-Path $root '.venv\Scripts\pythonw.exe'
$name="Apron17_R7_$Label"
$manifest=Get-Content -Raw manifest.json | ConvertFrom-Json
if ($manifest.policy.version -ne 'R7.4' -or $manifest.tag -ne $Label -or (-not $manifest.policy.hidden)) {throw 'Wrong task policy'}
if ($manifest.policy.max_temp -ne 82 -or $manifest.width -ne 1920 -or $manifest.samples -ne 24 -or $manifest.fps -ne 30 -or $manifest.policy.output.device -ne 'OPTIX' -or $manifest.policy.output.denoiser -ne 'OPTIX') {throw 'Wrong film profile'}
if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {throw 'Task already exists'}
$action=New-ScheduledTaskAction -Execute $exe -WorkingDirectory $dir -Argument 'job.py'
$settings=New-ScheduledTaskSettingsSet -Hidden -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -MultipleInstances IgnoreNew
# No trigger or recurrence. Require an explicit run following a fresh GPU probe.
Register-ScheduledTask -TaskName $name -Action $action -Settings $settings -Description "Apron17 R7: $Label"
