$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Run-Checked([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable failed with exit code $LASTEXITCODE" }
}

$base = 'ae099641c8a45a4493daa141823a7dac2fe6f8cd'
Run-Checked git @('merge-base', '--is-ancestor', $base, 'HEAD')
$reviewPaths = @(Run-Checked git @('diff', '--name-only', $base, 'HEAD'))
if ($reviewPaths | Where-Object {
    $_ -ne '.github/workflows/review-1195-windows-managed-stop.yml' -and
    -not $_.StartsWith('patches/review-1195-windows-managed-stop/', [StringComparison]::Ordinal)
}) { throw 'Unexpected tracked changes in review source' }
$registry = 'HKCU:\Software\Mozilla\NativeMessagingHosts\org.magnolie.accounts'
$accountDirectory = Join-Path $env:LOCALAPPDATA 'Magnolie Internet Accounts'
$bridgeDirectory = Join-Path $env:LOCALAPPDATA 'Magnolie Organizer\thunderbird'
if (Test-Path -LiteralPath $registry) { throw 'An existing managed native host is registered' }
if (Test-Path -LiteralPath $accountDirectory) { throw 'An existing managed account directory is present' }
if (Test-Path -LiteralPath $bridgeDirectory) { throw 'An existing native bridge directory is present' }

$source = 'magnolie-organizer-windows'
$pins = @{
    "$source/ManagedInternetAccounts.cs" = '09bc579203f6d44c2bac1cf092dede88c847ffcf'
    "$source/app/thunderbird/api.js" = '1397eea7318d759139c33feddf59e7ca5b60a262'
    "$source/app/thunderbird/background.js" = '39f1b8a435b5ffc7cbe3e45ad103d33f28ed8244'
    "$source/tests/thunderbird-environment.js" = 'd1dacc040f9744c9d5dcfa863fd834c0776ff279'
}
$patch = Join-Path $env:RUNNER_TEMP ('stop-identity-' + [Guid]::NewGuid().ToString('N') + '.patch')
Run-Checked py @('-3.12', '-c', "from pathlib import Path; import subprocess,sys; Path(sys.argv[1]).write_bytes(subprocess.check_output(['git','show','HEAD:patches/review-1195-windows-managed-stop/stop-identity.patch']))", $patch)
if ((Get-FileHash -LiteralPath $patch).Hash -ine 'fe5673a46d0036b5edc58116c643b26ed3c26695520e12409cb204e75db77f84') {
    throw 'Unexpected verified source patch'
}
foreach ($file in $pins.Keys) {
    Run-Checked py @('-3.12', '-c', "from pathlib import Path; import subprocess,sys; p=sys.argv[1]; Path(p).write_bytes(subprocess.check_output(['git','show','HEAD:'+p]))", $file)
}
Run-Checked git @('-c', 'core.autocrlf=false', 'apply', '--check', $patch)
Run-Checked git @('-c', 'core.autocrlf=false', 'apply', $patch)
foreach ($file in $pins.Keys) {
    if ((git hash-object --no-filters $file).Trim() -ne $pins[$file]) { throw "Verified source differs: $file" }
}

Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'EarlyManagedStopProbe.cs') -Destination "$source/tests/"
$program = "$source/tests/Program.cs"
$contents = Get-Content -LiteralPath $program -Raw
$marker = 'using MagnolieOrganizer.Windows.Tests;'
if (-not $contents.StartsWith($marker)) { throw 'Unexpected test runner entrypoint' }
$entry = @'
using MagnolieOrganizer.Windows.Tests;
if (args.FirstOrDefault() == "--managed-early-stop-1195" && args.Length == 4)
    return await EarlyManagedStopProbe.RunAsync(args[1], args[2], args[3]);
'@
Set-Content -LiteralPath $program -NoNewline -Encoding utf8 -Value ($entry + $contents.Substring($marker.Length))

$scratch = Join-Path $env:RUNNER_TEMP ("managed-stop-1195-" + [Guid]::NewGuid().ToString('N'))
$core = Join-Path $scratch 'core'
$app = Join-Path $scratch 'app'
$runtime = Join-Path $scratch 'account-runtime'
$cache = Join-Path $scratch 'upstream-downloads'
New-Item -ItemType Directory -Path $scratch | Out-Null
Run-Checked dotnet @('build', "$source/tests/CoreTests.csproj", '-c', 'Release', '-p:RestoreLockedMode=true', '-o', $core)
Run-Checked dotnet @('build', "$source/MagnolieOrganizer.Windows.csproj", '-c', 'Release', '-p:RestoreLockedMode=true', '-o', $app)
Copy-Item -LiteralPath (Join-Path $app 'thunderbird') -Destination $core -Recurse

$sevenZip = Join-Path $env:ProgramFiles '7-Zip\7z.exe'
Run-Checked py @('-3.12', "$source/werkzeuge/account_runtime.py", '--output', $runtime, '--cache', $cache, '--seven-zip', $sevenZip)
$thunderbird = Join-Path $runtime 'thunderbird.exe'
if ((Get-FileHash -LiteralPath $thunderbird).Hash -ine '392e580efd13820742c112826d51a2f4464e4b90fd4b8087ffbffe64bc9867ae') {
    throw 'Prepared Thunderbird differs from the verified Store runtime executable'
}

$native = Join-Path $app 'Magnolie Organizer.exe'
$test = Join-Path $core 'CoreTests.dll'

# The identical product patch already passed the ready/restart case in 49159143350.
$addon = Join-Path $runtime 'magnolie-extensions\tbsync@jobisoft.de.xpi'
Run-Checked py @('-3.12', '-c', "import hashlib,sys,zipfile; expected='2f6338042cfc414b14c0cdfe3d8a74c4ebe91bf273188b97a3f7182898df42da'; z=zipfile.ZipFile(sys.argv[1]); assert hashlib.sha256(z.read('background.mjs')).hexdigest()==expected", $addon)
$delayed = Join-Path $scratch 'tbsync-delayed-fixture.xpi'
$addonHash = (Get-FileHash -LiteralPath $addon).Hash.ToLowerInvariant()
$originalAddon = Join-Path $scratch 'tbsync-original.xpi'
Copy-Item -LiteralPath $addon -Destination $originalAddon
Run-Checked py @('-3.12', (Join-Path $PSScriptRoot 'stage-delayed-tbsync.py'), $addon, $addonHash, $delayed)
Copy-Item -LiteralPath $delayed -Destination $addon -Force

$earlyProfile = Join-Path $scratch 'early-1195-pending'
$early = @(Run-Checked dotnet @($test, '--managed-early-stop-1195', $runtime, $earlyProfile, $native))
if (-not ($early -like '1195 EARLY STOP PASS:*')) { throw 'The pending-start case did not reach clean exit' }
$early | Write-Output

$offline = Join-Path $scratch 'offline-fixture'
$bridge = Join-Path $core 'thunderbird\api.js'
Run-Checked py @('-3.12', (Join-Path $PSScriptRoot 'stage-offline-accounts.py'), $bridge, $originalAddon, $offline)
Copy-Item -LiteralPath (Join-Path $offline 'api.js') -Destination $bridge -Force
Copy-Item -LiteralPath (Join-Path $offline 'tbsync-offline-fixture.xpi') -Destination $addon -Force
$offlineProfile = Join-Path $scratch ('accounts38-lifecycle-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $offlineProfile | Out-Null
[IO.File]::WriteAllText((Join-Path $offlineProfile 'magnolie-managed.json'), '{"schema":1}')
[IO.File]::WriteAllText((Join-Path $offlineProfile 'magnolie-1195-offline-accounts.json'), '{}')
$accounts = @(Run-Checked dotnet @($test, '--managed-account-lifecycle', $runtime, $offlineProfile, $native))
if (-not ($accounts -like 'Account lifecycle: renamed, restarted, selectively removed, restarted;*') -or
    -not ($accounts -like 'Managed account helper shutdown confirmed.*')) {
    throw 'The synthetic two-provider lifecycle did not reach its state and shutdown checks'
}
Write-Output '1195 OFFLINE ACCOUNTS PASS: synthetic Google and Microsoft records passed the scoped lifecycle and restart checks.'
