from __future__ import annotations

import csv
import sys
from collections.abc import Iterator
from io import StringIO
from typing import Any

import pyarrow as pa
from app.core.catalog.registry import DatasetRegistry
from app.schemas.query import ExecutionResult
from datafusion import SessionContext, SQLOptions


class DataFusionRunner:
    def __init__(self, dataset_registry: DatasetRegistry) -> None:
        self.dataset_registry = dataset_registry

    def _build_context(self) -> SessionContext:
        ctx = SessionContext()

        for table_name in self.dataset_registry.list_tables():
            table = self.dataset_registry.get_table(table_name)
            ctx.register_record_batches(table_name, [table.to_batches()])

        return ctx

    def _collect_table(self, sql: str, row_cap: int | None = None) -> pa.Table:
        ctx = self._build_context()
        dataframe = ctx.sql(sql)
        if row_cap is not None:
            dataframe = dataframe.limit(row_cap)
        batches = dataframe.collect()

        if not batches:
            return pa.table({})

        return pa.Table.from_batches(batches)

    def stream_csv(self, sql: str) -> Iterator[str]:
        options = SQLOptions().with_allow_ddl(False).with_allow_dml(False).with_allow_statements(False)
        frame = self._build_context().sql(sql, options=options)
        stream = frame.execute_stream()
        return self._csv_chunks(frame.schema().names, stream)

    @staticmethod
    def _csv_chunks(columns, stream) -> Iterator[str]:
        buffer = StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(columns)
        yield buffer.getvalue()
        for result in stream:
            batch = result.to_pyarrow()
            buffer.seek(0)
            buffer.truncate()
            writer.writerows(zip(*(column.to_pylist() for column in batch.columns), strict=True))
            yield buffer.getvalue()

    def run_table(self, sql: str) -> pa.Table:
        return self._collect_table(sql)

    def explain(self, sql: str, verbose: bool = True) -> list[dict[str, Any]]:
        explain_sql = f"EXPLAIN {'VERBOSE ' if verbose else ''}{sql}"
        table = self._collect_table(explain_sql)

        if table.num_rows == 0:
            return []

        return table.to_pylist()

    def run(
        self,
        sql: str,
        limit: int | None = None,
        offset: int = 0,
    ) -> ExecutionResult:
        # Keep the prefix to preserve columns on an empty page, plus one row to detect a next page.
        row_cap = None
        if limit is not None and limit > 0 and offset >= 0:
            row_cap = min(offset + limit + 1, sys.maxsize)
        result = self._collect_table(sql, row_cap=row_cap)

        total_rows = result.num_rows
        safe_offset = min(offset, total_rows)

        if limit is None:
            safe_limit = total_rows - safe_offset
        else:
            safe_limit = max(0, min(limit, total_rows - safe_offset))

        sliced = result.slice(safe_offset, safe_limit)

        return ExecutionResult(
            row_count=sliced.num_rows,
            has_more=safe_offset + safe_limit < total_rows,
            columns=list(sliced.column_names),
            rows=sliced.to_pylist(),
        )
