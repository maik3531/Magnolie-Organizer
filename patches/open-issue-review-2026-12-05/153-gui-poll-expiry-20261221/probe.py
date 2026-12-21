"""Local characterization of verbatim poll_events bodies (synthetic clock/host).
No actual product IPC, no device access. Main and release excerpts tested separately.
"""
from collections import namedtuple
from contextlib import nullcontext
import hashlib
import textwrap
import unittest
from types import SimpleNamespace

MAIN = '''                elif operation == "poll_events":
                    subscriber = arguments.get("subscriber")
                    if subscriber:
                        with self._event_condition:
                            previous = self._gui_subscribers.get(
                                subscriber, (0, False, False))
                            if previous[0] <= time.monotonic():
                                self._gui_actor_books.pop(subscriber, None)
                            self._gui_subscribers[subscriber] = (
                                time.monotonic() + 35, previous[1], previous[2])
                    result = self._poll_events(arguments["after"],
                                               float(arguments.get("timeout", 20)))
'''
RELEASE = '''                elif operation == "poll_events":
                    subscriber = arguments.get("subscriber")
                    if subscriber:
                        with self._event_condition:
                            previous = self._gui_lease_for_peer(subscriber, pid)
                            now = time.monotonic()
                            if previous is None or previous.deadline <= now:
                                self._drop_gui_book(subscriber)
                            self._gui_subscribers[subscriber] = (
                                _GuiSubscriberLease(pid, now + 35, previous.visible, previous.ready)
                                if previous else _GuiSubscriberLease(pid, now + 35))
                    result = self._poll_events(arguments["after"],
                                                float(arguments.get("timeout", 20)))
                    if arguments.get("book_witness") is True:
                        result["connection_book_required"] = self._connection_book_required(subscriber, pid)
'''
CANDIDATE = MAIN.replace('''                            if previous[0] <= time.monotonic():
                                self._gui_actor_books.pop(subscriber, None)
                            self._gui_subscribers[subscriber] = (
                                time.monotonic() + 35, previous[1], previous[2])''', '''                            now = time.monotonic()
                            if previous[0] <= now:
                                self._gui_actor_books.pop(subscriber, None)
                                previous = (0, False, False)
                            self._gui_subscribers[subscriber] = (
                                now + 35, previous[1], previous[2])''')
assert CANDIDATE != MAIN
Lease = namedtuple('Lease', 'pid deadline visible ready', defaults=(False, False))

class Host:
    def __init__(self, release, deadline, visible, ready):
        self._event_condition = nullcontext()
        self._gui_subscribers = {} if deadline is None else {'a': Lease(1, deadline, visible, ready) if release else (deadline, visible, ready)}
        self._gui_actor_books = {} if deadline is None else {'a': 'synthetic-book'}
        self._gui_subscribers['b'] = Lease(1, 150, False, False) if release else (150, False, False)
    def _gui_lease_for_peer(self, subscriber, pid):
        lease = self._gui_subscribers.get(subscriber)
        if lease is not None and lease.pid != pid:
            raise ValueError('wrong peer')
        return lease
    def _drop_gui_book(self, subscriber):
        self._gui_actor_books.pop(subscriber, None)
    def _poll_events(self, after, timeout):
        return {'cursor': after, 'events': []}


def run(body, deadline, visible, ready, release=False):
    host = Host(release, deadline, visible, ready)
    source = textwrap.dedent(body).replace('elif operation', 'if operation', 1)
    namespace = dict(self=host, arguments={'subscriber': 'a', 'after': 4, 'timeout': 0}, operation='poll_events', pid=1, time=SimpleNamespace(monotonic=lambda: 100), _GuiSubscriberLease=Lease)
    exec(compile(source, '<poll_events excerpt>', 'exec'), namespace)
    lease = host._gui_subscribers['a']
    values = (lease.deadline, lease.visible, lease.ready) if release else lease
    assert namespace['result'] == {'cursor': 4, 'events': []}
    assert host._gui_subscribers['b'] == (Lease(1, 150, False, False) if release else (150, False, False))
    return values, 'a' in host._gui_actor_books

class Probe(unittest.TestCase):
    def test_baseline_reproduces_stale_grants(self):
        for release, source in ((False, MAIN), (True, RELEASE)):
            for deadline in (99, 100):
                for visible, ready in ((True, True), (False, True), (True, False)):
                    with self.subTest(release=release, deadline=deadline, visible=visible, ready=ready):
                        self.assertEqual(run(source, deadline, visible, ready, release), ((135, visible, ready), False))
    def test_candidate_clears_expired_grants(self):
        for deadline in (99, 100):
            for visible, ready in ((True, True), (False, True), (True, False), (False, False)):
                with self.subTest(deadline=deadline, visible=visible, ready=ready):
                    self.assertEqual(run(CANDIDATE, deadline, visible, ready), ((135, False, False), False))
    def test_live_grants_are_unchanged(self):
        for visible, ready in ((True, True), (False, True), (True, False), (False, False)):
            for source in (MAIN, CANDIDATE):
                with self.subTest(visible=visible, ready=ready, candidate=source==CANDIDATE):
                    self.assertEqual(run(source, 101, visible, ready), ((135, visible, ready), True))
    def test_missing_lease_is_unprivileged(self):
        for source in (MAIN, CANDIDATE):
            self.assertEqual(run(source, None, False, False), ((135, False, False), False))

if __name__ == '__main__':
    for name in ('MAIN', 'RELEASE', 'CANDIDATE'):
        print(name, hashlib.sha256(globals()[name].encode()).hexdigest(), flush=True)
    unittest.main(verbosity=2)
