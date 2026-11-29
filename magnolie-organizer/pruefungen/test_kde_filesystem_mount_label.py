"""Controlled product argument/ownership probe. No real FUSE mount or phone."""
import inspect
import io
import os
import tempfile
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric import rsa
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import magnolie_kde_filesystem as fs


class Certificate:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    def public_key(self):
        return self.key.public_key()


class Process:
    def __init__(self):
        self.stdin = io.BytesIO()
        self.status = None
    def poll(self):
        return self.status
    def terminate(self):
        self.status = 0
    def wait(self, timeout):
        return self.status


class MountLabel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cert = Certificate()
        cls.report = fs.description({'port': 2222, 'user': 'phone', 'path': '/storage', 'password': 'fixture-secret'})

    def capture(self, name, reuse=False, revoked=False):
        with tempfile.TemporaryDirectory() as root:
            b = fs.SshfsBrowser(root)
            mounts = set()
            calls = []
            shown = []
            def popen(args, **kwargs):
                calls.append((args, kwargs))
                mounts.add(args[2])
                return Process()
            def unmount(args, **kwargs):
                mounts.discard(args[-1])
            def show(path, current):
                if not current():
                    raise fs.FilesystemError('filesystem_source_changed')
                shown.append(path)
            with patch.object(b, 'available', return_value=True), patch.object(b, '_show', side_effect=show), \
                    patch.object(fs.shutil, 'which', side_effect=lambda name: '/usr/bin/' + name), \
                    patch.object(fs.os.path, 'ismount', side_effect=lambda path: path in mounts), \
                    patch.object(fs.subprocess, 'Popen', side_effect=popen), patch.object(fs.subprocess, 'run', side_effect=unmount):
                # On the original source, use the original call rather than fabricate a failure from a new signature.
                kwargs = {'device_name': name} if 'device_name' in inspect.signature(b.open).parameters else {}
                if revoked:
                    with self.assertRaises(fs.FilesystemError):
                        b.open('one', '192.0.2.1', self.report, self.cert, lambda: False, **kwargs)
                    self.assertFalse(calls)
                    return []
                self.assertTrue(b.open('one', '192.0.2.1', self.report, self.cert, lambda: True, **kwargs)['ok'])
                if reuse:
                    renamed = {'device_name': 'Renamed phone'} if kwargs else {}
                    self.assertTrue(b.open('one', '192.0.2.1', self.report, self.cert, lambda: True, **renamed)['ok'])
                    self.assertEqual(len(calls), 1)
                    self.assertEqual(shown[0], shown[1])
                args, options = calls[0]
                self.assertEqual(args[1], 'phone@192.0.2.1:/storage')
                self.assertIn('StrictHostKeyChecking=yes', args)
                self.assertNotIn('allow_other', args)
                self.assertNotIn('fixture-secret', ' '.join(args))
                self.assertEqual(options['stdin'], fs.subprocess.PIPE)
                self.assertTrue(options['start_new_session'])
                self.assertEqual(len([arg for arg in args if arg.startswith('UserKnownHostsFile=')]), 1)
                with open(b.sessions['one']['known'], 'rb') as known:
                    self.assertTrue(known.read().startswith(b'[192.0.2.1]:2222 ssh-rsa '))
                mount = b.sessions['one']['mount']
                b.close('one')
                self.assertFalse(os.path.exists(mount))
                self.assertFalse(b.sessions)
                return [arg for arg in args if arg.startswith('fsname=')]

    def test_phone_name(self):
        self.assertEqual(self.capture('Galaxy S24', reuse=True), ['fsname=Galaxy S24'])

    def test_unicode_name(self):
        self.assertEqual(self.capture('  手机 ÄÖ  '), ['fsname=手机 ÄÖ'])

    def test_no_option_injection(self):
        self.assertEqual(self.capture('Phone,allow_other\\x/=:\n\u202e'), ['fsname=Phone allow_other x'])

    def test_bounded_name(self):
        self.assertEqual(self.capture('A' * 200), ['fsname=' + 'A' * 64])

    def test_no_guessed_name(self):
        for name in (None, '', ',/\\=:\n', '📱'):
            with self.subTest(name=name):
                self.assertEqual(self.capture(name), [])

    def test_revoked(self):
        self.capture('Galaxy S24', revoked=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
