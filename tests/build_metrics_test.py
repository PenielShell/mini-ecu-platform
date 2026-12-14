"""Unit tests for tools/build_metrics.py.

Fixtures are trimmed copies of real Bazel 9.3.3 BEP events, so the field names
and the string-encoded integers match what Bazel actually emits.
"""

import json
import os
import tempfile
import unittest

from tools import build_metrics


def _bep(events):
    """Writes events as newline-delimited JSON and returns the path."""
    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".json", delete=False, encoding="utf-8"
    )
    for event in events:
        handle.write(json.dumps(event) + "\n")
    handle.close()
    return handle.name


STARTED = {
    "id": {"started": {}},
    "started": {
        "uuid": "abc-123",
        "startTimeMillis": "1000",
        "buildToolVersion": "9.3.3",
        "command": "test",
        "optionsDescription": "--remote_header='x-buildbuddy-api-key=SUPERSECRET'",
    },
}
FINISHED = {
    "id": {"buildFinished": {}},
    "finished": {
        "overallSuccess": True,
        "finishTimeMillis": "4000",
        "exitCode": {"name": "SUCCESS"},
    },
}


def metrics_event(runners, executed="72"):
    return {
        "id": {"buildMetrics": {}},
        "buildMetrics": {
            "timingMetrics": {
                "wallTimeInMs": "2500",
                "cpuTimeInMs": "9000",
                "analysisPhaseTimeInMs": "300",
                "executionPhaseTimeInMs": "1800",
                "criticalPathTime": "1.25s",
            },
            "actionSummary": {
                "actionsExecuted": executed,
                "runnerCount": [
                    {"name": name, "count": count} for name, count in runners
                ],
                "actionCacheStatistics": {"hits": 3, "misses": 1},
            },
        },
    }


def test_summary(label, status, duration="100", cached=1):
    return {
        "id": {"testSummary": {"label": label}},
        "testSummary": {
            "overallStatus": status,
            "totalRunDurationMillis": duration,
            "totalRunCount": 1,
            "totalNumCached": cached,
            "attemptCount": 1,
            "firstStartTimeMillis": "1500",
            "lastStopTimeMillis": "1600",
        },
    }


class ParseBepTest(unittest.TestCase):
    def parse(self, events):
        path = _bep(events)
        self.addCleanup(os.unlink, path)
        return build_metrics.summarize(
            build_metrics.parse_bep(build_metrics.read_bep(path))
        )

    def test_extracts_build_timing(self):
        record = self.parse([STARTED, metrics_event([("total", 1)]), FINISHED])

        self.assertEqual(record["invocation_id"], "abc-123")
        self.assertEqual(record["bazel_version"], "9.3.3")
        self.assertEqual(record["command"], "test")
        self.assertEqual(record["wall_time_ms"], 2500)
        self.assertEqual(record["cpu_time_ms"], 9000)
        self.assertEqual(record["analysis_phase_ms"], 300)
        self.assertEqual(record["execution_phase_ms"], 1800)
        self.assertEqual(record["critical_path_s"], 1.25)
        # finished - started, not the in-build wall time.
        self.assertEqual(record["elapsed_ms"], 3000)
        self.assertTrue(record["success"])
        self.assertEqual(record["exit_code"], "SUCCESS")

    def test_counts_cache_hits_excluding_internal_and_total(self):
        record = self.parse(
            [
                STARTED,
                metrics_event(
                    [
                        ("total", 72),
                        ("disk cache hit", 20),
                        ("remote cache hit", 15),
                        ("linux-sandbox", 5),
                        ("internal", 32),
                    ]
                ),
                FINISHED,
            ]
        )

        self.assertEqual(record["cache_hits"], 35)
        # 20 + 15 + 5: "total" is a roll-up and "internal" is never cacheable.
        self.assertEqual(record["cacheable_actions"], 40)
        self.assertEqual(record["cache_hit_rate"], 0.875)
        self.assertEqual(record["action_cache_hits"], 3)
        self.assertEqual(record["action_cache_misses"], 1)

    def test_cache_hit_rate_is_none_when_nothing_was_cacheable(self):
        record = self.parse(
            [STARTED, metrics_event([("total", 1), ("internal", 1)]), FINISHED]
        )

        self.assertEqual(record["cacheable_actions"], 0)
        self.assertIsNone(record["cache_hit_rate"])

    def test_tallies_test_results(self):
        record = self.parse(
            [
                STARTED,
                test_summary("//b:two", "FAILED", "358"),
                test_summary("//a:one", "PASSED", "728"),
                test_summary("//c:three", "PASSED", "77"),
                metrics_event([("total", 1)]),
                FINISHED,
            ]
        )

        self.assertEqual(record["tests_total"], 3)
        self.assertEqual(record["tests_passed"], 2)
        self.assertEqual(record["tests_failed"], 1)
        self.assertEqual(record["test_duration_ms"], 728 + 358 + 77)
        # Sorted by label, so a chart's series order is stable run to run.
        self.assertEqual(
            [t["label"] for t in record["tests"]], ["//a:one", "//b:two", "//c:three"]
        )

    def test_duration_falls_back_to_start_stop_when_absent(self):
        event = test_summary("//a:one", "PASSED")
        del event["testSummary"]["totalRunDurationMillis"]
        record = self.parse([STARTED, event, metrics_event([("total", 1)]), FINISHED])

        self.assertEqual(record["tests"][0]["duration_ms"], 100)

    def test_survives_a_truncated_final_event(self):
        path = _bep([STARTED, metrics_event([("total", 1)]), FINISHED])
        self.addCleanup(os.unlink, path)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write('{"id": {"progress":')  # Killed mid-write.

        record = build_metrics.summarize(
            build_metrics.parse_bep(build_metrics.read_bep(path))
        )
        self.assertEqual(record["invocation_id"], "abc-123")


class RedactionTest(unittest.TestCase):
    def test_scrubs_key_value_credentials(self):
        scrubbed = build_metrics._scrub(
            {"opts": "--remote_header='x-buildbuddy-api-key=SUPERSECRET' --copt=-Wall"},
            [],
        )
        self.assertNotIn("SUPERSECRET", scrubbed["opts"])
        # Non-secret flags survive, so the artifact stays useful.
        self.assertIn("--copt=-Wall", scrubbed["opts"])

    def test_scrubs_literal_values_even_without_a_telltale_name(self):
        scrubbed = build_metrics._scrub(
            {"args": ["--header", "hunter2", {"nested": "hunter2"}]}, ["hunter2"]
        )
        self.assertEqual(scrubbed["args"][1], "***REDACTED***")
        self.assertEqual(scrubbed["args"][2]["nested"], "***REDACTED***")

    def test_ignores_an_empty_literal(self):
        # An unset env var must not redact every character in the file.
        scrubbed = build_metrics._scrub({"a": "keep me"}, [""])
        self.assertEqual(scrubbed["a"], "keep me")

    def test_redacted_bep_round_trips_without_the_secret(self):
        source = _bep([STARTED, FINISHED])
        self.addCleanup(os.unlink, source)
        out = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        out.close()
        self.addCleanup(os.unlink, out.name)

        build_metrics.main(["--bep", source, "--redact-bep", out.name, "--out",
                            os.devnull])

        text = open(out.name, encoding="utf-8").read()
        self.assertNotIn("SUPERSECRET", text)
        # Still valid newline-delimited JSON.
        self.assertEqual(len([json.loads(l) for l in text.splitlines() if l]), 2)


if __name__ == "__main__":
    unittest.main()
