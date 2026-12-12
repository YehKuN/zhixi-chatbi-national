"""DuckDB 文件数据源：只读打开受控文件，Schema 白名单之外的对象不暴露。"""

from __future__ import annotations

import time
from contextlib import suppress
from threading import Event, Timer

import duckdb
from contracts.datasources import (
    SchemaColumnRead,
    SchemaSummaryRead,
    SchemaTableRead,
    TableDataRead,
)

from data_gateway.adapters import _table_result
from data_gateway.exceptions import DataSourceCheckError, QueryCanceledError, QueryTimeoutError
from data_gateway.types import QueryCancelToken, SourceHandle

_MAX_TABLES = 200


class DuckDbAdapter:
    """只读打开 DuckDB 文件；查询超时通过 interrupt 中断。"""

    def __init__(self, source: SourceHandle) -> None:
        self.source = source

    def inspect_schema(self) -> SchemaSummaryRead:
        try:
            connection = self._connect()
        except Exception as exc:  # noqa: BLE001 - 驱动异常统一收敛
            raise DataSourceCheckError(
                "DATASOURCE_CHECK_FAILED", "DuckDB 文件无法读取"
            ) from exc
        try:
            table_names = [
                row[0]
                for row in connection.execute(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'main' AND table_type = 'BASE TABLE' "
                    "ORDER BY table_name"
                ).fetchall()
            ]
            if not table_names:
                raise DataSourceCheckError(
                    "DATASOURCE_CHECK_FAILED", "DuckDB 文件里没有可用的数据表"
                )
            if len(table_names) > _MAX_TABLES:
                raise DataSourceCheckError(
                    "DATASOURCE_CHECK_FAILED", "数据库表数量超过检查上限"
                )
            tables = [self._read_table(connection, name) for name in table_names]
            return SchemaSummaryRead(
                datasource_id=self.source.datasource_id,
                dialect="duckdb",
                tables=tables,
            )
        finally:
            connection.close()

    def preview_table(self, table_name: str, limit: int) -> TableDataRead:
        if self.source.schema is None or table_name not in {
            table.name for table in self.source.schema.tables
        }:
            raise DataSourceCheckError("UNKNOWN_TABLE", "数据表不存在")
        connection = self._connect()
        try:
            quoted = _quote(table_name)
            return _table_result(connection.execute(f"SELECT * FROM {quoted} LIMIT ?", [limit]))
        finally:
            connection.close()

    def run_sql(
        self,
        sql: str,
        timeout_seconds: int,
        cancel_token: QueryCancelToken,
    ) -> TableDataRead:
        if cancel_token.is_cancelled():
            raise QueryCanceledError("查询已取消")
        started = time.monotonic()
        deadline = started + max(1, timeout_seconds)
        timed_out = Event()
        connection = self._connect()

        def interrupt() -> None:
            with suppress(Exception):
                connection.interrupt()

        timer = Timer(max(1, timeout_seconds), lambda: (timed_out.set(), interrupt()))
        timer.start()
        try:
            cursor = connection.execute(sql)
            return _table_result(cursor)
        except duckdb.InterruptException as exc:
            if cancel_token.is_cancelled():
                raise QueryCanceledError("查询已取消") from exc
            if timed_out.is_set() or time.monotonic() >= deadline:
                raise QueryTimeoutError("查询超时") from exc
            raise QueryTimeoutError("查询超时") from exc
        finally:
            timer.cancel()
            connection.close()

    def _connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(str(self.source.source_path), read_only=True)

    def _read_table(
        self, connection: duckdb.DuckDBPyConnection, table_name: str
    ) -> SchemaTableRead:
        quoted = _quote(table_name)
        rows = connection.execute(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = ? ORDER BY ordinal_position",
            [table_name],
        ).fetchall()
        columns = [
            SchemaColumnRead(
                name=str(row[0]),
                type=str(row[1]).upper(),
                nullable=str(row[2]).upper() == "YES",
            )
            for row in rows
        ]
        count = connection.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
        return SchemaTableRead(name=table_name, columns=columns, row_count=int(count))


def _quote(identifier: str) -> str:
    return f'"{identifier.replace(chr(34), chr(34) * 2)}"'
