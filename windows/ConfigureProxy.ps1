param(
 [Parameter(Mandatory=$true)][string]$Name,
 [Parameter(ValueFromPipeline=$true)][string]$InputJson
)
$ErrorActionPreference='Stop'
if($Name -notmatch '^Claude-Portable(-[A-Za-z0-9-]+)?$'){throw 'Invalid instance name'}
# Input is supplied by the password form, proxy_line, or YAML picker over stdin or pipeline, never in process arguments.
if(-not $InputJson){$InputJson=[Console]::In.ReadToEnd()}
try {
 $value=$InputJson|ConvertFrom-Json
 if(-not $value.fixed_proxy -and -not $value.yaml_content -and -not $value.proxy_line){throw 'Missing proxy configuration'}
 if($value.yaml_content -or $value.proxy_line -or $value.overwrite){
  & wsl.exe -d $Name -u root --exec python3 -I /opt/claude-portable/entry.py stop 2>$null | Out-Null
 }
 $InputJson | & wsl.exe -d $Name -u runner --exec python3 -I /opt/claude-portable/configure_proxy.py
 if($LASTEXITCODE){throw 'Proxy configuration failed; secrets were not printed'}
} finally {$InputJson=$null;$value=$null}
