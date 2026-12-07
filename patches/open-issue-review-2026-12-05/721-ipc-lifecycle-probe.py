#!/usr/bin/env python3
"""Exercise the unmodified #721 receiver protocol with actual POSIX pipes, not AirPlay.
Usage: python3 721-ipc-lifecycle-probe.py /path/to/Receiver
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

root = Path(sys.argv[1]).resolve()
expected = {'receiver_protocol.cpp': 'a8a899757a780edcbe977060cd2b7366f055febb',
            'receiver_protocol.h': '46b8efedb0755b867d9b8d1f4fc5c9c393d939cc'}
for name, sha in expected.items():
    data = (root / name).read_bytes()
    assert hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest() == sha, name
    print(f'BLOB {name} {sha}', flush=True)

harness = r'''
#include "receiver_protocol.h"
#include <csignal>
#include <string>
#include <unistd.h>
int main(int argc, char **argv) {
    if (argc != 2 || !magnolie_receiver_initialize()) return 70;
    std::string mode(argv[1]);
    static int a, v, v2;
    if (mode == "before_ready") {
        magnolie_receiver_connection_opened(); magnolie_receiver_pin("0042");
        magnolie_receiver_connection_closed();
        magnolie_receiver_media(1, &v); magnolie_receiver_stream_ended(1, &v);
        magnolie_receiver_ready();
    } else if (mode == "before_ready_audio") {
        magnolie_receiver_media(0, &a); magnolie_receiver_media(1, &v);
        magnolie_receiver_stream_ended(1, &v); magnolie_receiver_ready();
        magnolie_receiver_stream_ended(0, &a);
    } else if (mode == "restart_stream") {
        magnolie_receiver_ready(); magnolie_receiver_media(1, &v);
        magnolie_receiver_stream_ended(1, &v); magnolie_receiver_media(1, &v);
        magnolie_receiver_media(1, &v2); magnolie_receiver_stream_ended(1, &v);
        magnolie_receiver_stream_ended(1, &v2);
    } else if (mode == "terminal") {
        magnolie_receiver_ready(); magnolie_receiver_media(1, &v);
        magnolie_receiver_error("media_runtime"); magnolie_receiver_pin("1234");
        magnolie_receiver_media(0, &a); magnolie_receiver_stream_ended(1, &v);
        magnolie_receiver_error("network_start"); magnolie_receiver_ready();
    } else if (mode == "overflow") {
        magnolie_receiver_ready(); static int streams[17];
        for (auto &stream : streams) magnolie_receiver_media(1, &stream);
    } else if (mode == "full") {
        magnolie_receiver_ready();
        for (;;) magnolie_receiver_pin("0042");
    } else if (mode == "broken") {
        magnolie_receiver_ready(); usleep(300000);
        magnolie_receiver_pin("0042");
    } else if (mode == "eof") {
        signal(SIGTERM, SIG_IGN); magnolie_receiver_ready();
        for (;;) pause();
    } else return 99;
    return 0;
}
'''

def frame_names(data):
    return [x['event'] + (':' + x['code'] if 'code' in x else '')
            for x in map(json.loads, data.splitlines())]

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / 'probe.cpp').write_text(harness)
    exe = tmp / 'probe'
    subprocess.run(['c++', '-std=c++11', '-pthread', '-Wall', '-Wextra', '-Werror',
                    '-I', str(root), str(root / 'receiver_protocol.cpp'),
                    str(tmp / 'probe.cpp'), '-o', str(exe)], check=True)
    def start(mode):
        return subprocess.Popen([str(exe), mode], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    checks = [
        ('before_ready', 0, ['ready']),
        ('before_ready_audio', 0, ['ready', 'audio', 'disconnected']),
        ('restart_stream', 0, ['ready', 'video', 'disconnected', 'video', 'disconnected']),
        ('terminal', 0, ['ready', 'video', 'error:media_runtime']),
        ('overflow', 70, ['ready', 'video', 'error:receiver_internal']),
    ]
    count = 0
    for mode, expected_code, expected_frames in checks:
        with start(mode) as p:
            code = p.wait(timeout=5)
            frames = frame_names(p.stdout.read())
            assert (code, frames) == (expected_code, expected_frames), (mode, code, frames)
        print(f'PASS {mode}: exit={code}, {frames}', flush=True)
        count += 1
    with start('full') as p:
        t = time.monotonic()
        code = p.wait(timeout=5)  # intentionally no stdout reader until exit
        elapsed = time.monotonic() - t
        frames = frame_names(p.stdout.read())
        assert code == 70 and frames[0] == 'ready' and len(frames) > 1
    print(f'PASS full: exit={code}, complete_frames={len(frames)}, elapsed={elapsed:.3f}s', flush=True)
    count += 1
    with start('broken') as p:
        assert frame_names(p.stdout.readline()) == ['ready']
        p.stdout.close()
        code = p.wait(timeout=5)
        assert code == 70
    print(f'PASS broken: exit={code}', flush=True)
    count += 1
    with start('eof') as p:
        assert frame_names(p.stdout.readline()) == ['ready']
        t = time.monotonic(); p.stdin.close()
        code = p.wait(timeout=5); elapsed = time.monotonic() - t
        assert code == 0 and 2.5 <= elapsed < 5
    print(f'PASS eof: exit={code}, elapsed={elapsed:.3f}s', flush=True)
    count += 1
    print(f'{count}/8 PASS (Linux POSIX process/IPC only)')
