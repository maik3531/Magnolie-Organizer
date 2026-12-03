param([switch] $HostedTransport)
$ErrorActionPreference = 'Stop'
# The probe has a documented nonzero result for a missing prerequisite.
$PSNativeCommandUseErrorActionPreference = $false

dotnet run --project (Join-Path $PSScriptRoot 'policy-tests/DictionaryPreflightTests.csproj') -c Release
if ($LASTEXITCODE -ne 0) { throw "Wörterbuch-Regeltests fehlgeschlagen (Exitcode $LASTEXITCODE)." }
dotnet build (Join-Path $PSScriptRoot 'DictionaryPreflight.csproj') -c Release
if ($LASTEXITCODE -ne 0) { throw "Wörterbuch-Vorprüfer konnte nicht gebaut werden (Exitcode $LASTEXITCODE)." }

$probe = Join-Path $PSScriptRoot 'bin/Release/net8.0/DictionaryPreflight.dll'
dotnet $probe
$probeExit = $LASTEXITCODE
Write-Host "DictionaryPreflight.dll (Windows $([Environment]::OSVersion.Version), Prozess-Exitcode $probeExit)"
if ($probeExit -eq 2 -and $HostedTransport) {
    Write-Warning 'BLOCKED: Deutsches Windows-Wörterbuch fehlt. Nur der unsignierte Transportbau darf fortfahren. Die Paketlaufzeit ist ungeprüft.'
    exit 0
}
exit $probeExit
