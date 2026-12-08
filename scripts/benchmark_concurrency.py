"""Measure InferSQL query throughput over loopback HTTP."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import platform
import socket
import statistics
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

import httpx
import uvicorn
from app.main import app
from asgi_lifespan import LifespanManager
from benchmark_queries import (
    ROW_SIZES,
    Workload,
    build_workloads,
    seed_benchmark_datasets,
)


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


async def measure_load(
    base_url: str, workloads: list[Workload], concurrency: int, requests: int, profile: bool
) -> dict:
    durations = []
    timings: dict[str, list[float]] = defaultdict(list)
    errors: Counter[str] = Counter()
    jobs = iter(range(requests))
    params = {"debug": "true"} if profile else None
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)

    async with httpx.AsyncClient(
        base_url=base_url, limits=limits, timeout=30.0, trust_env=False
    ) as client:
        async def worker() -> None:
            for index in jobs:
                workload = workloads[index % len(workloads)]
                start = perf_counter()
                try:
                    response = await client.post(workload.endpoint, json=workload.payload, params=params)
                    response.raise_for_status()
                except httpx.HTTPStatusError as exc:
                    errors[f"HTTP {exc.response.status_code}"] += 1
                except httpx.RequestError as exc:
                    errors[type(exc).__name__] += 1
                else:
                    duration_ms = (perf_counter() - start) * 1000
                    durations.append(duration_ms)
                    if profile:
                        debug = response.json()["debug"]
                        for stage, elapsed_ms in debug["timings_ms"].items():
                            timings[stage].append(elapsed_ms)
                        timings["outside_service"].append(max(0, duration_ms - debug["total_ms"]))

        # Warm each query shape and fail early if the benchmark data is unavailable.
        for workload in workloads:
            response = await client.post(workload.endpoint, json=workload.payload, params=params)
            response.raise_for_status()

        start = perf_counter()
        await asyncio.gather(*(worker() for _ in range(concurrency)))
        elapsed = perf_counter() - start

    durations.sort()
    successes = len(durations)
    result = {
        "concurrency": concurrency,
        "requests": requests,
        "successful_requests": successes,
        "successful_requests_per_second": round(successes / elapsed, 2),
        "p50_ms": round(statistics.median(durations), 3) if durations else None,
        "p95_ms": round(durations[math.ceil(0.95 * successes) - 1], 3) if durations else None,
        "error_rate": (requests - successes) / requests,
        "errors": dict(errors),
    }
    if profile:
        result["stage_p50_ms"] = {
            stage: round(statistics.median(samples), 3) for stage, samples in timings.items()
        }
    return result


async def run_benchmark(args: argparse.Namespace) -> dict:
    started_at = datetime.now(UTC)
    workloads = [workload for workload in build_workloads() if workload.dataset_rows == args.rows]
    if args.shape:
        workloads = [workload for workload in workloads if workload.query_shape == args.shape]
    workload_groups = [[workload] for workload in workloads] if args.per_shape else [workloads]
    config = uvicorn.Config(
        app, lifespan="off", loop="asyncio", http="h11", ws="none", log_level="warning"
    )
    server = uvicorn.Server(config)

    async with LifespanManager(app):
        seed_benchmark_datasets([args.rows])
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            serving = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(10):
                    while not server.started:
                        if serving.done():
                            await serving
                            raise RuntimeError("Benchmark server stopped during startup")
                        await asyncio.sleep(0.01)
                results = []
                base_url = f"http://127.0.0.1:{port}"
                for concurrency in args.concurrency:
                    for group in workload_groups:
                        # Put the client on a separate event loop from the server.
                        result = await asyncio.to_thread(
                            asyncio.run,
                            measure_load(base_url, group, concurrency, args.requests, args.profile),
                        )
                        if args.per_shape:
                            result["query_shape"] = group[0].query_shape
                        results.append(result)
            finally:
                server.should_exit = True
                await serving

    return {
        "started_at_utc": started_at.isoformat(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "transport": "loopback HTTP, single Uvicorn worker",
        "dataset_rows_per_table": args.rows,
        "query_shapes": [workload.query_shape for workload in workloads],
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, choices=ROW_SIZES, default=1_000_000)
    parser.add_argument("--concurrency", nargs="+", type=positive_int, default=[1, 4, 8])
    parser.add_argument("--requests", type=positive_int, default=100, help="Requests per run")
    parser.add_argument("--shape", choices=sorted({item.query_shape for item in build_workloads()}))
    parser.add_argument("--per-shape", action="store_true", help="Measure each query shape separately")
    parser.add_argument("--profile", action="store_true", help="Collect server timing from debug responses")
    parser.add_argument("--output", type=Path, help="Optional path for the JSON report")
    args = parser.parse_args()
    if max(args.concurrency) > args.requests:
        parser.error("each concurrency level must be at most --requests")

    report = json.dumps(asyncio.run(run_benchmark(args)), indent=2)
    print(report)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
