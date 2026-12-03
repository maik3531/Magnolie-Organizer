"""Add an isolated test adapter to the disposable checkout only."""
import hashlib
from pathlib import Path
import shutil
import sys

root = Path(sys.argv[1]).resolve()
source = Path(__file__).with_name("ScotlandNativeOdsTests.cs")
target = root / "magnolie-organizer-windows/tests/ScotlandNativeOdsTests.cs"
program = target.with_name("Program.cs")
assert not target.exists()
original = program.read_bytes()
needle = b"return await runner.RunAsync(args.Length == 0 ? null : string.Join(' ', args));"
assert original.count(needle) == 1
program.write_bytes(original.replace(needle, b'runner.Add("Scotland native ODS follow-up", ScotlandNativeOdsTests.RunAsync);\n' + needle))
shutil.copyfile(source, target)
print("Disposable test adapter SHA256", hashlib.sha256(source.read_bytes()).hexdigest())
print("Program.cs original SHA256", hashlib.sha256(original).hexdigest())
print("Program.cs adapted SHA256", hashlib.sha256(program.read_bytes()).hexdigest())
