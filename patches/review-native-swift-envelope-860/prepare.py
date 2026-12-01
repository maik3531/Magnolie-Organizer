"""Refs #860: extract the existing Mac host's successful response builder verbatim."""
from pathlib import Path
import sys
host = Path("Magnolie-Organizer-macOS-Beta/Sources/MacBeta/main.swift").read_text()
a = '                    response = ["feiertage": result.entries.map { $0.organizerValue }'
b = '                } catch { response = ["fehler": error.localizedDescription] }'
c = '                if let id = holidayRequestID { response["requestId"] = id }'
assert host.count(a)==host.count(b)==host.count(c)==1
start=host.index(a); stop=host.index(b,start)
assert start<stop<host.index(c)
assignment=host[start:stop] + c
template=Path("patches/review-native-swift-envelope-860/Probe.swift").read_text()
anchor="            // HOST_ENVELOPE_ASSIGNMENT"
assert template.count(anchor)==1
Path(sys.argv[1]).write_text(template.replace(anchor,assignment))
print("Host response assignment and correlation copied verbatim:")
print(assignment)
