param([Parameter(Mandatory=$true)][string]$Name)
$ErrorActionPreference='Stop'
if($Name -notmatch '^Claude-Portable(-[A-Za-z0-9-]+)?$'){throw 'Invalid instance name'}
$project=Split-Path $PSScriptRoot -Parent
$manifest=Join-Path $project ('instances\'+$Name+'.json')
if(-not(Test-Path -LiteralPath $manifest)){throw 'Install the environment first'}
& wsl.exe -d $Name -u root --exec python3 -I /opt/claude-portable/initialize_flclash.py --user-accepted-disclaimer
if($LASTEXITCODE){throw 'Initialization failed or an existing configured instance was preserved'}
