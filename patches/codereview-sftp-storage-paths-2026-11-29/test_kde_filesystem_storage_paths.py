import importlib.util
import sys
import unittest
from pathlib import Path
source = Path(sys.argv.pop(1)) if len(sys.argv) > 1 and sys.argv[1].endswith('.py') else Path(__file__).resolve().parents[1] / 'bin/magnolie_kde_filesystem.py'
spec = importlib.util.spec_from_file_location('product', source)
fs = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fs
spec.loader.exec_module(fs)


def body(**fields):
    return dict({'ip': '203.0.113.99', 'port': 1739, 'user': 'kdeconnect', 'path': '/', 'password': 'fixture-secret'}, **fields)


class DescriptionTests(unittest.TestCase):
    def test_multiple(self):
        r = fs.description(body(multiPaths=['/storage/emulated/0', '/storage/ABCD'], pathNames=['Internal', 'SD']))
        self.assertEqual(r.storage_paths, ('/storage/emulated/0', '/storage/ABCD'))
        self.assertEqual(r.storage_names, ('Internal', 'SD'))
        self.assertEqual(r.path, '/')

    def test_single_explicit(self):
        r = fs.description(body(path='/storage/emulated/0', multiPaths=['/storage/emulated/0'], pathNames=['Internal']))
        self.assertEqual(r.storage_paths, ('/storage/emulated/0',))
        self.assertEqual(r.storage_names, ('Internal',))
        self.assertEqual(r.path, '/')

    def test_legacy(self):
        r = fs.description(body(path='/legacy'))
        self.assertEqual(r.path, '/legacy')
        self.assertEqual(r.storage_paths, ())
        self.assertEqual(r.storage_names, ())

    def test_no_names(self):
        r = fs.description(body(multiPaths=['/A', '/B']))
        self.assertEqual(r.storage_paths, ('/A', '/B'))
        self.assertEqual(r.storage_names, ())

    def test_snapshot(self):
        b = body(multiPaths=['/A'], pathNames=['A'])
        r = fs.description(b)
        b['multiPaths'][0] = '/B'; b['pathNames'][0] = 'B'
        self.assertEqual((r.storage_paths, r.storage_names), (('/A',), ('A',)))

    def test_duplicate_not_proof_of_distinct_volume(self):
        r = fs.description(body(multiPaths=['/A', '/A'], pathNames=['One', 'Two']))
        self.assertEqual(r.storage_paths, ('/A', '/A'))
        self.assertEqual(r.storage_names, ('One', 'Two'))

    def test_unchanged_uri(self):
        r = fs.description(body(multiPaths=['/A', '/B'], pathNames=['A', 'B']))
        self.assertEqual(fs.uri('192.0.2.10', r), 'sftp://kdeconnect@192.0.2.10:1739/')
        self.assertEqual(fs.uri('2001:db8::1', r), 'sftp://kdeconnect@[2001:db8::1]:1739/')

    def test_repr_no_private_metadata(self):
        r = fs.description(body(multiPaths=['/private-root'], pathNames=['private-name']))
        for value in ('fixture-secret', 'private-root', 'private-name'):
            self.assertNotIn(value, repr(r))

    def test_invalid(self):
        for fields in ({'multiPaths': []}, {'multiPaths': ['/A/../B']}, {'multiPaths': ['/A'] * 65},
                       {'pathNames': ['A']}, {'multiPaths': ['/A'], 'pathNames': []},
                       {'multiPaths': ['/A'], 'pathNames': ['bad\nname']}, {'multiPaths': ['/A'], 'pathNames': [1]},
                       {'multiPaths': ['relative']}, {'multiPaths': ['/A'], 'pathNames': ['x'*257]}):
            with self.subTest(fields=fields), self.assertRaises(fs.FilesystemError): fs.description(body(**fields))

    def test_mount_identity_unchanged(self):
        self.assertEqual(fs.description(body(multiPaths=['/A'])), fs.description(body(multiPaths=['/B'])))

if __name__ == '__main__': unittest.main(verbosity=2)
