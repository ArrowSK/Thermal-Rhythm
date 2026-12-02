"""Tests for the pure decision engine."""
import unittest

from custom_components.thermal_rhythm.engine import reference_target


class ReferenceTargetTests(unittest.TestCase):
    def test_reference(self):
        self.assertEqual(reference_target(21, 5, 30).target, 21)

    def test_limits(self):
        self.assertEqual(reference_target(3, 5, 30).target, 5)
        self.assertEqual(reference_target(35, 5, 30).target, 30)
        self.assertEqual(reference_target(35, 5, 30).reason, "device_limit")

    def test_step_rounding(self):
        self.assertEqual(reference_target(21.3, 5, 30, 0.5).target, 21.5)
        self.assertEqual(reference_target(21.25, 5, 30, 0.5).target, 21.5)
        self.assertEqual(reference_target(21, 5.2, 30, 0.5).target, 21.2)

    def test_nonaligned_maximum(self):
        self.assertEqual(reference_target(30, 5, 29.8, 0.5).target, 29.5)

    def test_fahrenheit(self):
        self.assertEqual(reference_target(70.2, 41, 86, 1).target, 70)

    def test_unavailable(self):
        self.assertIsNone(reference_target(21, 5, 30, available=False).target)

    def test_invalid_inputs(self):
        for value in (None, float("nan"), float("inf"), True, "unknown"):
            with self.subTest(value=value):
                self.assertIsNone(reference_target(value, 5, 30).target)
        self.assertIsNone(reference_target(21, 30, 5).target)
        self.assertIsNone(reference_target(21, None, 30).target)

    def test_invalid_step(self):
        for step in (0, -1, float("nan"), "unknown", True):
            with self.subTest(step=step):
                self.assertIsNone(reference_target(21, 5, 30, step).target)

    def test_bounds_invariant(self):
        for i in range(-100, 401):
            target = reference_target(i / 10, 5.2, 29.8, 0.5).target
            self.assertGreaterEqual(target, 5.2)
            self.assertLessEqual(target, 29.8)


if __name__ == "__main__":
    unittest.main()
