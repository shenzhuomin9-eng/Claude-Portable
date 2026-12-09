param(
 [ValidateSet('deploy','update-proxy','export-clash-yaml','install','status','doctor','detect','configure','import-yaml','proxy-ui','start','stop','web','web-config','web-status','web-stop','web-token','export-config','uninstall')][string]$Command='status',
 [string]$Name='Claude-Portable-Test',
 [string]$InstallDirectory,
 [string]$Image,
 [string]$Sha256,
 [string]$ExpectedExit,
 [string]$Timezone,
 [string]$LocationJson,
 [string]$YamlPath,
 [string]$ProxyLine,
 [string]$ProxyFile,
 [ValidateSet('friend')][string]$Edition='friend',
 [string]$WorkspaceDirectory,
 [string]$PublicOrigin,
 [string]$WebBindHost='127.0.0.1',
 [switch]$RotateToken,
 [switch]$Web,
 [switch]$BackendMode,
 [string]$LogFile,
 [switch]$Background,
 [switch]$DeleteData
)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'InstanceSafety.ps1')
# Only the open-source no-key edition is supported.
if($Name -notmatch '^Claude-Portable(-[A-Za-z0-9-]+)?$'){throw 'Invalid managed instance name'}
$Project=Split-Path $PSScriptRoot -Parent
$InstanceRoot=Join-Path $Project 'instances'
$ManifestPath=Join-Path $InstanceRoot ($Name+'.json')

function Log([string]$Message){
 Write-Output $Message
 if($LogFile){
  try{
   $ts=Get-Date -Format 'HH:mm:ss'
   Add-Content -LiteralPath $LogFile -Value "[$ts] $Message" -Encoding UTF8
  }catch{}
 }
}

function GetRegistrations {
 $registry='HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
 if(Test-Path -LiteralPath $registry){
  foreach($key in Get-ChildItem -LiteralPath $registry -ErrorAction Stop){
   $entry=Get-ItemProperty -LiteralPath $key.PSPath -ErrorAction Stop
   if($entry.DistributionName){$entry}
  }
 }
}
function Registered {
 GetRegistrations | Select-Object -ExpandProperty DistributionName
}
function FreeDisplayPort {
 $reserved=@(Get-ChildItem -LiteralPath $InstanceRoot -Filter '*.json' -ErrorAction SilentlyContinue|ForEach-Object {try{$v=Get-Content -Raw -LiteralPath $_.FullName|ConvertFrom-Json;if($v.schema -eq 1 -and $v.name -ne $Name){[int]$v.port}}catch{}})
 $listeners=@([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()|ForEach-Object {$_.Port})
 foreach($candidate in 18775..19775){if($candidate -notin $reserved -and $candidate -notin $listeners){return $candidate}}
 throw 'No free dedicated display port'
}
function AssertUniquePort($Value){
 if([int]$Value.port -lt 18775 -or [int]$Value.port -gt 19775){throw 'Invalid display port in instance manifest'}
 foreach($file in Get-ChildItem -LiteralPath $InstanceRoot -Filter '*.json' -ErrorAction SilentlyContinue){
  try{$other=Get-Content -Raw -LiteralPath $file.FullName|ConvertFrom-Json}catch{throw 'Unreadable instance manifest; refusing port allocation'}
  if($other.schema -eq 1 -and $other.name -ne $Name -and [int]$other.port -eq [int]$Value.port){throw 'Display port is already assigned to another instance'}
 }
}
function Linux([string[]]$Arguments){ & wsl.exe -d $Name -u root --exec @Arguments; if($LASTEXITCODE){throw "Linux operation failed ($LASTEXITCODE)"} }
function Manifest {
 if(-not(Test-Path -LiteralPath $ManifestPath)){throw 'Instance not installed'}
 $value=Get-Content -Raw -LiteralPath $ManifestPath|ConvertFrom-Json
 if($value.schema -ne 1 -or $value.name -ne $Name){throw 'Invalid instance manifest'}
 AssertUniquePort $value
 return $value
}
function OwnedProcess([string]$Record,[string]$Executable){
 if(-not(Test-Path -LiteralPath $Record)){return $null}
 try{
  $r=Get-Content -Raw -LiteralPath $Record|ConvertFrom-Json
  $p=Get-Process -Id $r.pid -ErrorAction Stop
  if($p.Path -ne $Executable -or $p.StartTime.ToUniversalTime().Ticks.ToString() -ne $r.startTicks){return $null}
  return $p
 }catch{return $null}
}
function RecordProcess($Process,[string]$Record){
 @{pid=$Process.Id;startTicks=$Process.StartTime.ToUniversalTime().Ticks.ToString()}|ConvertTo-Json|Set-Content -LiteralPath $Record -Encoding UTF8
}
function GetPinnedArtifact($Component){
 if($Component.file -notmatch '^[A-Za-z0-9._+-]+$' -or $Component.sha256 -notmatch '^[a-fA-F0-9]{64}$' -or -not $Component.url){throw 'Invalid pinned artifact metadata'}
 $uri=$null
 if(-not [Uri]::TryCreate([string]$Component.url,[UriKind]::Absolute,[ref]$uri) -or $uri.Scheme -ne 'https'){throw 'Artifact URL must use HTTPS'}
 if($uri.Host -notin @('releases.ubuntu.com','github.com')){throw 'Artifact host is not allowlisted'}
 $artifact=Join-Path (Join-Path $Project 'artifacts') $Component.file
 if(Test-Path -LiteralPath $artifact){
  if((Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash -ne $Component.sha256){throw 'Bundled artifact checksum mismatch'}
  return $artifact
 }
 $cache=Join-Path $env:LOCALAPPDATA 'ClaudePortable\Cache'
 New-Item -ItemType Directory -Force -Path $cache|Out-Null
 $artifact=Join-Path $cache ($Component.file+'.'+$Component.sha256.ToLowerInvariant())
 if(Test-Path -LiteralPath $artifact){
  if((Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash -ne $Component.sha256){throw 'Cached artifact checksum mismatch; preserved'}
  return $artifact
 }
 $temporary=Join-Path $cache ([guid]::NewGuid().ToString('N')+'.download')
 try{
  Invoke-WebRequest -Uri $uri.AbsoluteUri -OutFile $temporary -TimeoutSec 180 -UseBasicParsing -ErrorAction Stop
  if((Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash -ne $Component.sha256){throw 'Downloaded artifact checksum mismatch'}
  Move-Item -LiteralPath $temporary -Destination $artifact -ErrorAction Stop
  return $artifact
 }catch{
  if(Test-Path -LiteralPath $temporary){Remove-Item -LiteralPath $temporary -Force -ErrorAction SilentlyContinue}
  throw 'Pinned artifact download or checksum validation failed; no package was installed'
 }
}
function ConfigureDisplayBrowser([string]$ProfileDir){
 $default=Join-Path $ProfileDir 'Default'
 New-Item -ItemType Directory -Path $default -Force | Out-Null
 $path=Join-Path $default 'Preferences'
 $preferences=if(Test-Path -LiteralPath $path){
  Get-Content -Raw -LiteralPath $path -Encoding UTF8 | ConvertFrom-Json
 }else{[pscustomobject]@{}}
 if(-not $preferences.edge){$preferences | Add-Member -Force NoteProperty edge ([pscustomobject]@{})}
 $preferences.edge | Add-Member -Force NoteProperty compose_inline_enabled $false
 $preferences.edge | Add-Member -Force NoteProperty compose_inline_show_writing_hints $false
 $temporary=$path+'.cp-new'
 $json=$preferences | ConvertTo-Json -Depth 100 -Compress
 [IO.File]::WriteAllText($temporary,$json,(New-Object Text.UTF8Encoding($false)))
 Move-Item -LiteralPath $temporary -Destination $path -Force
}
function DedicatedEdgeWindow([string]$ProfileDir){
 if(-not $ProfileDir){return $null}
 $full=[IO.Path]::GetFullPath($ProfileDir)
 foreach($candidate in @(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" -ErrorAction SilentlyContinue)){
  if(-not $candidate.CommandLine -or $candidate.CommandLine.IndexOf($full,[StringComparison]::OrdinalIgnoreCase) -lt 0){continue}
  if($candidate.CommandLine.IndexOf('--disable-translate',[StringComparison]::OrdinalIgnoreCase) -lt 0){
   try{Stop-Process -Id $candidate.ProcessId -Force -ErrorAction SilentlyContinue}catch{}
   continue
  }
  try{$p=Get-Process -Id $candidate.ProcessId -ErrorAction Stop;if($p.MainWindowHandle -ne 0){return $p}}catch{}
 }
 return $null
}

function CloseDedicatedEdgeWindow {
 $edgeProfile=Join-Path $env:LOCALAPPDATA ('ClaudePortable\profiles\'+$Name+'-edge')
 $edgeWin=DedicatedEdgeWindow $edgeProfile
 if($edgeWin){
  try{
   $null=$edgeWin.CloseMainWindow()
   Start-Sleep -Milliseconds 500
   if(-not $edgeWin.HasExited){Stop-Process -Id $edgeWin.Id -Force -ErrorAction SilentlyContinue}
  }catch{}
 }
}
function WebConfigPath { Join-Path $InstanceRoot ($Name+'-web.json') }
function ReadWebConfig {
 $path=Join-Path $InstanceRoot ($Name+'-web.json')
 if(-not(Test-Path -LiteralPath $path)){return $null}
 $value=Get-Content -Raw -LiteralPath $path -Encoding UTF8|ConvertFrom-Json
 if($value.schema -ne 1 -or $value.name -ne $Name){throw '远程访问配置无效。'}
 return $value
}
function NewWebToken {
 $bytes=New-Object byte[] 32
 $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
 try{$rng.GetBytes($bytes)}finally{$rng.Dispose()}
 return (($bytes|ForEach-Object {$_.ToString('x2')}) -join '')
}
function SetEdition([string]$Value){
 $json=@{schema=1;edition=$Value}|ConvertTo-Json -Compress
 $payload=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($json))
 $py='import base64,pathlib,sys;p=pathlib.Path("/var/lib/claude-portable/edition.json");p.write_text(base64.b64decode(sys.argv[1]).decode("utf-8"));p.chmod(0o644)'
 $pyB64=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($py))
 & wsl.exe -d $Name -u root --exec python3 -I -c "import base64;exec(base64.b64decode('$pyB64'))" $payload
 if($LASTEXITCODE){throw 'Failed to write edition marker'}
}
function AssertPublicOrigin([string]$Value){
 $uri=$null
 if(-not [Uri]::TryCreate($Value,[UriKind]::Absolute,[ref]$uri) -or $uri.Scheme -notin @('http','https') -or $uri.UserInfo -or $uri.Query -or $uri.Fragment -or $uri.AbsolutePath -ne '/'){
  throw '远程访问地址必须是无路径、无参数的 http(s) 地址。'
 }
 if($uri.Scheme -ne 'https' -and $uri.Host -notin @('127.0.0.1','localhost')){
  throw '远程访问地址必须使用 HTTPS。'
 }
 return $uri.AbsoluteUri.TrimEnd('/')
}
function WriteWebConfig([string]$Origin,[switch]$Rotate){
 $path=Join-Path $InstanceRoot ($Name+'-web.json')
 $existing=$null
 if(Test-Path -LiteralPath $path){$existing=ReadWebConfig}
 $token=if($existing -and -not $Rotate -and $existing.accessToken -and ([string]$existing.accessToken).Length -ge 16){[string]$existing.accessToken}else{NewWebToken}
 $localBootstrap=if($existing -and $existing.localBootstrap -and ([string]$existing.localBootstrap).Length -ge 16){[string]$existing.localBootstrap}else{NewWebToken}
 $sessionKey=if($existing -and -not $Rotate -and $existing.sessionKey -and ([string]$existing.sessionKey).Length -eq 64){[string]$existing.sessionKey}else{NewWebToken}
 $bind=if($WebBindHost -and $WebBindHost -ne '127.0.0.1'){[string]$WebBindHost}elseif($existing -and $existing.bindHost){[string]$existing.bindHost}else{'127.0.0.1'}
 $cfg=[ordered]@{schema=1;name=$Name;bindHost=$bind;publicOrigin=$Origin;accessToken=$token;localBootstrap=$localBootstrap;sessionKey=$sessionKey;trustProxy=$true;mode='remote';updatedAt=(Get-Date).ToUniversalTime().ToString('o')}
 $cfg|ConvertTo-Json|Set-Content -LiteralPath $path -Encoding UTF8
 return $cfg
}
function TestDisplayPort([int]$Port){
 $tcp=New-Object Net.Sockets.TcpClient
 try{$tcp.Connect('127.0.0.1',$Port);return $true}catch{return $false}finally{$tcp.Dispose()}
}
function StopHostBridge {
 $node=Join-Path $Project 'runtime/node.exe'
 $hostRecord=Join-Path $InstanceRoot ($Name+'-host.json')
 $hp=OwnedProcess $hostRecord $node
 if($hp){try{Stop-Process -Id $hp.Id -Force -ErrorAction SilentlyContinue}catch{}}
 if(Test-Path -LiteralPath $hostRecord){Remove-Item -LiteralPath $hostRecord -Force -ErrorAction SilentlyContinue}
 Start-Sleep -Milliseconds 300
}
function StartHostBridge([string]$ConfigPath){
 $node=Join-Path $Project 'runtime/node.exe'
 if((Get-FileHash -LiteralPath $node -Algorithm SHA256).Hash -ne 'B3094D0B49F9AD602262A9921551737BB97637C05DD357A06AE98188D7290AA3'){throw 'Bundled runtime checksum mismatch'}
 $arguments=@((QuoteNativeArgument (Join-Path $Project 'display/local_server.js')),(QuoteNativeArgument $ManifestPath))
 if($ConfigPath){$arguments+=QuoteNativeArgument $ConfigPath}
 $hostRecord=Join-Path $InstanceRoot ($Name+'-host.json')
 $hostProcess=Start-Process -FilePath $node -ArgumentList $arguments -WindowStyle Hidden -PassThru
 RecordProcess $hostProcess $hostRecord
 Start-Sleep -Seconds 1
 if($hostProcess.HasExited){throw '显示服务启动失败。'}
 return $hostProcess
}

function DeployRuntime {
 $bundle=@{}
 $linuxDir = Join-Path $Project 'linux'
 if (-not (Test-Path -LiteralPath $linuxDir)) { return }
 Get-ChildItem -LiteralPath $linuxDir -File | Where-Object {$_.Extension -in @('.py','.sh')} | ForEach-Object {$bundle[$_.Name]=[Convert]::ToBase64String([IO.File]::ReadAllBytes($_.FullName))}
 $deployPy=@'
import json,sys,pathlib,base64,re
p=pathlib.Path("/opt/claude-portable");p.mkdir(mode=493,exist_ok=True)
items=json.load(sys.stdin)
for n,b in items.items():
 assert re.fullmatch("[a-z_-]+[.](py|sh)",n)
 f=p/n;f.write_bytes(base64.b64decode(b));f.chmod(493)
print("runtime_source_deployed")
'@
 $deployB64=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($deployPy.Replace("`r`n","`n")))
 $bundle | ConvertTo-Json -Compress | & wsl.exe -d $Name -u root --exec python3 -I -c "import base64;exec(base64.b64decode('$deployB64'))"
 if($LASTEXITCODE){throw 'Runtime deployment failed'}
 $lock=Get-Content -Raw -LiteralPath (Join-Path $Project 'components.lock.json')|ConvertFrom-Json
 $probe=Join-Path (Join-Path $Project 'windows') $lock.interopProbe.file
 if(-not(Test-Path -LiteralPath $probe) -or (Get-FileHash -LiteralPath $probe -Algorithm SHA256).Hash -ne $lock.interopProbe.sha256){throw 'Interop probe checksum mismatch'}
 $probePy='import pathlib,sys,base64,hashlib;d=base64.b64decode(sys.stdin.buffer.read());assert hashlib.sha256(d).hexdigest()==sys.argv[1].lower();p=pathlib.Path("/opt/claude-portable/interop-probe.exe");p.write_bytes(d);p.chmod(493);print("sandbox_probe_deployed")'
 $probeB64=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($probePy))
 [Convert]::ToBase64String([IO.File]::ReadAllBytes($probe)) | & wsl.exe -d $Name -u root --exec python3 -I -c "import base64;exec(base64.b64decode('$probeB64'))" $lock.interopProbe.sha256
 if($LASTEXITCODE){throw 'Sandbox probe deployment failed'}
}
function SendFileToWsl([string]$Source,[string]$Remote){
 $psi=New-Object System.Diagnostics.ProcessStartInfo
 $psi.FileName=Join-Path $env:SystemRoot 'System32/wsl.exe'
 $psi.Arguments='-d '+$Name+' -u root --exec dd of='+$Remote+' bs=4M status=none'
 $psi.UseShellExecute=$false
 $psi.RedirectStandardInput=$true
 $psi.RedirectStandardOutput=$true
 $psi.RedirectStandardError=$true
 $process=[System.Diagnostics.Process]::Start($psi)
 $stream=[IO.File]::OpenRead($Source)
 try{
  $buffer=New-Object byte[] 4194304
  while(($read=$stream.Read($buffer,0,$buffer.Length)) -gt 0){
   $process.StandardInput.BaseStream.Write($buffer,0,$read)
  }
  $process.StandardInput.BaseStream.Flush()
 }finally{
  $stream.Close()
  $process.StandardInput.Close()
 }
 $process.WaitForExit()
 if($process.ExitCode){throw ('内置组件传输失败：'+$process.StandardError.ReadToEnd())}
}
function InstallBundledClaude {
 $lock=Get-Content -Raw -LiteralPath (Join-Path $Project 'components.lock.json')|ConvertFrom-Json
 $meta=$lock.claudeDesktop
 if(-not $meta -or -not $meta.file -or -not $meta.version){throw '内置 Claude 组件元数据缺失，安装中止。'}
 if(([string]$meta.file) -notmatch '^[A-Za-z0-9._+-]+$'){throw '内置 Claude 组件文件名无效，安装中止。'}
 if(([string]$meta.sha256) -notmatch '^[a-fA-F0-9]{64}$'){throw '内置 Claude 组件校验值无效，安装中止。'}
 $source=Join-Path (Join-Path $Project 'artifacts') ([string]$meta.file)
 if(-not(Test-Path -LiteralPath $source -PathType Leaf)){throw '内置 Claude 组件文件缺失，安装中止。'}
 $expected=([string]$meta.sha256).ToLower()
 $actual=(Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLower()
 if($actual -ne $expected){throw '内置 Claude 组件校验失败'}
 Linux @('bash','/opt/claude-portable/disable-auto-upgrades.sh')
 Linux @('bash','/opt/claude-portable/ensure-browser-tools.sh')
 $remote='/var/lib/claude-portable/claude-desktop.deb'
 SendFileToWsl $source $remote
 $sumLine=((& wsl.exe -d $Name -u root --exec sha256sum $remote) -join ' ').Trim()
 $inside=($sumLine -split '\s+')[0].ToLower()
 if($LASTEXITCODE -or $inside -ne $expected){throw '内置 Claude 组件传输校验失败'}
 $version=[string]$meta.version
 Log ('[5/7] 正在安装内置 Claude 桌面组件 '+$version+'...')
 Linux @('python3','-I','/opt/claude-portable/update_app.py','--target',$version)
 Log '[5/7] Claude 桌面组件已更新到内置版本。'
}
function InstallFlClash {
 $lock=Get-Content -Raw -LiteralPath (Join-Path $Project 'components.lock.json')|ConvertFrom-Json
 $package=GetPinnedArtifact $lock.flclash
 $flPy='import pathlib,sys,base64,hashlib;d=base64.b64decode(sys.stdin.buffer.read());assert hashlib.sha256(d).hexdigest()=="c6ca37446db92b57309d1c709fba6209f2c679b6d33cfc748f73b8eb1a59a6e8";pathlib.Path("/var/tmp/claude-portable-flclash.deb").write_bytes(d)'
 $flB64=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($flPy))
 [Convert]::ToBase64String([IO.File]::ReadAllBytes($package)) | & wsl.exe -d $Name -u root --exec python3 -I -c "import base64;exec(base64.b64decode('$flB64'))"
 if($LASTEXITCODE){throw 'FlClash transfer failed'}
 Linux @('env','DEBIAN_FRONTEND=noninteractive','apt-get','install','-y','--no-install-recommends','/var/tmp/claude-portable-flclash.deb')
}
function StopHostProcesses {
 $wsl=Join-Path $env:SystemRoot 'System32/wsl.exe'
 $node=Join-Path $Project 'runtime/node.exe'
 $anchorRecord=Join-Path $InstanceRoot ($Name+'-anchor.json')
 $hostRecord=Join-Path $InstanceRoot ($Name+'-host.json')
 $edgeProfile=Join-Path $env:LOCALAPPDATA ('ClaudePortable\profiles\'+$Name+'-edge')
 $edgeWin=DedicatedEdgeWindow $edgeProfile
 if($edgeWin){try{$null=$edgeWin.CloseMainWindow();Start-Sleep -Milliseconds 500;if(-not $edgeWin.HasExited){Stop-Process -Id $edgeWin.Id -Force -ErrorAction SilentlyContinue}}catch{}}
 $hp=OwnedProcess $hostRecord $node
 if($hp){try{Stop-Process -Id $hp.Id -Force -ErrorAction SilentlyContinue}catch{}}
 if(Test-Path -LiteralPath $hostRecord){Remove-Item -LiteralPath $hostRecord -Force -ErrorAction SilentlyContinue}
 $ap=OwnedProcess $anchorRecord $wsl
 if($ap){try{Stop-Process -Id $ap.Id -Force -ErrorAction SilentlyContinue}catch{}}
 if(Test-Path -LiteralPath $anchorRecord){Remove-Item -LiteralPath $anchorRecord -Force -ErrorAction SilentlyContinue}
}

switch($Command){
 'export-clash-yaml' {
  $rawProxy=''
  if($ProxyFile -and (Test-Path -LiteralPath $ProxyFile)){
   $rawProxy=[IO.File]::ReadAllText($ProxyFile,[Text.Encoding]::UTF8).Trim()
  }elseif($ProxyLine){
   $rawProxy=$ProxyLine.Trim()
  }else{
   throw 'Supply -ProxyLine (IP:Port:User:Pass) or -ProxyFile (.txt)'
  }
  $firstLine=@($rawProxy -split "`r?`n" | Where-Object {$_.Trim() -and -not $_.Trim().StartsWith('#')})[0].Trim()
  $parts=$firstLine -split ':'
  if($parts.Count -eq 4){
   $srv=$parts[0];$prt=[int]$parts[1];$usr=$parts[2];$pwd=$parts[3];$proto='http';$tls='false'
  }elseif($parts.Count -eq 5 -and $parts[0] -match '^(http|https|socks5)$'){
   $proto=if($parts[0] -eq 'socks5'){'socks5'}else{'http'}
   $tls=if($parts[0] -eq 'https'){'true'}else{'false'}
   $srv=$parts[1];$prt=[int]$parts[2];$usr=$parts[3];$pwd=$parts[4]
  }else{
   throw 'Proxy line must be IP:Port:Username:Password'
  }
  $yamlOut=@"
# 通用 Clash / FlClash / Mihomo / Stash 静态 IP 配置文件（手机与电脑通用）
mixed-port: 7890
allow-lan: false
bind-address: 127.0.0.1
mode: rule
log-level: warning
ipv6: false
unified-delay: true
tcp-concurrent: true

profile:
  store-selected: true

dns:
  enable: true
  ipv6: false
  enhanced-mode: fake-ip
  fake-ip-range: 198.18.0.1/16
  default-nameserver:
    - 223.5.5.5
    - 1.1.1.1
  nameserver:
    - https://cloudflare-dns.com/dns-query
    - https://dns.google/dns-query

proxies:
  - name: IPRoyal-US
    type: $proto
    server: $srv
    port: $prt
    username: "$usr"
    password: "$pwd"
    tls: $tls
    udp: false

proxy-groups:
  - name: US-Fixed
    type: select
    proxies:
      - IPRoyal-US

rules:
  - GEOIP,PRIVATE,DIRECT,no-resolve
  - MATCH,US-Fixed
"@
  if(-not $YamlPath){$YamlPath=Join-Path $Project ("IPRoyal-US-$srv.yaml")}
  [IO.File]::WriteAllText($YamlPath, $yamlOut.Replace("`r`n","`n"), (New-Object Text.UTF8Encoding($false)))
  Write-Output ("Exported mobile/universal Clash YAML to: " + $YamlPath)
 }
 'update-proxy' {
  $m=Manifest
  $rawProxy=''
  $isYaml=$false
  if($ProxyFile){
   if(-not(Test-Path -LiteralPath $ProxyFile)){throw "Proxy file not found: $ProxyFile"}
   $rawProxy=[IO.File]::ReadAllText($ProxyFile,[Text.Encoding]::UTF8).Trim()
   if($ProxyFile -match '\.(yaml|yml)$'){$isYaml=$true}
  }elseif($ProxyLine){
   $rawProxy=$ProxyLine.Trim()
  }else{
   throw 'Supply -ProxyFile (txt/yaml) or -ProxyLine (IP:Port:User:Pass)'
  }
  Log '[1/3] Updating FlClash static IP profile...'
  Linux @('python3','-I','/opt/claude-portable/network.py','ensure')
  Linux @('python3','-I','/opt/claude-portable/entry.py','stop')
  if($isYaml){
   $payload=@{yaml_content=$rawProxy;overwrite=$true;label='Updated-YAML'}|ConvertTo-Json -Depth 10 -Compress
  }else{
   $payload=@{proxy_line=$rawProxy;overwrite=$true;label='Updated-Static-IP'}|ConvertTo-Json -Depth 10 -Compress
  }
  $rawProxy=$null
  $payload | & (Join-Path $PSScriptRoot 'ConfigureProxy.ps1') -Name $Name
  $payload=$null

  Log '[2/3] 正在连接新节点并同步出口参数...'
  $wsl=Join-Path $env:SystemRoot 'System32/wsl.exe'
  $anchorRecord=Join-Path $InstanceRoot ($Name+'-anchor.json')
  if(-not(OwnedProcess $anchorRecord $wsl)){
   $anchor=Start-Process -FilePath $wsl -WorkingDirectory $env:SystemRoot -ArgumentList @('-d',$Name,'-u','runner','--exec','/usr/bin/sleep','infinity') -WindowStyle Hidden -PassThru
   RecordProcess $anchor $anchorRecord
  }
  Linux @('python3','-I','/opt/claude-portable/entry.py','prepare')
  & wsl.exe -d $Name -u root --exec python3 -I /opt/claude-portable/wait_proxy.py
  if($LASTEXITCODE){throw 'New proxy failed to start or is unreachable'}
  $detectRaw=(& wsl.exe -d $Name -u root --exec python3 -I /opt/claude-portable/detect_environment.py) -join "`n"
  if($LASTEXITCODE){throw 'New static IP is unreachable or expired (detect failed)'}
  $detected=$detectRaw|ConvertFrom-Json
  $detExit=[string]$detected.observed_exit
  $detZone=[string]$detected.timezone
  Write-Output ("New Fixed Exit Verified: $detExit | Timezone: $detZone")
  & $PSCommandPath -Command configure -Name $Name -ExpectedExit $detExit -Timezone $detZone -LocationJson ($detected.location|ConvertTo-Json -Compress)
  DeployRuntime

  Write-Output '[3/3] Restarting Claude session with new proxy...'
  if($BackendMode){& $PSCommandPath -Command start -BackendMode -Name $Name}
  elseif($Web){& $PSCommandPath -Command web -Name $Name}
  else{& $PSCommandPath -Command start -Name $Name}
  Write-Output '{"proxy_updated":true,"exit":$detExit,"timezone":$detZone}'
 }
 'deploy' {
  $rawProxy=''
  $isYaml=$false
  if($ProxyFile){
   if(-not(Test-Path -LiteralPath $ProxyFile)){throw "Proxy file not found: $ProxyFile"}
   $rawProxy=[IO.File]::ReadAllText($ProxyFile,[Text.Encoding]::UTF8).Trim()
   if($ProxyFile -match '\.(yaml|yml)$'){$isYaml=$true}
  }elseif($ProxyLine){
   $rawProxy=$ProxyLine.Trim()
  }else{
   throw 'Supply -ProxyFile (txt/yaml) or -ProxyLine (IP:Port:User:Pass)'
  }

  Log '[1/7] 正在初始化系统运行环境...'
  $accelImage=Join-Path (Join-Path $Project 'artifacts') 'claude-portable-base.wsl'
  $registration=GetRegistrations | Where-Object DistributionName -eq $Name
  $prior=$null
  if($registration){
   $prior=Manifest
   $registeredPath=([string]$registration.BasePath -replace '^\\\\\?\\','').TrimEnd('\')
   if(-not $prior.directory -or [IO.Path]::GetFullPath($prior.directory).TrimEnd('\') -ne $registeredPath){
    throw '安装记录与当前运行环境路径不一致。'
   }
  }
  if(-not $InstallDirectory){
   $InstallDirectory=if($prior){[string]$prior.directory}else{Join-Path $InstanceRoot $Name}
  }
  if($InstallDirectory -match '^[A-Za-z]:\\?$'){$InstallDirectory=Join-Path $InstallDirectory $Name}
  $InstallDirectory=[IO.Path]::GetFullPath($InstallDirectory).TrimEnd('\')
  if($prior -and $InstallDirectory -ne $registeredPath){throw '此运行环境已安装在另一目录。'}
  $finalWs=if($WorkspaceDirectory){$WorkspaceDirectory}elseif($prior.workspacePath){$prior.workspacePath}else{Join-Path $InstallDirectory 'workspace'}
  $finalWs=AssertWorkspaceDirectory $finalWs $InstallDirectory
  if(-not $registration -and (Test-Path -LiteralPath $accelImage)){
   Log '[1/7] 正在解压并写入专用运行核心组件...'
   $vhdxPath=Join-Path $InstallDirectory 'ext4.vhdx'
   if(Test-Path -LiteralPath $vhdxPath){throw '目标目录存在未注册的运行磁盘，请选择新的安装目录。'}
   New-Item -ItemType Directory -Force -Path $InstanceRoot | Out-Null
   New-Item -ItemType Directory -Force -Path $InstallDirectory | Out-Null
   New-Item -ItemType Directory -Force -Path $finalWs | Out-Null
   $shaFile = $accelImage + '.sha256'
   if(-not(Test-Path -LiteralPath $shaFile -PathType Leaf)){throw '缺少运行镜像校验文件。'}
   $expectedHash=([IO.File]::ReadAllText($shaFile).Trim() -split '\s+')[0]
   if($expectedHash -notmatch '^[a-fA-F0-9]{64}$'){throw '运行镜像校验文件格式无效。'}
   Log '[1/7] 正在校验离线运行镜像...'
   $imgHash=(Get-FileHash -LiteralPath $accelImage -Algorithm SHA256).Hash.ToLowerInvariant()
   if($imgHash -ne $expectedHash.ToLowerInvariant()){throw '运行镜像已损坏，请重新获取完整安装包。'}
   $m=@{schema=1;name=$Name;directory=[IO.Path]::GetFullPath($InstallDirectory);workspacePath=$finalWs;imageSha256=$imgHash;stage='importing';port=(FreeDisplayPort);configured=$false;edition=$Edition}
   $m|ConvertTo-Json | Set-Content -LiteralPath $ManifestPath -Encoding UTF8
   $wslExe = Join-Path $env:SystemRoot 'System32\wsl.exe'
   $importArgs=@('--import',$Name,('"'+$InstallDirectory+'"'),('"'+$accelImage+'"'),'--version','2')
   $importProc=Start-Process -FilePath $wslExe -ArgumentList $importArgs -NoNewWindow -PassThru
   $null=$importProc.Handle
   $lastGrowth=[Diagnostics.Stopwatch]::StartNew()
   $lastBytes=0L
   $lastReportedMb = 0
   while(-not $importProc.WaitForExit(800)){
    if($lastGrowth.Elapsed.TotalMinutes -ge 2){
     try{$importProc.Kill()}catch{}
     $m.stage='import_failed'
     $m|ConvertTo-Json | Set-Content -LiteralPath $ManifestPath -Encoding UTF8
     throw '写入专用运行环境超过两分钟没有进展。'
    }
    if(Test-Path -LiteralPath $vhdxPath){
     try{
      $bytes = (Get-Item -LiteralPath $vhdxPath -ErrorAction SilentlyContinue).Length
      if($bytes -gt $lastBytes){$lastBytes=$bytes;$lastGrowth.Restart()}
      $mb = [math]::Round($bytes / 1MB)
      $gb = [math]::Round($bytes / 1GB, 2)
      $pct = [math]::Min(40, [math]::Max(5, [math]::Round(5 + ($mb / 3200) * 35)))
      if($mb -ge ($lastReportedMb + 180)){
       $lastReportedMb = $mb
       Log "[1/7] (进度 $pct%) 正在解压并写入磁盘：已写入 $gb GB / 3.2 GB ..."
      }
     }catch{}
    }
   }
   if($importProc.ExitCode -ne 0 -or (Registered) -notcontains $Name){
    $m.stage='import_failed'
    $m|ConvertTo-Json | Set-Content -LiteralPath $ManifestPath -Encoding UTF8
    throw '核心组件初始化写入失败。'
   }
   Log '[1/7] 核心组件写入与环境初始化成功。'
   $m.stage='components-base-installed'
   $m|ConvertTo-Json | Set-Content -LiteralPath $ManifestPath -Encoding UTF8
  }elseif(-not $registration){
   & $PSCommandPath -Command install -Name $Name -InstallDirectory $InstallDirectory -Edition $Edition
  }

  Log '[2/7] 正在准备安全运行环境...'
  DeployRuntime
  SetEdition 'friend'
  $editionManifest=Get-Content -Raw -LiteralPath $ManifestPath -Encoding UTF8|ConvertFrom-Json
  $editionManifest | Add-Member -Force NoteProperty edition 'friend'
  $editionManifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $ManifestPath -Encoding UTF8

  Log '[3/7] 正在配置专用网络出口通道与安全路由规则...'
  Linux @('python3','-I','/opt/claude-portable/network.py','ensure')
  Linux @('python3','-I','/opt/claude-portable/entry.py','stop')
  if($isYaml){
   $payload=@{yaml_content=$rawProxy;overwrite=$true;label='One-Click-YAML'}|ConvertTo-Json -Depth 10 -Compress
  }else{
   $payload=@{proxy_line=$rawProxy;overwrite=$true;label='One-Click-Static-IP'}|ConvertTo-Json -Depth 10 -Compress
  }
  $rawProxy=$null
  $payload | & (Join-Path $PSScriptRoot 'ConfigureProxy.ps1') -Name $Name
  $payload=$null

  Log '[4/7] 正在连接安全节点并自动同步环境参数...'
  $wsl=Join-Path $env:SystemRoot 'System32/wsl.exe'
  $anchorRecord=Join-Path $InstanceRoot ($Name+'-anchor.json')
  if(-not(OwnedProcess $anchorRecord $wsl)){
   $anchor=Start-Process -FilePath $wsl -WorkingDirectory $env:SystemRoot -ArgumentList @('-d',$Name,'-u','runner','--exec','/usr/bin/sleep','infinity') -WindowStyle Hidden -PassThru
   RecordProcess $anchor $anchorRecord
  }
  Linux @('python3','-I','/opt/claude-portable/entry.py','prepare')
  & wsl.exe -d $Name -u root --exec python3 -I /opt/claude-portable/wait_proxy.py
  if($LASTEXITCODE){throw '安全网络通道未能启动，请重试。'}
  $detectRaw=(& wsl.exe -d $Name -u root --exec python3 -I /opt/claude-portable/detect_environment.py) -join "`n"
  if($LASTEXITCODE){throw 'Failed to detect exit IP and timezone through proxy'}
  $detected=$detectRaw|ConvertFrom-Json
  $detExit=[string]$detected.observed_exit
  $detZone=[string]$detected.timezone
  Log ("[4/7] 参数同步成功：网络出口 = [$detExit] | 区域时区 = [$detZone]")
  & $PSCommandPath -Command configure -Name $Name -ExpectedExit $detExit -Timezone $detZone -LocationJson ($detected.location|ConvertTo-Json -Compress) -WorkspaceDirectory $finalWs
  DeployRuntime

  Log '[5/7] 正在校验桌面运行组件与安全策略...'
  & wsl.exe -d $Name -u root --exec test -x /usr/lib/claude-desktop/claude-desktop
  if($LASTEXITCODE){
   & (Join-Path $PSScriptRoot 'InstallApplications.ps1') -Name $Name
  }else{
   Log '[5/7] 桌面运行组件校验通过。'
  }
  InstallBundledClaude

  Log '[6/7] 正在执行 12 项系统完整性与安全基线检测...'
   $docOut = (& wsl.exe -d $Name -u root --exec python3 -I /opt/claude-portable/doctor.py) -join "
"
   if($LASTEXITCODE){ throw '安全基线检测未全部通过' }
   Log '[6/7] 安全检测全部通过：12/12 项符合安全规范。'

  Log '[7/7] 正在同步独立运行环境并生成桌面快捷方式...'
  & (Join-Path $PSScriptRoot 'RegisterInstance.ps1') -Name $Name
  $backendConfigPath=Join-Path $InstallDirectory ('app\instances\'+$Name+'-backend.json')
  $controlPort=$null
  if(Test-Path -LiteralPath $backendConfigPath){
   try{$controlPort=[int](Get-Content -Raw -LiteralPath $backendConfigPath -Encoding UTF8|ConvertFrom-Json).controlPort}catch{}
  }
  if($controlPort){
   for($attempt=0;$attempt -lt 180;$attempt++){
    try{
     $status=Invoke-RestMethod -Uri ('http://127.0.0.1:'+$controlPort+'/api/status') -TimeoutSec 3 -ErrorAction Stop
     if($status.appReady){break}
    }catch{}
    Start-Sleep -Milliseconds 500
   }
  }
  $installedManifest=Join-Path $InstallDirectory ('app\instances\'+$Name+'.json')
  foreach($recordPath in @($installedManifest,$ManifestPath)){
   $completed=Get-Content -Raw -LiteralPath $recordPath -Encoding UTF8 | ConvertFrom-Json
   $completed.stage='installed'
   $completed | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $recordPath -Encoding UTF8
  }
  Log '[完成] 部署成功！桌面已生成“Claude”和“Claude 控制台”快捷方式，当前安装包已可安全删除。'
 }
 'install' {
  if(-not $InstallDirectory){
   if(Test-Path -LiteralPath $ManifestPath){
    $prior=Get-Content -Raw -LiteralPath $ManifestPath|ConvertFrom-Json
    if($prior.schema -ne 1 -or $prior.name -ne $Name -or -not $prior.directory){throw 'Invalid existing install manifest; preserved'}
    $InstallDirectory=[string]$prior.directory
   }else{$InstallDirectory=Join-Path $InstanceRoot $Name}
  }
  $trusted=Get-Content -Raw -LiteralPath (Join-Path $Project 'components.lock.json')|ConvertFrom-Json
  $registered=(Registered) -contains $Name
  if(-not $Sha256){$Sha256=$trusted.ubuntu.sha256}
  if($Sha256 -notmatch '^[a-fA-F0-9]{64}$'){throw 'Trusted SHA256 required'}
  if(-not [Environment]::Is64BitOperatingSystem -or (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment').PROCESSOR_ARCHITECTURE -ne 'AMD64' -or [Environment]::OSVersion.Version.Build -lt 22000){throw 'Windows 11 x64 is required'}
  if($Sha256.ToLowerInvariant() -ne $trusted.ubuntu.sha256){throw 'Only the pinned official Ubuntu image is accepted'}
  if(-not $registered -and -not $Image){$Image=GetPinnedArtifact $trusted.ubuntu}
  $drive=Get-PSDrive -Name ([IO.Path]::GetPathRoot([IO.Path]::GetFullPath($InstallDirectory)).TrimEnd('\').TrimEnd(':'))
  if($drive.Free -lt 20GB){throw 'At least 20 GiB free space required'}
  if(-not $registered -and (Get-FileHash -LiteralPath $Image -Algorithm SHA256).Hash -ne $Sha256){throw 'Image checksum mismatch'}
  New-Item -ItemType Directory -Force -Path $InstanceRoot | Out-Null
  if($registered){
   if(-not (Test-Path -LiteralPath $ManifestPath)){throw 'Existing unmanaged distribution; refusing to adopt'}
   $m=Get-Content -Raw -LiteralPath $ManifestPath | ConvertFrom-Json
   if($m.schema -ne 1 -or $m.name -ne $Name -or [IO.Path]::GetFullPath($m.directory) -ne [IO.Path]::GetFullPath($InstallDirectory)){throw 'Existing managed instance identity does not match; preserved'}
  }else{
   if(Test-Path -LiteralPath $InstallDirectory){
    if(-not(Test-Path -LiteralPath $ManifestPath)){throw 'Installation directory exists; choose a new empty path'}
    $prior=Get-Content -Raw -LiteralPath $ManifestPath|ConvertFrom-Json
    $sameTarget=$prior.schema -eq 1 -and $prior.name -eq $Name -and
      [IO.Path]::GetFullPath($prior.directory) -eq [IO.Path]::GetFullPath($InstallDirectory) -and
      $prior.imageSha256 -eq $Sha256 -and $prior.stage -in @('importing','import_failed')
    if(-not $sameTarget){throw 'Installation directory exists and is not a resumable import; preserved'}
    $left=@(Get-ChildItem -LiteralPath $InstallDirectory -Force -ErrorAction Stop)
    if($left.Count){throw 'Interrupted import left files in place; data is preserved. Choose a new empty install directory to retry.'}
    Remove-Item -LiteralPath $InstallDirectory
   }
   $m=@{schema=1;name=$Name;directory=[IO.Path]::GetFullPath($InstallDirectory);imageSha256=$Sha256;stage='importing';port=(FreeDisplayPort);configured=$false;edition=$Edition}
   $m|ConvertTo-Json | Set-Content -LiteralPath $ManifestPath -Encoding UTF8
   & wsl.exe --import $Name $InstallDirectory $Image --version 2
   if($LASTEXITCODE){$m.stage='import_failed';$m|ConvertTo-Json|Set-Content -LiteralPath $ManifestPath -Encoding UTF8;throw 'WSL import failed; partial files were preserved'}
  }
   AssertUniquePort $m
  $script=[IO.File]::ReadAllText((Join-Path $Project 'linux\bootstrap.sh')).Replace("`r`n","`n")
  $encoded=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($script))
  $bootPy='import base64,subprocess,sys;sys.exit(subprocess.run(["bash"],input=base64.b64decode(sys.argv[1])).returncode)'
  $bootB64=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($bootPy))
  & wsl.exe -d $Name -u root --exec python3 -c "import base64;exec(base64.b64decode('$bootB64'))" $encoded
  if($LASTEXITCODE){throw 'Bootstrap incomplete; rerun install to resume'}
  $m.stage='bootstrapped'
  DeployRuntime
  InstallFlClash
  $m.stage='components-base-installed'
  $m|ConvertTo-Json | Set-Content -LiteralPath $ManifestPath -Encoding UTF8
 }
 'status' {
  $m=if(Test-Path -LiteralPath $ManifestPath){Manifest}
  $anchor=Join-Path $InstanceRoot ($Name+'-anchor.json')
  $wsl=Join-Path $env:SystemRoot 'System32\wsl.exe'
  [pscustomobject]@{
   name=$Name
   registered=((Registered) -contains $Name)
   backgroundActive=[bool](OwnedProcess $anchor $wsl)
   manifest=$m
  } | ConvertTo-Json -Depth 8
 }
  'doctor' {
  $m=Manifest
  DeployRuntime
  Log '[自检] 正在执行系统环境与安全基线完整性检测...'
  $docOut = (& wsl.exe -d $Name -u root --exec python3 -I /opt/claude-portable/doctor.py) -join "
"
  if($LASTEXITCODE){
   throw '环境完整性检测未通过'
  }
  Log '[自检] 检测通过：12/12 项系统基线与传输安全检测全部正常。'
 }
 'detect' {$m=Manifest; DeployRuntime; Linux @('python3','-I','/opt/claude-portable/entry.py','prepare'); Linux @('python3','-I','/opt/claude-portable/wait_proxy.py'); Linux @('python3','-I','/opt/claude-portable/detect_environment.py')}
 'import-yaml' {
  $null=Manifest
  DeployRuntime
  Linux @('python3','-I','/opt/claude-portable/network.py','ensure')
  if(-not $YamlPath -or -not (Test-Path -LiteralPath $YamlPath)){throw 'Valid -YamlPath required'}
  $rawYaml=[IO.File]::ReadAllText($YamlPath,[Text.Encoding]::UTF8)
  $label=[IO.Path]::GetFileNameWithoutExtension($YamlPath)
  $payload=@{yaml_content=$rawYaml;overwrite=$true;label=$label}|ConvertTo-Json -Depth 10 -Compress
  $payload | & (Join-Path $PSScriptRoot 'ConfigureProxy.ps1') -Name $Name
  if($LASTEXITCODE){throw 'YAML proxy import failed'}
 }
 'proxy-ui' {
  $m=Manifest
  $wsl=Join-Path $env:SystemRoot 'System32/wsl.exe'
  $anchorRecord=Join-Path $InstanceRoot ($Name+'-anchor.json')
  if(-not(OwnedProcess $anchorRecord $wsl)){
   $anchor=Start-Process -FilePath $wsl -WorkingDirectory $env:SystemRoot -ArgumentList @('-d',$Name,'-u','runner','--exec','/usr/bin/sleep','infinity') -WindowStyle Hidden -PassThru
   RecordProcess $anchor $anchorRecord
  }
  Linux @('python3','-I','/opt/claude-portable/entry.py','proxy-show')
 }
 'configure' {
  $m=Manifest
  DeployRuntime
  $address=$null
  if(-not [Net.IPAddress]::TryParse($ExpectedExit,[ref]$address) -or $address.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork){throw 'Expected public IPv4 required'}
  if($Timezone -notmatch '^[A-Za-z_+-]+(/[A-Za-z_+-]+){1,2}$'){throw 'Explicit IANA timezone confirmation required'}
  $wsPath = if($WorkspaceDirectory){$WorkspaceDirectory}elseif($m.workspacePath){$m.workspacePath}elseif($m.directory){Join-Path $m.directory 'workspace'}else{$null}
  if($wsPath){
   $wsPath=AssertWorkspaceDirectory $wsPath $m.directory
   New-Item -ItemType Directory -Force -Path $wsPath | Out-Null
   $m | Add-Member -Force NoteProperty workspacePath $wsPath
  }
  $cfgPy='import json,sys,pathlib,zoneinfo,ipaddress,os;sys.path.insert(0,"/opt/claude-portable");from location_bridge import validate_location;d=json.load(sys.stdin);validate_location(d["location"]) if d.get("location") else None;ipaddress.IPv4Address(d["expected_exit"]);zoneinfo.ZoneInfo(d["timezone"]);p=pathlib.Path("/var/lib/claude-portable/instance.json");t=p.with_suffix(".new");t.write_text(json.dumps(d));t.chmod(384);os.replace(t,p);z=pathlib.Path("/usr/share/zoneinfo",d["timezone"]).resolve();assert z.is_relative_to("/usr/share/zoneinfo");t=pathlib.Path("/etc/localtime");t.unlink(missing_ok=True);t.symlink_to(z);pathlib.Path("/etc/timezone").write_text(d["timezone"]+"\n")'
  $cfgB64=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($cfgPy))
  $cfgPayload=@{schema=1;expected_exit=$ExpectedExit;timezone=$Timezone;timezone_confirmed=$true;install_directory=$m.directory}
  if(-not $LocationJson -and $m.location -and $m.location.ip -eq $ExpectedExit){
   $LocationJson=$m.location|ConvertTo-Json -Compress
  }
  if($LocationJson){
   $location=$LocationJson|ConvertFrom-Json
   if($location.ip -ne $ExpectedExit -or $null -eq $location.latitude -or $null -eq $location.longitude -or
      [double]$location.latitude -lt -90 -or [double]$location.latitude -gt 90 -or
      [double]$location.longitude -lt -180 -or [double]$location.longitude -gt 180){throw '出口位置数据无效。'}
   $cfgPayload['location']=$location
   $m | Add-Member -Force NoteProperty location $location
  }
  if($wsPath){$cfgPayload['workspace_path']=$wsPath}
  $cfgPayload | ConvertTo-Json -Depth 6 -Compress | & wsl.exe -d $Name -u root --exec python3 -I -c "import base64;exec(base64.b64decode('$cfgB64'))"
  if($LASTEXITCODE){throw 'Configuration rejected'}
  $m | Add-Member -Force NoteProperty expectedExit $ExpectedExit
  $m | Add-Member -Force NoteProperty timezone $Timezone
  $m.configured=$true
  $m | ConvertTo-Json | Set-Content -LiteralPath $ManifestPath -Encoding UTF8
 }
 'start' {
  $m=Manifest
  if($m.workspacePath){
   New-Item -ItemType Directory -Force -Path $m.workspacePath | Out-Null
  }
  if(-not $m.configured){if($Background){Linux @('python3','-I','/opt/claude-portable/entry.py','prepare');return};throw 'Complete proxy and timezone configuration first'}
  if(-not $BackendMode -and -not $Background -and (Test-Path -LiteralPath (Join-Path $InstanceRoot ($Name+'-backend.json')))){
   throw '后台主管已接管显示端口，请使用桌面“Claude”或“Claude 控制台”。'
  }
  $wsl=Join-Path $env:SystemRoot 'System32/wsl.exe'
  $anchorRecord=Join-Path $InstanceRoot ($Name+'-anchor.json')
  if(-not(OwnedProcess $anchorRecord $wsl)){
   $anchor=Start-Process -FilePath $wsl -WorkingDirectory $env:SystemRoot -ArgumentList @('-d',$Name,'-u','runner','--exec','/usr/bin/sleep','infinity') -WindowStyle Hidden -PassThru
   RecordProcess $anchor $anchorRecord
  }
  Log '[启动] 正在连接安全运行环境并打开专用窗口...'; Linux @('python3','-I','/opt/claude-portable/entry.py',$(if($Background){'prepare'}else{'start'}))
  if($Background){return}
  if($BackendMode){
   Linux @('python3','-I','/opt/claude-portable/entry.py','wait-ready')
   [pscustomobject]@{state='application_ready';name=$Name;port=[int]$m.port}|ConvertTo-Json -Compress
   return
  }
  StopHostBridge
  if(TestDisplayPort ([int]$m.port)){throw '显示端口被其他程序占用，请关闭本次窗口后重试或联系维护人员。'}
  $webCfg=ReadWebConfig
  $webConfigPath=Join-Path $InstanceRoot ($Name+'-web.json')
  if($webCfg -and (-not $webCfg.localBootstrap -or -not $webCfg.sessionKey)){$webCfg=WriteWebConfig ([string]$webCfg.publicOrigin)}
  $hostProcess=if($webCfg){StartHostBridge $webConfigPath}else{StartHostBridge $null}
  $edgeUrl='http://127.0.0.1:'+$m.port+'/'
  if($webCfg -and $webCfg.localBootstrap){
   $edgeUrl='http://127.0.0.1:'+$m.port+'/index.html?path=/xpra&clipboard=false&sound=false&printing=false&file_transfer=false&encoding=png&remote_logging=false&reconnect=false&mode=claude&local='+[Uri]::EscapeDataString([string]$webCfg.localBootstrap)
  }
  $edge=Join-Path ${env:ProgramFiles(x86)} 'Microsoft/Edge/Application/msedge.exe'
  if(-not(Test-Path -LiteralPath $edge)){$edge=Join-Path $env:ProgramFiles 'Microsoft/Edge/Application/msedge.exe'}
  if(-not(Test-Path -LiteralPath $edge)){throw 'Microsoft Edge required for dedicated display window'}
  $edgeProfile=Join-Path $env:LOCALAPPDATA ('ClaudePortable\profiles\'+$Name+'-edge')
  if(-not(Test-Path -LiteralPath $edgeProfile)){New-Item -ItemType Directory -Path $edgeProfile -Force|Out-Null}
  if($webCfg -and $webCfg.localBootstrap){CloseDedicatedEdgeWindow}
  $existing=DedicatedEdgeWindow $edgeProfile
  if($existing){$shell=New-Object -ComObject WScript.Shell;$null=$shell.AppActivate($existing.Id)}
  else{
   ConfigureDisplayBrowser $edgeProfile
   $edgeArgs = @(
    ('--app='+$edgeUrl),
    ('--user-data-dir='+$edgeProfile),
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-extensions',
    '--disable-translate',
    '--disable-features=Translate,msEdgeComposeInlineStartWriting,msEdgeComposeInlineMiniMenu,msEdgeComposeInlineNewUX,msEdgeComposeInlineMonotoneWithTooltip,msEdgeComposeInlineRewriteKeyboardSelectionEntry,msEdgeComposeInlineRewriteMouseSelectionEntry,msEdgeWritingAssist,msEdgeInlineWritingAssistant,msEdgeInlineCompose,msEdgeHub,msEdgeSidebarV2,msEdgeFre,ComposeCopilot,msCompose,msEditor',
    '--disable-component-update',
    '--proxy-server=http://127.0.0.1:9',
    '--proxy-bypass-list=127.0.0.1'
   )
   Start-Process -FilePath $edge -ArgumentList @($edgeArgs | ForEach-Object {QuoteNativeArgument $_}) -WindowStyle Normal | Out-Null
  }
  Log '[启动] 正在等待专用窗口完成绘制...'
  Linux @('python3','-I','/opt/claude-portable/entry.py','wait-ready')
 }
 'web-config' {
  $null=Manifest
  if($WebBindHost -notin @('127.0.0.1','::1','0.0.0.0')){throw '远程访问绑定地址无效。'}
  $existing=ReadWebConfig
  if(-not $PublicOrigin){
   if($existing -and $existing.publicOrigin){$PublicOrigin=[string]$existing.publicOrigin}else{throw '请提供远程访问地址（-PublicOrigin https://...）。'}
  }
  $origin=AssertPublicOrigin $PublicOrigin
  $cfg=if($RotateToken){WriteWebConfig $origin -Rotate}else{WriteWebConfig $origin}
  Log ("[远程] 访问地址已保存：" + $cfg.publicOrigin)
  [pscustomobject]@{web_configured=$true;publicOrigin=$cfg.publicOrigin;configPath=(Join-Path $InstanceRoot ($Name+'-web.json'))}|ConvertTo-Json -Compress
 }
 'web' {
  $m=Manifest
  if($m.workspacePath){New-Item -ItemType Directory -Force -Path $m.workspacePath | Out-Null}
  if(-not $m.configured){throw 'Complete proxy and timezone configuration first'}
  if($WebBindHost -notin @('127.0.0.1','::1','0.0.0.0')){throw '远程访问绑定地址无效。'}
  $existing=ReadWebConfig
  if(-not $PublicOrigin){
   if($existing -and $existing.publicOrigin){$PublicOrigin=[string]$existing.publicOrigin}else{throw '请先配置远程访问地址（-PublicOrigin https://...）。'}
  }
  $origin=AssertPublicOrigin $PublicOrigin
  $cfg=if($RotateToken){WriteWebConfig $origin -Rotate}else{WriteWebConfig $origin}
  $wsl=Join-Path $env:SystemRoot 'System32/wsl.exe'
  $anchorRecord=Join-Path $InstanceRoot ($Name+'-anchor.json')
  if(-not(OwnedProcess $anchorRecord $wsl)){
   $anchor=Start-Process -FilePath $wsl -WorkingDirectory $env:SystemRoot -ArgumentList @('-d',$Name,'-u','runner','--exec','/usr/bin/sleep','infinity') -WindowStyle Hidden -PassThru
   RecordProcess $anchor $anchorRecord
  }
  Log '[远程] 正在启动 Claude 运行环境...'
  Linux @('python3','-I','/opt/claude-portable/entry.py','start')
  CloseDedicatedEdgeWindow
  StopHostBridge
  if(TestDisplayPort ([int]$m.port)){throw '显示端口被其他程序占用，请关闭冲突程序后重试。'}
  $hostProcess=StartHostBridge (Join-Path $InstanceRoot ($Name+'-web.json'))
  Log '[远程] 正在等待 Claude 窗口绘制完成...'
  Linux @('python3','-I','/opt/claude-portable/entry.py','wait-ready')
  Log ("[远程] 网页访问已开启：" + $cfg.publicOrigin)
  [pscustomobject]@{web_ready=$true;publicOrigin=$cfg.publicOrigin;localUrl=('http://127.0.0.1:'+$m.port);token=[string]$cfg.accessToken;pid=$hostProcess.Id}|ConvertTo-Json -Compress
 }
 'web-status' {
  $m=Manifest
  $cfg=ReadWebConfig
  $node=Join-Path $Project 'runtime/node.exe'
  $hostRecord=Join-Path $InstanceRoot ($Name+'-host.json')
  $bridge=[bool](OwnedProcess $hostRecord $node)
  $origin=$null
  if($cfg){$origin=[string]$cfg.publicOrigin}
  [pscustomobject]@{configured=[bool]$cfg;publicOrigin=$origin;bridgeRunning=$bridge;portListening=(TestDisplayPort ([int]$m.port));localUrl=('http://127.0.0.1:'+$m.port)}|ConvertTo-Json -Compress
 }
 'web-stop' {
  $null=Manifest
  StopHostBridge
  Log '[远程] 网页访问已停止。'
  '{"web_stopped":true}'
 }
 'web-token' {
  $null=Manifest
  $cfg=ReadWebConfig
  if(-not $cfg){throw '尚未配置远程访问。'}
  Write-Output ([string]$cfg.accessToken)
 }
 'stop' {
  $null=Manifest
  try{Linux @('python3','-I','/opt/claude-portable/entry.py','stop')}catch{}
  StopHostProcesses
  try{& wsl.exe -t $Name 2>$null}catch{}
  Log '[服务] 所有后台服务已成功停止。'
 }
 'export-config' {if(-not(Test-Path -LiteralPath $ManifestPath)){throw 'Instance not installed'}; $m=Get-Content -Raw -LiteralPath $ManifestPath|ConvertFrom-Json; @{schema=1;name=$m.name;imageSha256=$m.imageSha256;configured=$m.configured}|ConvertTo-Json}
 'uninstall' {
  $m=Manifest
  if(-not $DeleteData){throw '请指定 -DeleteData 确认清除应用运行数据。工作空间文件会保留。'}
  $directory=GetSafeDirectory ([string]$m.directory)
  $app=Join-Path $directory 'app'
  if($m.workspacePath){
   $workspace=[IO.Path]::GetFullPath([string]$m.workspacePath).TrimEnd('\')
   if($workspace -eq $app -or $workspace.StartsWith($app+'\',[StringComparison]::OrdinalIgnoreCase)){
    throw '工作空间位于运行目录内，请先迁移文件再卸载。'
   }
  }
  $registration=GetRegistrations | Where-Object DistributionName -eq $Name
  if($registration){
   $registeredPath=([string]$registration.BasePath -replace '^\\\\\?\\','').TrimEnd('\')
   if($registeredPath -ne $directory){throw '安装目录与注册记录不一致，已停止卸载。'}
   Linux @('python3','-I','/opt/claude-portable/entry.py','stop')
  }elseif(-not(Test-Path -LiteralPath (Join-Path $app ('instances\'+$Name+'.json')))){
   throw '无法确认安装目录归属，已停止卸载。'
  }
  if(Test-Path -LiteralPath $app){
   $null=GetSafeDirectory $app
   if(Get-ChildItem -LiteralPath $app -Recurse -Force -Attributes ReparsePoint | Select-Object -First 1){
    throw '运行目录包含目录链接，请联系维护人员处理。'
   }
  }
  $backendConfigPath=Join-Path $app ('instances\'+$Name+'-backend.json')
  if(Test-Path -LiteralPath $backendConfigPath){
   try{
    $controlPort=[int](Get-Content -Raw -LiteralPath $backendConfigPath -Encoding UTF8|ConvertFrom-Json).controlPort
    if($controlPort){
     Invoke-RestMethod -Uri ('http://127.0.0.1:'+$controlPort+'/api/backend/shutdown') -Method Post -Headers @{'X-CP-Control'='1'} -ContentType 'application/json' -Body '{}' -TimeoutSec 5 -ErrorAction Stop | Out-Null
     Start-Sleep -Seconds 2
    }
   }catch{}
  }
  StopHostProcesses
  $backendHost=Join-Path $app 'windows\ClaudePortableBackend.exe'
  $nodePath=Join-Path $app 'runtime\node.exe'
  foreach($process in @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue|Where-Object {
   ($_.Name -eq 'ClaudePortableBackend.exe' -and $_.ExecutablePath -eq $backendHost -and $_.CommandLine -match ('--instance\s+"?'+[regex]::Escape($Name)+'("|\s|$)')) -or
   ($_.Name -eq 'node.exe' -and $_.ExecutablePath -eq $nodePath -and $_.CommandLine -like '*backend.js*')
  })){
   try{Stop-Process -Id $process.ProcessId -Force -ErrorAction SilentlyContinue}catch{}
  }
  if($registration){
   & wsl.exe --unregister $Name
   if($LASTEXITCODE -ne 0 -or (Registered) -contains $Name){throw '运行环境注销失败，安装记录已保留，请重试。'}
  }
  foreach($taskName in @('ClaudePortable-'+$Name,'ClaudePortableBackend-'+$Name)){
   $task=Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
   if($task){
    $expectedBackend=Join-Path $app 'windows\ClaudePortableBackend.exe'
    $expectedRunner=Join-Path $app 'windows\Runner.ps1'
    $matchesInstance=@($task.Actions|Where-Object {
     ($_.Execute -eq $expectedBackend -and $_.Arguments -match ('--instance\s+"?'+[regex]::Escape($Name)+'("|\s|$)')) -or
     ($_.Arguments -like ('*'+$expectedRunner+'*') -and $_.Arguments -match ('-Name\s+"?'+[regex]::Escape($Name)+'("|\s|$)'))
    })
    if(-not $matchesInstance){throw '启动任务归属不一致，安装记录已保留。'}
    try{Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction Stop}catch{}
   }
  }
  $desktop=[Environment]::GetFolderPath('Desktop')
  $suffix=if($Name -eq 'Claude-Portable'){''}else{' - '+$Name}
  $shell=New-Object -ComObject WScript.Shell
  $workspacePath=if($m.workspacePath){[IO.Path]::GetFullPath([string]$m.workspacePath).TrimEnd('\')}else{$null}
  foreach($label in @('Claude','Claude 控制台','Claude 工作空间','Claude 运行中心')){
   $shortcut=Join-Path $desktop ($label+$suffix+'.lnk')
   if(Test-Path -LiteralPath $shortcut){
    $shortcutInfo=$shell.CreateShortcut($shortcut)
    $owned=$false
    if($shortcutInfo.TargetPath -in @($workspacePath,(Join-Path $app 'windows\ClaudePortable.exe'))){$owned=$true}
    if($shortcutInfo.Arguments -and $shortcutInfo.Arguments -match '127\.0\.0\.1'){$owned=$true}
    if($shortcutInfo.Description -like 'Claude*'){$owned=$true}
    if($owned){Remove-Item -LiteralPath $shortcut -Force -ErrorAction Stop}
   }
  }
  foreach($profileName in @($Name+'-edge',$Name+'-control-edge')){
   $edgeProfile=Join-Path $env:LOCALAPPDATA ('ClaudePortable\profiles\'+$profileName)
   if(Test-Path -LiteralPath $edgeProfile){
    $null=GetSafeDirectory $edgeProfile
    if(Get-ChildItem -LiteralPath $edgeProfile -Recurse -Force -Attributes ReparsePoint | Select-Object -First 1){
     throw '专用浏览器目录包含目录链接，安装记录已保留。'
    }
    Remove-Item -LiteralPath $edgeProfile -Recurse -Force -ErrorAction Stop
   }
  }
  if(Test-Path -LiteralPath $app){Remove-Item -LiteralPath $app -Recurse -Force -ErrorAction Stop}
  foreach($rootFile in @('shortcut.ico','卸载工具.exe','一键修复卡死服务.exe','一键修复卡死服务(右键管理员运行).bat')){
   $entryPath=Join-Path $directory $rootFile
   if(Test-Path -LiteralPath $entryPath -PathType Leaf){Remove-Item -LiteralPath $entryPath -Force -ErrorAction Stop}
  }
  if(-not(Get-ChildItem -LiteralPath $directory -Force | Select-Object -First 1)){[IO.Directory]::Delete($directory)}
  foreach($suffix in @('-web.json','-backend.json','-backend.lock.json','-integration.json','-anchor.json','-host.json','.json')){
   $record=Join-Path $InstanceRoot ($Name+$suffix)
   if(Test-Path -LiteralPath $record){Remove-Item -LiteralPath $record -Force -ErrorAction Stop}
  }
  Write-Output '{"uninstalled":true,"workspace_preserved":true}'
 }

 default {throw 'This stage is not implemented yet; no insecure fallback is provided'}
}
