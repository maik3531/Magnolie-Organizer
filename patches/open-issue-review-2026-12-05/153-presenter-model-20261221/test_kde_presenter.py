import unittest
from magnolie_kde_presenter import PresenterTarget


class PresenterTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.allowed = True
        self.owner, self.foreign = object(), object()
        self.target = PresenterTarget(clock=lambda: self.now)
        self.target.arm(self.owner, lambda: self.allowed, 2.0)

    def move(self, dx=0.1, dy=0.1):
        return self.target.accept(self.owner, {'dx': dx, 'dy': dy})

    def test_idle_hidden(self):
        self.assertIsNone(self.target.position(self.owner))

    def test_normalized_aspect(self):
        self.assertTrue(self.move())
        self.assertEqual(self.target.position(self.owner), (0.6, 0.7))

    def test_clamp(self):
        self.move(1, -1)
        self.assertEqual(self.target.position(self.owner), (1.0, 0.0))

    def test_accumulate(self):
        self.move(0.25, 0)
        self.move(-0.25, 0)
        self.assertEqual(self.target.position(self.owner), (0.5, 0.5))

    def test_stop_and_recenter(self):
        self.move(1, 1)
        self.assertTrue(self.target.accept(self.owner, {'stop': True}))
        self.assertIsNone(self.target.position(self.owner))
        self.move(0, 0)
        self.assertEqual(self.target.position(self.owner), (0.5, 0.5))

    def test_expiry_exact_boundary(self):
        self.move()
        self.now += 0.49
        self.assertIsNotNone(self.target.position(self.owner))
        self.now = 10.5
        self.assertIsNone(self.target.position(self.owner))

    def test_expiry_before_next_packet(self):
        self.move(1, 1)
        self.now += 0.6
        self.move(0, 0)
        self.assertEqual(self.target.position(self.owner), (0.5, 0.5))

    def test_new_packet_extends_deadline(self):
        self.move()
        self.now += 0.4
        self.move()
        self.now += 0.2
        self.assertIsNotNone(self.target.position(self.owner))

    def test_foreign_move_and_stop(self):
        self.move()
        for body in ({'dx': 1, 'dy': 1}, {'stop': True}):
            self.assertFalse(self.target.accept(self.foreign, body))
        self.assertIsNone(self.target.position(self.foreign))
        self.assertEqual(self.target.position(self.owner), (0.6, 0.7))

    def test_permission_revoked_and_no_implicit_rearm(self):
        self.move()
        self.allowed = False
        self.assertIsNone(self.target.position(self.owner))
        self.allowed = True
        self.assertFalse(self.move())

    def test_permission_revoked_before_receive(self):
        self.move()
        self.allowed = False
        self.assertFalse(self.move())
        self.assertIsNone(self.target.position(self.owner))

    def test_disconnected_owner(self):
        self.move()
        self.assertFalse(self.target.disarm(self.foreign))
        self.assertTrue(self.target.disarm(self.owner))
        self.assertFalse(self.move())
        self.assertIsNone(self.target.position(self.owner))

    def test_owner_replacement(self):
        self.move(1, 1)
        self.target.arm(self.foreign, lambda: True, 1.0)
        self.assertFalse(self.move())
        self.assertFalse(self.target.disarm(self.owner))
        self.assertTrue(self.target.accept(self.foreign, {'dx': 0, 'dy': 0}))
        self.assertEqual(self.target.position(self.foreign), (0.5, 0.5))

    def test_invalid_packet_clears_overlay(self):
        for body in ({}, {'dx': True, 'dy': 0}, {'dx': 0, 'dy': float('nan')},
                     {'dx': 10**400, 'dy': 0}, {'stop': True, 'dx': 0},
                     {'key': 'x'}, {'dx': 0, 'dy': 2}):
            self.move()
            self.assertFalse(self.target.accept(self.owner, body))
            self.assertIsNone(self.target.position(self.owner))

    def test_failed_arm_clears_previous_owner(self):
        self.move()
        with self.assertRaises(ValueError):
            self.target.arm(self.foreign, lambda: False, 1.0)
        self.assertFalse(self.move())

    def test_permission_exception_fail_closed(self):
        def permission():
            if not self.allowed:
                raise RuntimeError('lost permission')
            return True
        self.target.arm(self.owner, permission, 2.0)
        self.move()
        self.allowed = False
        self.assertIsNone(self.target.position(self.owner))

    def test_invalid_aspect(self):
        for aspect in (0, -1, float('nan'), float('inf'), True, 10**400):
            with self.assertRaises(ValueError):
                self.target.arm(self.owner, lambda: True, aspect)


if __name__ == '__main__':
    unittest.main()
