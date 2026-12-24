import pathlib,sys,subprocess
source=pathlib.Path(sys.argv[1]); expect=sys.argv[2]; dest=pathlib.Path(sys.argv[3]); assert subprocess.check_output(['git','hash-object',str(source)],text=True).strip()==expect
s=source.read_text(); prefix=s.split('    private static func integer(',1)[0]; assert 'private static func checkNumbers(' in prefix
# only the original numeric methods, same-file wrapper to access private scanner
prefix+='    static func probe(_ bytes: Data, exactBook: Bool) throws { try checkNumbers(bytes, exactBook: exactBook) }\n}\n'; dest.write_text(prefix)
