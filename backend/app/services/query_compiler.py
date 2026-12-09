from __future__ import annotations

from dataclasses import dataclass

from sqlglot import exp

from app.core.engine.parser import QueryParser
from app.core.engine.physical_planner import PhysicalPlanner
from app.schemas.query import PlanNode


@dataclass
class CompiledQuery:
    normalized_sql: str
    logical_plan: PlanNode
    physical_plan: PlanNode


class QueryCompiler:
    def __init__(
        self,
        query_parser: QueryParser,
        physical_planner: PhysicalPlanner,
    ) -> None:
        self.query_parser = query_parser
        self.physical_planner = physical_planner

    def compile(self, sql: str, *, expression: exp.Expression | None = None) -> CompiledQuery:
        normalized_sql = " ".join(sql.strip().split())
        logical_plan = self.query_parser.build_logical_plan(
            normalized_sql if expression is None else expression
        )
        physical_plan = self.physical_planner.build(logical_plan)

        return CompiledQuery(
            normalized_sql=normalized_sql,
            logical_plan=logical_plan,
            physical_plan=physical_plan,
        )