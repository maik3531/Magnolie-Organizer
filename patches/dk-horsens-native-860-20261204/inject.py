#!/usr/bin/env python3
"""Inject tests only into the disposable checkout after applying the existing catalog patch."""
from pathlib import Path
import hashlib
import sys
ROOT=Path(__file__).resolve().parents[2]
specs=[
 ("magnolie-organizer-windows/tests/holiday-fetch-coverage.cs.txt", '        CultureInfo.CurrentUICulture = CultureInfo.GetCultureInfo("en");', "csharp.txt"),
 ("Magnolie-Organizer-macOS-Beta/Tests/BetaCoreTests/HolidayServiceTests.swift", "final class HolidayServiceTests: XCTestCase {", "swift.txt"),
 ("Magnolie-Organizer-Android-Tablet-Beta/app/src/test/java/io/gitlab/maik3531/magnolietabletbeta/HolidayServiceTest.kt", "class HolidayServiceTest {", "kotlin.txt"),
]
for path, marker, fixture in specs:
    target=ROOT/path
    original=target.read_text(encoding="utf-8")
    assert original.count(marker)==1, path
    addition=Path(__file__).with_name(fixture).read_text(encoding="utf-8")
    target.write_text(original.replace(marker,marker+"\n"+addition,1),encoding="utf-8")
    print(path,hashlib.sha256(target.read_bytes()).hexdigest())
