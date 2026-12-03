#!/usr/bin/env python3
"""Refs #897: measure broker prefix relocation, not an installed AppImage test."""
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def worker(library, prefix):
    lib = C.CDLL(str(library))
    def bind(name, result, *args):
        fn = getattr(lib, name)
        fn.restype = result
        fn.argtypes = list(args)
        return fn
    ptr, string = C.c_void_p, C.c_char_p
    version = bind('enchant_get_version', string)().decode()
    get_prefix = bind('enchant_get_prefix_dir', ptr)
    def current_prefix():
        p = get_prefix()
        if not p:
            raise RuntimeError('No prefix returned')
        try:
            return os.fsdecode(C.string_at(p))
        finally:
            libc = C.CDLL(None)
            libc.free.argtypes = [ptr]
            libc.free.restype = None
            libc.free(p)
    before = current_prefix()
    if prefix is not None:
        bind('enchant_set_prefix_dir', None, string)(os.fsencode(prefix))
    after = current_prefix()
    broker = bind('enchant_broker_init', ptr)()
    if not broker:
        raise RuntimeError('No broker returned')
    free_broker = bind('enchant_broker_free', None, ptr)
    providers = []
    cb_type = C.CFUNCTYPE(None, string, string, string, ptr)
    @cb_type
    def describe(name, description, file, data):
        providers.append({'name': os.fsdecode(name), 'file': os.fsdecode(file)})
    try:
        bind('enchant_broker_describe', None, ptr, cb_type, ptr)(broker, describe, None)
        bind('enchant_broker_set_ordering', None, ptr, string, string)(broker, b'en_US', b'hunspell')
        dictionary = bind('enchant_broker_request_dict', ptr, ptr, string)(broker, b'en_US')
        words = None
        if dictionary:
            try:
                check = bind('enchant_dict_check', C.c_int, ptr, string, C.c_ssize_t)
                words = [check(dictionary, word, len(word)) for word in (b'dictionary', b'dictionarry')]
            finally:
                bind('enchant_broker_free_dict', None, ptr, ptr)(broker, dictionary)
        return {'version': version, 'prefixBefore': before, 'prefixAfter': after,
                'providers': providers, 'words': words}
    finally:
        free_broker(broker)


def main(library, modules, dictionaries):
    library, modules, dictionaries = (Path(p).resolve(strict=True) for p in (library, modules, dictionaries))
    library_rel = library.relative_to('/usr')
    modules_rel = modules.relative_to('/usr')
    dictionary_rel = dictionaries.relative_to('/usr')
    module_paths = sorted(modules.glob('*.so'))
    if not module_paths or not (dictionaries / 'en_US.aff').is_file() or not (dictionaries / 'en_US.dic').is_file():
        raise RuntimeError('A matched provider set and en_US dictionary are required')
    with tempfile.TemporaryDirectory(prefix='magnolie-897-') as tmp:
        root = Path(tmp)
        def run(lib, prefix):
            args = [sys.executable, __file__, '--worker', str(lib)]
            if prefix is not None:
                args.append(str(prefix))
            env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp, ENCHANT_CONFIG_DIR=tmp)
            env.pop('LD_PRELOAD', None)
            env.pop('LD_AUDIT', None)
            env['LD_LIBRARY_PATH'] = str(lib.parent)
            p = subprocess.run(args, env=env, text=True, capture_output=True, timeout=30, check=True)
            return {**json.loads(p.stdout), 'stderr': p.stderr}
        host = run(library, None)
        if host['words'] != [0, 1] or not host['providers']:
            raise RuntimeError('Host baseline cannot distinguish the two test words: ' + json.dumps(host))
        results = {'host': host}
        for mode in ('private', 'empty'):
            prefix = root / mode / 'usr'
            lib = prefix / library_rel
            lib.parent.mkdir(parents=True)
            shutil.copyfile(library, lib)
            # Keep the SONAME entry available to modules even if library resolved to its versioned file.
            (lib.parent / 'libenchant-2.so.2').symlink_to(lib.name)
            m = prefix / modules_rel
            m.mkdir(parents=True)
            if mode == 'private':
                for path in module_paths:
                    shutil.copyfile(path, m / path.name)
                dest = prefix / dictionary_rel
                dest.mkdir(parents=True)
                for name in ('en_US.aff', 'en_US.dic'):
                    shutil.copyfile(dictionaries / name, dest / name)
            result = run(lib, prefix)
            result['requestedPrefix'] = str(prefix)
            result['allModulesPrivate'] = all(Path(p['file']).resolve().is_relative_to(m) for p in result['providers'])
            results[mode] = result
        private, empty = results['private'], results['empty']
        supported = (private['prefixAfter'] == private['requestedPrefix'] and bool(private['providers'])
                     and private['allModulesPrivate'] and private['words'] == [0, 1]
                     and empty['prefixAfter'] == empty['requestedPrefix'] and not empty['providers'] and empty['words'] is None)
        print(json.dumps({'librarySha256': digest(library), 'providerSha256': {p.name: digest(p) for p in module_paths},
                          'privateRelocationVerified': supported, **results}, indent=2))
        # A false result is a measured incompatibility, not a passing relocation test.
        return 0 if supported else 3


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == '--worker':
        print(json.dumps(worker(Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) == 4 else None)))
    elif len(sys.argv) == 4:
        sys.exit(main(*sys.argv[1:]))
    else:
        sys.exit('Usage: enchant_relocation_probe.py LIBRARY PROVIDER_DIR DICTIONARY_DIR')
