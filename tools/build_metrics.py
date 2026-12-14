#!/usr/bin/env python3
"""Extracts build metrics from a Bazel build event protocol file and profile.

  tools/build_metrics.py --bep bep.json --profile profile.json.gz \
      --out metrics.json --redact-bep bep.redacted.json

Pulls out build time, per-test durations and results, and cache hit counts, and
writes one flat JSON record per invocation -- the shape the dashboard charts.

Redaction
---------
A BEP file embeds the full command line, so anything passed as a flag is in it:
`--remote_header=x-buildbuddy-api-key=...` lands there verbatim, five times over.
Uploading a raw BEP as a CI artifact therefore publishes that key to anyone who
can download artifacts. --redact-bep writes a scrubbed copy to upload instead.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys

# Flag-ish `name=value` pairs whose value is a credential.
_SECRET_PATTERN = re.compile(
    r"((?:api[-_]?key|secret|token|password|passwd|auth|authorization|credential)"
    r"[-_a-z0-9]*\s*[=:]\s*)([^\s'\"]+)",
    re.IGNORECASE,
)
_REDACTED = "***REDACTED***"


def _scrub(value, literals):
    """Recursively redacts credentials from a parsed JSON value."""
    if isinstance(value, str):
        out = _SECRET_PATTERN.sub(lambda m: m.group(1) + _REDACTED, value)
        for literal in literals:
            if literal:
                out = out.replace(literal, _REDACTED)
        return out
    if isinstance(value, list):
        return [_scrub(item, literals) for item in value]
    if isinstance(value, dict):
        return {key: _scrub(item, literals) for key, item in value.items()}
    return value


def read_bep(path):
    """Yields each event in a newline-delimited BEP file."""
    with open(path, "r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                # A build killed mid-write leaves a truncated final line.
                print(
                    f"warning: {path}:{line_number}: skipping unparsable event: {exc}",
                    file=sys.stderr,
                )


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_bep(events):
    """Reduces BEP events to a metrics record."""
    record = {
        "invocation_id": None,
        "command": None,
        "bazel_version": None,
        "started_ms": None,
        "finished_ms": None,
        "success": None,
        "exit_code": None,
        "configs": [],
        "wall_time_ms": None,
        "cpu_time_ms": None,
        "analysis_phase_ms": None,
        "execution_phase_ms": None,
        "critical_path_s": None,
        "actions_executed": 0,
        "action_cache_hits": 0,
        "action_cache_misses": 0,
        "runners": {},
        "tests": [],
    }

    for event in events:
        if "started" in event:
            started = event["started"]
            record["invocation_id"] = started.get("uuid")
            record["command"] = started.get("command")
            record["bazel_version"] = started.get("buildToolVersion")
            record["started_ms"] = _int(started.get("startTimeMillis"), None)

        elif "finished" in event:
            finished = event["finished"]
            record["success"] = finished.get("overallSuccess", False)
            record["finished_ms"] = _int(finished.get("finishTimeMillis"), None)
            record["exit_code"] = (finished.get("exitCode") or {}).get("name")

        elif "optionsParsed" in event:
            # Config names are safe to keep; raw flags are not.
            record["configs"] = [
                arg.split("=", 1)[1]
                for arg in event["optionsParsed"].get("explicitCmdLine", [])
                if arg.startswith("--config=")
            ]

        elif "buildMetrics" in event:
            metrics = event["buildMetrics"]

            timing = metrics.get("timingMetrics", {})
            record["wall_time_ms"] = _int(timing.get("wallTimeInMs"), None)
            record["cpu_time_ms"] = _int(timing.get("cpuTimeInMs"), None)
            record["analysis_phase_ms"] = _int(timing.get("analysisPhaseTimeInMs"), None)
            record["execution_phase_ms"] = _int(
                timing.get("executionPhaseTimeInMs"), None
            )
            critical = timing.get("criticalPathTime")
            if isinstance(critical, str) and critical.endswith("s"):
                record["critical_path_s"] = float(critical[:-1])

            summary = metrics.get("actionSummary", {})
            record["actions_executed"] = _int(summary.get("actionsExecuted"))
            cache_stats = summary.get("actionCacheStatistics", {})
            record["action_cache_hits"] = _int(cache_stats.get("hits"))
            record["action_cache_misses"] = _int(cache_stats.get("misses"))
            # Where each action ran: "disk cache hit", "remote cache hit",
            # "linux-sandbox", "internal", and a "total".
            record["runners"] = {
                entry.get("name"): _int(entry.get("count"))
                for entry in summary.get("runnerCount", [])
                if entry.get("name")
            }

        elif "testSummary" in event:
            label = (event.get("id", {}).get("testSummary", {})).get("label")
            summary = event["testSummary"]
            start = _int(summary.get("firstStartTimeMillis"), None)
            stop = _int(summary.get("lastStopTimeMillis"), None)
            record["tests"].append(
                {
                    "label": label,
                    "status": summary.get("overallStatus"),
                    # totalRunDurationMillis is absent when every run was cached.
                    "duration_ms": _int(
                        summary.get("totalRunDurationMillis"),
                        (stop - start) if (start and stop) else 0,
                    ),
                    "run_count": _int(summary.get("totalRunCount")),
                    "cached_runs": _int(summary.get("totalNumCached")),
                    "attempts": _int(summary.get("attemptCount")),
                }
            )

    record["tests"].sort(key=lambda test: test["label"] or "")
    return record


def parse_profile(path):
    """Pulls phase durations and the critical path out of a Bazel profile."""
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as handle:
        profile = json.load(handle)

    other = profile.get("otherData", {})
    phases, critical_path = {}, []

    markers = []
    for event in profile.get("traceEvents", []):
        category = event.get("cat")
        if category == "build phase marker":
            markers.append(event)
        elif category == "critical path component":
            critical_path.append(
                {
                    "name": event.get("name"),
                    "duration_ms": round(_int(event.get("dur")) / 1000.0, 1),
                }
            )

    # Instant markers have no duration: a phase runs until the next marker.
    markers.sort(key=lambda event: _int(event.get("ts")))
    for index, marker in enumerate(markers):
        name = marker.get("name") or f"phase {index}"
        if marker.get("dur") is not None:
            duration_us = _int(marker["dur"])
        elif index + 1 < len(markers):
            duration_us = _int(markers[index + 1].get("ts")) - _int(marker.get("ts"))
        else:
            duration_us = 0
        phases[name] = round(duration_us / 1000.0, 1)

    critical_path.sort(key=lambda item: item["duration_ms"], reverse=True)
    return {
        "bazel_version": other.get("bazel_version"),
        "build_id": other.get("build_id"),
        "date": other.get("date"),
        "phases_ms": phases,
        "critical_path": critical_path[:10],
    }


def summarize(record):
    """Adds the derived fields the dashboard plots."""
    tests = record.get("tests", [])
    record["tests_total"] = len(tests)
    record["tests_passed"] = sum(1 for t in tests if t["status"] == "PASSED")
    record["tests_failed"] = sum(
        1 for t in tests if t["status"] not in ("PASSED", None)
    )
    record["test_duration_ms"] = sum(t["duration_ms"] for t in tests)

    runners = record.get("runners", {})
    record["cache_hits"] = sum(
        count for name, count in runners.items() if "cache hit" in name
    )
    # "total" is a roll-up, and "internal" actions are bookkeeping Bazel never
    # caches, so neither belongs in a hit rate.
    cacheable = sum(
        count
        for name, count in runners.items()
        if name not in ("total", "internal")
    )
    record["cacheable_actions"] = cacheable
    record["cache_hit_rate"] = (
        round(record["cache_hits"] / cacheable, 4) if cacheable else None
    )

    if record.get("started_ms") and record.get("finished_ms"):
        record["elapsed_ms"] = record["finished_ms"] - record["started_ms"]
    else:
        record["elapsed_ms"] = record.get("wall_time_ms")
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bep", required=True, help="build event json file")
    parser.add_argument("--profile", help="profile.json.gz from --profile")
    parser.add_argument("--out", help="where to write the metrics JSON (default stdout)")
    parser.add_argument(
        "--redact-bep",
        help="write a credential-scrubbed copy of the BEP here, safe to upload",
    )
    parser.add_argument(
        "--secret-env",
        action="append",
        default=[],
        help="env var whose literal value must be scrubbed; repeatable",
    )
    parser.add_argument("--commit", help="git sha to tag the record with")
    parser.add_argument("--branch", help="git branch to tag the record with")
    parser.add_argument("--run-id", help="CI run id to tag the record with")
    parser.add_argument("--job", help="CI job name to tag the record with")
    args = parser.parse_args(argv)

    record = summarize(parse_bep(read_bep(args.bep)))

    if args.profile:
        if os.path.exists(args.profile):
            record["profile"] = parse_profile(args.profile)
        else:
            print(f"warning: no profile at {args.profile}", file=sys.stderr)

    for field in ("commit", "branch", "run_id", "job"):
        value = getattr(args, field.replace("-", "_"))
        if value:
            record[field] = value

    # Default to the key this repo actually uses, plus anything asked for.
    secret_names = args.secret_env or ["BUILDBUDDY_API_KEY"]
    literals = [os.environ.get(name, "") for name in secret_names]

    if args.redact_bep:
        with open(args.redact_bep, "w", encoding="utf-8") as out:
            for event in read_bep(args.bep):
                out.write(json.dumps(_scrub(event, literals)) + "\n")

    payload = json.dumps(_scrub(record, literals), indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as out:
            out.write(payload + "\n")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
