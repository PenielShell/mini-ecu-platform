"""End-to-end test for //app:main.

Runs the real compiled binary as a subprocess against a sample input file and
checks what it writes to stdout. Nothing here links against the sensor library,
so this covers argument handling, file parsing, formatting and exit codes --
the wiring that unit tests on individual functions cannot reach.
"""

import os
import subprocess
import unittest

from python.runfiles import runfiles

_MODULE = "mini_ecu_platform"


def _runfile(relative_path):
    """Resolves a path shipped in this test's `data` to a real filesystem path."""
    resolver = runfiles.Create()
    if resolver is None:
        raise RuntimeError("no runfiles: this test must be run by Bazel")
    located = resolver.Rlocation(
        f"{_MODULE}/{relative_path}", resolver.CurrentRepository()
    )
    if located is None or not os.path.exists(located):
        raise FileNotFoundError(f"{relative_path} is missing from the runfiles")
    return located


class AppIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = _runfile("app/main")
        cls.samples = _runfile("tests/testdata/samples.txt")

    def run_app(self, *args):
        return subprocess.run(
            [self.binary, *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def parsed_rows(self, stdout):
        """Splits the table into (raw, volts, celsius, status) tuples."""
        lines = stdout.strip().splitlines()
        self.assertEqual(lines[0].split(), ["raw", "volts", "celsius", "status"])
        rows = []
        for line in lines[1:]:
            raw, volts, celsius, status = line.split()
            rows.append((int(raw), float(volts), float(celsius), status))
        return rows

    def test_exits_zero_and_emits_a_row_per_sample(self):
        result = self.run_app(self.samples)

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(result.stderr, "")

        rows = self.parsed_rows(result.stdout)
        # The 9 counts in samples.txt; comments and blank lines are skipped.
        self.assertEqual(
            [row[0] for row in rows],
            [0, 17, 512, 1024, 2048, 3072, 4078, 4095],
        )

    def test_converts_each_sample_correctly(self):
        rows = self.parsed_rows(self.run_app(self.samples).stdout)
        by_raw = {row[0]: row for row in rows}

        # Guard bands are reported as wiring faults, pinned to the span ends.
        self.assertEqual(by_raw[0][3], "SHORT_TO_GROUND")
        self.assertAlmostEqual(by_raw[0][2], -40.0, places=2)
        self.assertEqual(by_raw[4095][3], "SHORT_TO_SUPPLY")
        self.assertAlmostEqual(by_raw[4095][2], 150.0, places=2)

        # Mid scale sits mid span, at half the reference voltage.
        self.assertEqual(by_raw[2048][3], "OK")
        self.assertAlmostEqual(by_raw[2048][1], 2.501, places=3)
        self.assertAlmostEqual(by_raw[2048][2], 55.02, places=2)

        # Counts just inside the guard bands are good readings.
        for raw in (17, 4078):
            self.assertEqual(by_raw[raw][3], "OK", msg=f"raw={raw}")

    def test_temperature_rises_with_the_raw_count(self):
        rows = self.parsed_rows(self.run_app(self.samples).stdout)
        temperatures = [row[2] for row in rows]
        self.assertEqual(temperatures, sorted(temperatures))

    def test_no_argument_prints_the_demo_table(self):
        result = self.run_app()

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(len(self.parsed_rows(result.stdout)), 7)

    def test_missing_input_file_fails_cleanly(self):
        result = self.run_app("does/not/exist.txt")

        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot open input file", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_malformed_input_is_rejected(self):
        bad = os.path.join(os.environ["TEST_TMPDIR"], "bad.txt")
        with open(bad, "w", encoding="utf-8") as handle:
            handle.write("512\nnot-a-number\n")

        result = self.run_app(bad)

        self.assertEqual(result.returncode, 2)
        self.assertIn("not a number", result.stderr)

    def test_count_above_adc_max_is_rejected(self):
        too_big = os.path.join(os.environ["TEST_TMPDIR"], "too_big.txt")
        with open(too_big, "w", encoding="utf-8") as handle:
            handle.write("4096\n")

        result = self.run_app(too_big)

        self.assertEqual(result.returncode, 2)
        self.assertIn("exceeds ADC max", result.stderr)


if __name__ == "__main__":
    unittest.main()
