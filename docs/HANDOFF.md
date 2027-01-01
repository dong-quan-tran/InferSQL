# InferSQL handoff

Start with the [roadmap](../README.md#roadmap), then check the latest commit and [CI](https://github.com/dong-quan-tran/InferSQL/actions/workflows/ci.yml) on `main`. The owner prefers direct commits to `main` for approved InferSQL work. Keep this page and the roadmap current when a milestone changes.

## Current state

The execution evaluator measures six Copilot stages, records end-to-end latency and writes a Markdown summary next to each JSON result. Reports can compare category accuracy offline. Public API responses are unchanged.

- [Service timing](../backend/app/services/copilot_service.py) uses a fresh dictionary supplied by the evaluator for each question. Retry times accumulate. A blocked question only measures the intent guard.
- [Evaluator](../scripts/run_copilot_execution_eval.py) collects per-case, per-schema and overall statistics. The elapsed time stops before reference SQL runs.
- [Report renderer](../backend/app/services/copilot_report.py) checks suite, schema, IDs, questions, categories, expected validity and reference SQL before comparing. It cannot verify dataset contents or model settings.
- [Tests](../backend/tests/test_execution_telemetry.py) cover repairs, blocked queries, execution errors, saved reports and comparison exit codes.

## Reproduce the checks

Follow the [setup instructions](../README.md#quick-start). From the repository root with the virtual environment active, run the following offline checks.

```bash
cd backend
python -m pytest -q
python ../scripts/run_copilot_execution_eval.py --check-fixtures
python ../scripts/run_copilot_execution_eval.py --suite expanded --check-fixtures
BASE=benchmarks/baselines/copilot_execution_eval_33_case_baseline.json
python ../scripts/run_copilot_execution_eval.py --report "$BASE"
```

At this milestone 217 backend tests, 108 reference queries across 133 cases, the frontend build and both Chromium tests passed. Tests used a fake provider and the real query engine. The saved 33-case result predates stage timing. There is no new live model score.

## Next task — measure run-to-run variation

1. On a host running Ollama with `llama3.1:8b`, run the command below from `backend/` at least three times on the same revision. Record model version, hardware and whether the model was warm.
2. Compare each output with the [saved baseline](../README.md#timing-and-comparing-runs). Keep raw JSON local because it includes questions, SQL and rows.
3. Extend the offline reporter to summarize category pass counts, cases that switch outcome, and the range of median and p95 stage times across compatible files. Test incompatible inputs and missing stages before comparing schema selectors.

```bash
OLLAMA_MODEL=llama3.1:8b python ../scripts/run_copilot_execution_eval.py --suite baseline --provider ollama
```

Use the reported artifact paths in `backend/artifacts/eval/`. A live run with failed cases still writes results and exits with 1. Review failures before updating any baseline.
