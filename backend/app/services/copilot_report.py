"""Aggregate-only Markdown reports for Copilot execution evaluations."""

from typing import Any


def _cases(payload: dict[str, Any]) -> dict:
    # The original finance artifact predates the suite and schema fields.
    cases = {
        (row.get("schema") or "finance", row["id"]): (
            row["category"],
            row["question"],
            row["expected_valid"],
            row.get("reference_sql"),
        )
        for row in payload["results"]
    }
    if not cases or len(cases) != len(payload["results"]):
        raise ValueError("Expected unique, nonempty evaluation cases")
    return cases


def render_report(
    payload: dict[str, Any], baseline: dict[str, Any] | None = None
) -> tuple[str, list[str]]:
    metadata = payload["metadata"]
    summary = payload["summary"]
    suite = metadata.get("suite", "baseline")
    latency = summary["latency_ms"]
    lines = [
        f"# Copilot execution evaluation — {suite}",
        "",
        f"{metadata['provider']} / {metadata['model']} · {metadata['timestamp_utc']}",
        "",
        (
            f"Passed {summary['passed_cases']}/{summary['total_cases']} cases. "
            f"Median {latency['median']} ms, p95 {latency['p95']} ms."
        ),
        "",
    ]
    stages = summary.get("stage_ms")
    if stages:
        lines.extend(
            ["| Stage | Cases | Median (ms) | p95 (ms) |", "|---|---:|---:|---:|"]
        )
        for name, stats in stages.items():
            lines.append(
                f"| {name} | {stats['count']} | {stats['median']} | {stats['p95']} |"
            )
        lines.append("")

    previous = None
    if baseline is not None:
        ref = baseline["metadata"]
        if ref.get("suite", "baseline") != suite or _cases(payload) != _cases(baseline):
            raise ValueError("Cannot compare different suites or case definitions")
        previous = baseline["summary"]["by_category"]
        lines.extend(
            [
                f"Baseline from {ref['provider']} / {ref['model']} · {ref['timestamp_utc']}",
                "",
            ]
        )

    regressions = []
    lines.append(
        "| Category | Passed |" + (" Baseline |" if previous is not None else "")
    )
    lines.append("|---|---:|" + ("---:|" if previous is not None else ""))
    for category, counts in sorted(summary["by_category"].items()):
        row = f"| {category} | {counts['passed']}/{counts['total']} |"
        if previous is not None:
            old = previous[category]
            if counts["total"] != old["total"]:
                raise ValueError(f"Different case counts for {category}")
            row += f" {old['passed']}/{old['total']} |"
            if counts["passed"] < old["passed"]:
                regressions.append(category)
        lines.append(row)
    if previous is not None:
        lines.extend(
            ["", "Regressed categories: " + (", ".join(regressions) or "none")]
        )
    return "\n".join(lines) + "\n", regressions
