param(
 [string]$OutputDirectory=(Join-Path (Split-Path $PSScriptRoot -Parent) 'dist'),
 [switch]$Development
)
$ErrorActionPreference='Stop'
$Root=Split-Path $PSScriptRoot -Parent
$Lock=Get-Content -Raw -LiteralPath (Join-Path $Root 'components.lock.json')|ConvertFrom-Json
if(-not $Development -and ($Lock.release.ready -ne $true -or $Lock.release.purpose -ne 'open-source')){
 throw 'Open-source build acceptance has not passed'
}
$Files=@('README.md','.gitignore','components.lock.json')
$Files+=@('docs/architecture.md','docs/operator-runbook.md','docs/DELIVERY-REVIEW-2026-11-18.md')
$Files+=@('licenses/Node-LICENSE.txt','licenses/FlClash-GPL-3.0.txt','licenses/FlClash-0.9.2-Notice.txt')
foreach($dir in @('windows','linux','display','tests','runtime','remote')){
 Get-ChildItem -LiteralPath (Join-Path $Root $dir) -File -Recurse |
  Where-Object {$_.FullName -notmatch '[\\/](__pycache__|\.pytest_cache|node_modules|\.wrangler|\.secrets)[\\/]' -and $_.Extension -notin @('.pyc','.pyo','.log','.key','.pfx','.p12') -and $_.Name -notin @('cloudflare-upload.json') -and $_.Name -notmatch '^(\.env|\.dev\.vars)(\.|$)' -and ($_.Extension -ne '.pem' -or $_.Name -eq 'signing-public.pem')} |
  ForEach-Object {$Files+=($_.FullName.Substring($Root.Length+1).Replace('\','/'))}
}
$Files=$Files|Sort-Object -Unique
foreach($relative in $Files){if(-not(Test-Path -LiteralPath (Join-Path $Root $relative) -PathType Leaf)){throw "Required bundle file is missing: $relative"}}
$Out=[IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $Out|Out-Null
$tag=if($Development){'development'}else{'source'}
$zip=Join-Path $Out ('Claude-Portable-'+$tag+'-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.zip')
$tempBase=[IO.Path]::GetFullPath((Join-Path $env:TEMP 'ClaudePortableBundle'))
New-Item -ItemType Directory -Force -Path $tempBase|Out-Null
$stage=Join-Path $tempBase ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage|Out-Null
try{
 foreach($relative in $Files){
  $source=Join-Path $Root $relative
  $target=Join-Path $stage $relative
  $parent=Split-Path $target -Parent
  New-Item -ItemType Directory -Force -Path $parent|Out-Null
  Copy-Item -LiteralPath $source -Destination $target
 }
 Set-Content -LiteralPath (Join-Path $stage 'BUNDLE-STATUS.txt') -Encoding UTF8 -Value 'Open-source source bundle. Technical validation is recorded in docs/DELIVERY-REVIEW-2026-11-18.md.'
 $patterns=@(
  @{name='anthropic_token';regex='sk-ant-[A-Za-z0-9_-]{12,}'},
  @{name='bearer_credential';regex='(?i)authorization\s*[:=]\s*["'']Bearer\s+[A-Za-z0-9._-]{12,}'},
  @{name='credential_url';regex='https?://[^/\s:@]+:[^/\s@]+@'},
  @{name='private_key';regex='-----BEGIN (?:(?:OPENSSH|RSA|EC) )?PRIVATE KEY-----'},
  @{name='long_password_literal';regex='(?i)(?:password|passwd|token)\s*[:=]\s*["''][^"'']{12,}["'']'}
 )
 $findings=@()
 Get-ChildItem -LiteralPath $stage -File -Recurse | Where-Object {$_.Extension -in @('.py','.ps1','.cs','.js','.html','.json','.sh','.md','.txt','.yml','.yaml')} | ForEach-Object {
  $content=[IO.File]::ReadAllText($_.FullName)
  foreach($pattern in $patterns){if([regex]::IsMatch($content,$pattern.regex)){$findings+=($_.FullName.Substring($stage.Length+1).Replace('\','/')+':'+$pattern.name)}}
 }
 if($findings.Count){throw ('Sensitive-pattern scan failed: '+($findings -join ', '))}
 $inventory=Get-ChildItem -LiteralPath $stage -File -Recurse | ForEach-Object {
  [pscustomobject]@{path=$_.FullName.Substring($stage.Length+1).Replace('\','/');sha256=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()}
 }
 @{schema=1;kind=$tag;purpose='open-source';fileCount=$inventory.Count;files=$inventory}|ConvertTo-Json -Depth 8|
  Set-Content -LiteralPath (Join-Path $stage 'bundle-manifest.json') -Encoding UTF8
 Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip -CompressionLevel Optimal
 $packageHash=(Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
 Set-Content -LiteralPath ($zip+'.sha256') -Encoding ASCII -Value ($packageHash+'  '+[IO.Path]::GetFileName($zip))
 [pscustomobject]@{bundle=$zip;sha256=$packageHash;kind=$tag;fileCount=$inventory.Count;secretScan='passed';purpose='open-source'}|ConvertTo-Json -Compress
}finally{
 $stageFull=[IO.Path]::GetFullPath($stage)
 if($stageFull.StartsWith($tempBase+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase) -and (Test-Path -LiteralPath $stageFull)){
  Remove-Item -LiteralPath $stageFull -Recurse -Force
 }
}
