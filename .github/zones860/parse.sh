#!/bin/bash
set -euo pipefail
# Only public French annual calendars from OpenHolidays (ODbL).
# Identical answers share their verified bytes; no personal calendar input.
tmp="$RUNNER_TEMP/fr860"
mkdir -m 700 "$tmp"
python3 -IB - "$tmp" <<'PY'
import hashlib,json,sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path('magnolie-organizer/pruefungen').resolve()))
from test_holiday_fetch_coverage import product_functions
reader=product_functions()
reader['_REGIONAL']['language']='fr'
directory=Path(sys.argv[1])
inputs=json.loads(Path('.github/zones860/answers.json').read_text())
cache={}
total=0
for key,(url,n,digest) in inputs.items():
    kind,rest=key.split('-',1)
    region,year=rest.rsplit('-',1)
    assert kind in ('School','Public') and year in ('2025','2026','2027')
    assert region in ('FR-ZA','FR-ZB','FR-ZC','FR-GE-BR','FR-GE-HR','FR-GE-MO')
    assert url==f'https://openholidaysapi.org/{kind}Holidays?countryIsoCode=FR&languageIsoCode=FR&validFrom={year}-01-01&validTo={year}-12-31&subdivisionCode={region}'
    if digest not in cache:
        raw=subprocess.check_output(['curl','-q','-fsS','--max-time','20','--max-filesize','1000000','--proto','=https',url])
        assert hashlib.sha256(raw).hexdigest()==digest,key
        cache[digest]=raw
    raw=cache[digest]
    rows=reader['_openholidays_auswerten'](raw.decode(),kind.lower()+'-holiday')
    assert len(rows)==len(json.loads(raw))==n,key
    for r,item in zip(rows,json.loads(raw)):
        assert (r['von'],r['bis'],r['providerType'],r['temporalScope'],r['nationwide'])==(item['startDate'],item['endDate'],item['type'],item['temporalScope'],item['nationwide']),key
        assert r['regions']==sorted({x['code'] for x in item.get('subdivisions',[])}),key
        assert r.get('ferienPeriodenId')==(item['id'] if item['type']=='School' else None),key
    total+=n
    (directory/(key+'.json')).write_bytes(raw)
    (directory/(key+'.linux')).write_text(json.dumps(rows))
assert (len(inputs),len(cache),total)==(27,12,219)
print('Python: 27 pinned responses, 12 distinct bodies, 219 rows')
PY
cp magnolie-organizer-windows/OpenHolidayData.cs "$tmp/"
cd "$tmp"
cat >fr.csproj <<'XML'
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net8.0</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
    <Nullable>enable</Nullable>
  </PropertyGroup>
</Project>
XML
cat >Program.cs <<'CS'
using System.Text.Json;
using MagnolieOrganizer.Windows;
int files=0, rows=0;
foreach (string file in Directory.GetFiles(".", "*-FR-*.json")) {
    string key=Path.GetFileNameWithoutExtension(file);
    string kind=key.Split('-')[0].ToLowerInvariant()+"-holiday";
    string region=key[(key.IndexOf('-')+1)..^5];
    using var raw=JsonDocument.Parse(File.ReadAllBytes(file));
    using var linux=JsonDocument.Parse(File.ReadAllBytes(key+".linux"));
    var actual=OpenHolidayData.Parse(raw.RootElement,kind,"FR",region,"","FR");
    if (actual.Count!=linux.RootElement.GetArrayLength()) throw new Exception(key);
    foreach (var (a,b) in actual.Zip(linux.RootElement.EnumerateArray())) {
        string? Value(string name)=>b.TryGetProperty(name,out var v)?v.GetString():null;
        if (a.von!=Value("von") || a.bis!=Value("bis") || a.art!=Value("art") ||
            a.region!=region || a.country!="FR" || a.temporalScope!=Value("temporalScope") ||
            a.providerType!=Value("providerType") || a.ferienPeriodenId!=Value("ferienPeriodenId") ||
            a.nationwide!=b.GetProperty("nationwide").GetBoolean() ||
            !a.regions.SequenceEqual(b.GetProperty("regions").EnumerateArray().Select(x=>x.GetString())))
            throw new Exception(key+" "+a.von);
        rows++;
    }
    files++;
}
if (files!=27 || rows!=219) throw new Exception("incomplete");
Console.WriteLine("C# on Linux: 27 responses, 219 rows agree with Python");
CS
dotnet run --project fr.csproj -p:UseSharedCompilation=false
