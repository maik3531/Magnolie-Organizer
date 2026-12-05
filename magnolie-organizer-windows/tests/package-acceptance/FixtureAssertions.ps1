# Read-only evidence for the two synthetic Issue #884 import fixtures.
# This does not observe SaveACK or the delayed update callback from Issue #898.
function Assert-AcceptanceFixtureData {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string] $DataPath)

    Set-StrictMode -Version Latest
    $ErrorActionPreference = 'Stop'

    function Get-FixtureProperty($Object, [string] $Name) {
        if ($null -eq $Object -or $Object -isnot [pscustomobject]) {
            throw 'Fixture readback: an expected JSON object is missing.'
        }
        $property = $Object.PSObject.Properties[$Name]
        if ($null -eq $property -or $property.Name -cne $Name) {
            throw "Fixture readback: required field '$Name' is missing."
        }
        return ,($property.Value)
    }

    function Assert-FixtureField($Object, [string] $Name, $Expected) {
        $actual = Get-FixtureProperty $Object $Name
        if ($Expected -is [bool]) {
            if ($actual -isnot [bool] -or $actual -ne $Expected) {
                throw "Fixture readback: incorrect Boolean field '$Name'."
            }
        } elseif ($actual -isnot [string] -or $actual -cne $Expected) {
            throw "Fixture readback: incorrect synthetic field '$Name'."
        }
    }

    function Get-FixtureArray($Object, [string] $Name) {
        $value = Get-FixtureProperty $Object $Name
        if ($value -isnot [Array]) {
            throw "Fixture readback: '$Name' must be a JSON array."
        }
        return ,$value
    }

    function Get-FixtureId($Object) {
        $value = Get-FixtureProperty $Object 'id'
        if ($value -isnot [string] -or $value -cnotmatch '\A[A-Za-z0-9._:-]{1,160}\z') {
            throw 'Fixture readback: missing or invalid local object ID.'
        }
        return $value
    }

    $file = Get-Item -LiteralPath $DataPath -Force -ErrorAction Stop
    if ($file -isnot [IO.FileInfo]) {
        throw 'Fixture readback: a regular data file is required.'
    }
    for ($entry = $file; $null -ne $entry;) {
        if (($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'Fixture readback: linked files or parent directories are not accepted.'
        }
        if ($entry -is [IO.FileInfo]) { $entry = $entry.Directory }
        else { $entry = $entry.Parent }
    }

    # One read-only handle binds the digest and assertions to the same bytes.
    # Refuse concurrent writing rather than repairing or reading a backup.
    $stream = [IO.File]::Open($file.FullName, [IO.FileMode]::Open,
        [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        $size = $stream.Length
        if ($size -le 0 -or $size -gt 16MB) {
            throw 'Fixture readback: the synthetic book is empty or exceeds 16 MiB.'
        }
        $bytes = New-Object byte[] ([int] $size)
        $offset = 0
        while ($offset -lt $bytes.Length) {
            $read = $stream.Read($bytes, $offset, $bytes.Length - $offset)
            if ($read -le 0) { throw 'Fixture readback: incomplete data file.' }
            $offset += $read
        }
        if ($stream.ReadByte() -ne -1) {
            throw 'Fixture readback: the data file changed while being read.'
        }
    } finally { $stream.Dispose() }

    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $digest = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-', '').ToLowerInvariant()
    } finally { $sha.Dispose() }
    $utf8 = New-Object Text.UTF8Encoding($false, $true)
    $text = $utf8.GetString($bytes).TrimStart([char] 0xfeff)
    $jsonOptions = @{ InputObject = $text; ErrorAction = 'Stop' }
    # PowerShell 7.5+ can otherwise coerce date strings; 5.1 has no DateKind.
    if ((Get-Command ConvertFrom-Json).Parameters.ContainsKey('DateKind')) {
        $jsonOptions.DateKind = 'String'
    }
    try { $book = ConvertFrom-Json @jsonOptions }
    catch { throw 'Fixture readback: the data file is not valid plain JSON.' }
    if ($null -eq $book -or $book -isnot [pscustomobject]) {
        throw 'Fixture readback: a plain JSON book object is required.'
    }
    foreach ($name in @('magnolie', 'verfahren', 'salz', 'dekDaten', 'datenNonce')) {
        if ($book.PSObject.Properties.Name -icontains $name) {
            throw 'Fixture readback: encrypted or ambiguous book envelopes are not accepted.'
        }
    }
    $contacts = Get-FixtureArray $book 'kontakte'
    $birthdays = Get-FixtureArray $book 'jahrestage'
    $appointments = Get-FixtureArray $book 'termine'
    if ($contacts.Count -ne 2 -or $birthdays.Count -ne 2 -or $appointments.Count -ne 0) {
        throw 'Fixture readback: expected exactly two contacts, two birthdays and no appointments.'
    }

    # ASCII source preserves the expected Unicode spelling in Windows
    # PowerShell 5.1 as well as PowerShell 7, without relying on BOM handling.
    $expected = @(
        @{ fixture = 'vcf'; first = ('J' + [char] 0x00f6 + 'rg');
           last = ('Pr' + [char] 0x00fc + 'fkontakt-884');
           email = 'vcf-884@example.test'; birthday = '--02-29'; unknown = $true },
        @{ fixture = 'ldif'; first = ([string] [char] 0x00c4 + 'nne');
           last = ('Pr' + [char] 0x00fc + 'f,fall-884');
           email = 'ldif-884@example.test'; birthday = '1984-04-03'; unknown = $false }
    )
    $contactProofs = @()
    $birthdayProofs = @()
    $contactIds = @()
    $birthdayIds = @()
    foreach ($wanted in $expected) {
        $matchingContacts = @($contacts | Where-Object {
            (Get-FixtureProperty $_ 'email') -ceq $wanted.email
        })
        if ($matchingContacts.Count -ne 1) {
            throw "Fixture readback: missing or duplicate $($wanted.fixture) contact."
        }
        $contact = $matchingContacts[0]
        Assert-FixtureField $contact 'vorname' $wanted.first
        Assert-FixtureField $contact 'nachname' $wanted.last
        Assert-FixtureField $contact 'email' $wanted.email
        Assert-FixtureField $contact 'geburtstag' $wanted.birthday
        Assert-FixtureField $contact 'geburtstagJahrUnbekannt' $wanted.unknown
        $emails = Get-FixtureArray $contact 'emails'
        $emailEntries = Get-FixtureArray $contact 'emailEintraege'
        if ($emails.Count -ne 1 -or $emails[0] -isnot [string] -or
            $emails[0] -cne $wanted.email -or $emailEntries.Count -ne 1) {
            throw 'Fixture readback: normalized synthetic email fields disagree.'
        }
        Assert-FixtureField $emailEntries[0] 'wert' $wanted.email
        $contactId = Get-FixtureId $contact
        if ($contactIds -ccontains $contactId) {
            throw 'Fixture readback: duplicate local contact ID.'
        }
        $contactIds += $contactId
        $linked = @($birthdays | Where-Object {
            (Get-FixtureProperty $_ 'kontaktId') -ceq $contactId
        })
        if ($linked.Count -ne 1) {
            throw 'Fixture readback: missing or duplicate birthday link.'
        }
        $birthday = $linked[0]
        Assert-FixtureField $birthday 'typ' 'birthday'
        Assert-FixtureField $birthday 'datum' $wanted.birthday
        Assert-FixtureField $birthday 'jahrUnbekannt' $wanted.unknown
        $birthdayId = Get-FixtureId $birthday
        if ($birthdayIds -ccontains $birthdayId) {
            throw 'Fixture readback: duplicate local birthday ID.'
        }
        $birthdayIds += $birthdayId
        $contactProofs += [pscustomobject] [ordered]@{
            fixture = $wanted.fixture; localId = $contactId
            firstName = $wanted.first; lastName = $wanted.last; email = $wanted.email
            birthday = $wanted.birthday; yearUnknown = $wanted.unknown
        }
        $birthdayProofs += [pscustomobject] [ordered]@{
            fixture = $wanted.fixture; localId = $birthdayId; contactId = $contactId
            type = 'birthday'; date = $wanted.birthday; yearUnknown = $wanted.unknown
        }
    }

    return [pscustomobject] [ordered]@{
        schema = 'magnolie.windows-package-fixture-readback.v1'; status = 'passed'
        dataSha256 = $digest; dataBytes = $size; contacts = $contactProofs
        birthdays = $birthdayProofs; appointmentCount = 0
        saveAckCorrelation = 'not-assessed'
    }
}
