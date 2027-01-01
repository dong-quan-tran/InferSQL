import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from app.core.exceptions import InternalServerError
from app.schemas.copilot import CopilotSqlCandidate
from app.services.copilot_report import render_report
from app.services.copilot_service import CopilotService


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import run_copilot_execution_eval

    return run_copilot_execution_eval


class Provider:
    provider_name = "fake"
    model_name = "test"

    def __init__(self, *sql):
        self.sql = iter(sql)

    def generate_sql_candidate(self, **kwargs):
        return CopilotSqlCandidate(sql=next(self.sql))


def test_retry_and_blocked_stages_are_isolated(runner, monkeypatch):
    clock = iter(range(30))
    monkeypatch.setattr(
        "app.services.copilot_service.perf_counter", lambda: next(clock)
    )
    registry = runner.build_registry()
    query = runner.build_query_service(registry)
    case = runner.load_cases()[0]
    provider = Provider("SELECT nope FROM prices", case["reference_sql"])
    service = CopilotService(registry, runner.SafeQueryService(query), provider)
    row = runner.evaluate_case(case, service, query)
    assert row["passed"] and row["repaired"]
    assert row["stage_ms"] == {
        "intent_guard": 1000,
        "schema_selection": 1000,
        "schema_context": 1000,
        "generation": 2000,
        "validation": 2000,
        "execution": 1000,
    }
    blocked = runner.evaluate_case(
        dict(case, question="Delete all rows from prices", expected_valid=False),
        service,
        query,
    )
    assert blocked["stage_ms"] == {"intent_guard": 1000}
    summary = runner.build_summary([row, blocked])
    assert summary["stage_ms"]["generation"] == {
        "count": 1,
        "median": 2000,
        "p95": 2000,
    }
    assert summary["stage_ms"]["intent_guard"]["count"] == 2


def test_failed_execution_keeps_timings(runner, monkeypatch):
    registry = runner.build_registry()
    query = runner.build_query_service(registry)
    case = runner.load_cases()[0]
    service = CopilotService(
        registry, runner.SafeQueryService(query), Provider(case["reference_sql"])
    )

    def fail(**kwargs):
        raise InternalServerError("execution failed")

    monkeypatch.setattr(query, "execute", fail)
    result = runner.evaluate_case(case, service, query)
    assert not result["passed"]
    assert result["stage_ms"]["execution"] >= 0


def test_compare_saved_baseline(runner):
    path = (
        runner.BACKEND_ROOT
        / "benchmarks/baselines/copilot_execution_eval_33_case_baseline.json"
    )
    baseline = json.loads(path.read_text())
    current = deepcopy(baseline)
    current["results"][0]["passed"] = False
    current["summary"] = runner.build_summary(current["results"])
    report, drops = render_report(current, baseline)
    assert drops == ["simple_select"]
    assert "5/6 | 6/6" in report
    assert "Stage" not in report
    current["results"][0]["question"] = "different question"
    with pytest.raises(ValueError, match="case definitions"):
        render_report(current, baseline)


def test_write_report_and_replay_offline(runner, monkeypatch, tmp_path, capsys):
    case = runner.load_cases()[0]
    monkeypatch.setattr(runner, "ARTIFACT_DIR", tmp_path)
    monkeypatch.setattr(
        runner, "load_suite", lambda _: [{"name": "finance", "cases": [case]}]
    )
    monkeypatch.setattr(
        runner, "build_eval_provider", lambda _: Provider(case["reference_sql"])
    )
    monkeypatch.setattr(sys, "argv", ["eval"])
    assert runner.main() == 0
    capsys.readouterr()
    (path,) = tmp_path.glob("*.json")
    report = path.with_suffix(".md").read_text()
    assert "generation | 1" in report and case["question"] not in report
    monkeypatch.setattr(
        runner, "build_eval_provider", lambda _: pytest.fail("provider called")
    )
    monkeypatch.setattr(sys, "argv", ["eval", "--report", str(path)])
    assert runner.main() == 0
    assert capsys.readouterr().out == report


def test_compare_exit_status(runner, monkeypatch, tmp_path, capsys):
    path = (
        runner.BACKEND_ROOT
        / "benchmarks/baselines/copilot_execution_eval_33_case_baseline.json"
    )
    payload = json.loads(path.read_text())
    candidate = tmp_path / "candidate.json"
    monkeypatch.setattr(
        sys, "argv", ["eval", "--report", str(candidate), "--compare", str(path)]
    )
    candidate.write_text(json.dumps(payload))
    assert runner.main() == 0
    payload["results"][0]["passed"] = False
    payload["summary"] = runner.build_summary(payload["results"])
    candidate.write_text(json.dumps(payload))
    assert runner.main() == 1
    assert "Regressed categories: simple_select" in capsys.readouterr().out
