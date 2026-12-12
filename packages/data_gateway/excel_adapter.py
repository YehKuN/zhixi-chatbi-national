"""Excel（.xlsx）数据源：读取首个工作表，按 CSV 同款规则固化类型后进入 DuckDB。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import suppress
from datetime import date, datetime
from decimal import Decimal
from threading import Event, Lock, Timer

import duckdb
from contracts.datasources import (
    SchemaColumnRead,
    SchemaSummaryRead,
    SchemaTableRead,
    TableDataRead,
)
from openpyxl import load_workbook

from data_gateway.adapters import (
    _ColumnStats,
    _convert_csv_value,
    _duckdb_type,
    _quote_identifier,
    _single_dataset,
    _table_result,
    _validated_headers,
)
from data_gateway.exceptions import DataSourceCheckError, QueryCanceledError, QueryTimeoutError
from data_gateway.types import QueryCancelToken, SourceHandle

_MAX_ROWS = 500_000


class ExcelAdapter:
    """首个工作表映射为单表 dataset；空行跳过，超宽行按格式错误处理。"""

    def __init__(self, source: SourceHandle) -> None:
        self.source = source
        self._snapshot_connection: duckdb.DuckDBPyConnection | None = None
        self._snapshot_lock = Lock()

    def inspect_schema(self) -> SchemaSummaryRead:
        headers, stats, row_count = self._scan()
        return SchemaSummaryRead(
            datasource_id=self.source.datasource_id,
            dialect="duckdb",
            tables=[
                SchemaTableRead(
                    name="dataset",
                    columns=[
                        SchemaColumnRead(name=header, type=stat.schema_type, nullable=stat.nullable)
                        for header, stat in zip(headers, stats, strict=True)
                    ],
                    row_count=row_count,
                )
            ],
        )

    def preview_table(self, table_name: str, limit: int) -> TableDataRead:
        if table_name != "dataset":
            raise DataSourceCheckError("UNKNOWN_TABLE", "数据表不存在")
        connection = self._open_connection()
        try:
            return _table_result(
                connection.execute('SELECT * FROM "dataset" LIMIT ?', [limit])
            )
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
        timed_out = Event()
        if not self._snapshot_lock.acquire(timeout=max(1, timeout_seconds)):
            raise QueryTimeoutError("查询超时")
        connection = self._snapshot_connection
        try:
            if connection is None:
                connection = self._open_connection()
                self._snapshot_connection = connection

            def interrupt() -> None:
                with suppress(Exception):
                    connection.interrupt()

            timer = Timer(max(1, timeout_seconds), lambda: (timed_out.set(), interrupt()))
            timer.start()
            try:
                return _table_result(connection.execute(sql))
            except duckdb.InterruptException as exc:
                self._discard_snapshot()
                if cancel_token.is_cancelled():
                    raise QueryCanceledError("查询已取消") from exc
                raise QueryTimeoutError("查询超时") from exc
            finally:
                timer.cancel()
        finally:
            self._snapshot_lock.release()

    def _discard_snapshot(self) -> None:
        connection = self._snapshot_connection
        self._snapshot_connection = None
        if connection is not None:
            with suppress(Exception):
                connection.close()

    def _open_connection(self) -> duckdb.DuckDBPyConnection:
        schema = self.source.schema
        if schema is None:
            raise DataSourceCheckError("DATASOURCE_CHECK_FAILED", "数据源尚未生成 Schema")
        table = _single_dataset(schema)
        connection = duckdb.connect(database=":memory:")
        try:
            definitions = ", ".join(
                f"{_quote_identifier(column.name)} {_duckdb_type(column.type)}"
                for column in table.columns
            )
            connection.execute(f'CREATE TABLE "dataset" ({definitions})')
            placeholders = ", ".join("?" for _ in table.columns)
            rows = [
                tuple(
                    _convert_csv_value(value, column.type) if value != "" else None
                    for value, column in zip(row, table.columns, strict=True)
                )
                for row in self._iter_rows(table.columns)
            ]
            if rows:
                connection.executemany(
                    f'INSERT INTO "dataset" VALUES ({placeholders})', rows
                )
            return connection
        except Exception:
            connection.close()
            raise

    def _scan(self) -> tuple[list[str], list[_ColumnStats], int]:
        headers: list[str] | None = None
        stats: list[_ColumnStats] = []
        row_count = 0
        for raw_row in self._iter_raw_rows():
            if headers is None:
                headers = _validated_headers(raw_row)
                stats = [_ColumnStats() for _ in headers]
                continue
            row_count += 1
            if row_count > _MAX_ROWS:
                raise DataSourceCheckError(
                    "DATASOURCE_CHECK_FAILED", "Excel 行数超过检查上限"
                )
            for stat, value in zip(stats, raw_row, strict=True):
                stat.observe(value)
        if headers is None:
            raise DataSourceCheckError("CSV_HEADER_INVALID", "Excel 表头为空或有重复列名")
        return headers, stats, row_count

    def _iter_rows(self, columns: list[SchemaColumnRead]) -> Iterator[list[str]]:
        expected = [column.name for column in columns]
        seen_header = False
        for raw_row in self._iter_raw_rows():
            if not seen_header:
                if raw_row != expected:
                    raise DataSourceCheckError(
                        "DATASOURCE_CHECK_FAILED", "保存的 Excel Schema 与文件不一致"
                    )
                seen_header = True
                continue
            yield raw_row

    def _iter_raw_rows(self) -> Iterator[list[str]]:
        try:
            workbook = load_workbook(
                filename=str(self.source.source_path), read_only=True, data_only=True
            )
        except Exception as exc:  # noqa: BLE001 - 驱动异常统一收敛
            raise DataSourceCheckError(
                "UNSUPPORTED_FILE_TYPE", "Excel 文件无法读取，请重新导出为 .xlsx"
            ) from exc
        try:
            sheet = workbook.worksheets[0]
            width: int | None = None
            for raw in sheet.iter_rows(values_only=True):
                values = [_cell_text(value) for value in raw]
                if width is None:
                    if not values or all(not value for value in values):
                        continue
                    width = len(values)
                if len(values) > width:
                    raise DataSourceCheckError(
                        "CSV_FORMAT_INVALID", "Excel 行格式错误，列数超过表头"
                    )
                values += [""] * (width - len(values))
                if all(not value for value in values):
                    continue
                yield values
        finally:
            with suppress(Exception):
                workbook.close()


def _cell_text(value: object) -> str:
    """把 Excel 单元格转成与 CSV 扫描一致的文本表示。"""

    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, float):
        return repr(value)
    return str(value).strip()
