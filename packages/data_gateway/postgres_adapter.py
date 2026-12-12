"""PostgreSQL 只读适配器：只允许 SELECT，连接级只读事务与语句超时。"""

from __future__ import annotations

import ssl
import time
from contextlib import contextmanager, suppress

from contracts.datasources import (
    ForeignKeyRead,
    SchemaColumnRead,
    SchemaSummaryRead,
    SchemaTableRead,
    TableDataRead,
)
from sqlalchemy import URL, create_engine, inspect
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from data_gateway.exceptions import DataSourceCheckError, QueryCanceledError, QueryTimeoutError
from data_gateway.mysql_adapter import MAX_RESULT_COLUMNS, _bounded_result
from data_gateway.types import QueryCancelToken, RelationalSourceAccess, SourceHandle


class PostgresAdapter:
    """每次操作使用一次性连接；凭据只存在于进程内 SourceAccess。"""

    def __init__(self, source: SourceHandle) -> None:
        if not isinstance(source.access, RelationalSourceAccess):
            raise DataSourceCheckError(
                "DATASOURCE_CHECK_FAILED", "连接配置无效", retryable=False
            )
        self.source = source
        self._access = source.access

    def _engine(self, timeout: int):
        access = self._access
        connect_timeout = max(1, min(access.connect_timeout_seconds, timeout))
        options: dict[str, object] = {"timeout": connect_timeout}
        if access.tls:
            options["ssl_context"] = ssl.create_default_context()
        return create_engine(
            URL.create(
                "postgresql+pg8000",
                username=access.username,
                password=access.password,
                host=access.host,
                port=access.port,
                database=access.database,
            ),
            connect_args=options,
            poolclass=NullPool,
            hide_parameters=True,
        )

    @contextmanager
    def _connection(self, timeout: int, token: QueryCancelToken):
        if token.is_cancelled():
            raise QueryCanceledError("查询已取消")
        budget_ms = max(1, timeout) * 1000
        engine = self._engine(timeout)
        connection = None
        try:
            connection = engine.connect()
            connection.exec_driver_sql("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            connection.exec_driver_sql(f"SET statement_timeout = {budget_ms}")
            connection.exec_driver_sql("BEGIN READ ONLY")
            if token.is_cancelled():
                raise QueryCanceledError("查询已取消")
            yield connection, time.monotonic() + timeout
            connection.rollback()
        except QueryCanceledError:
            raise
        except QueryTimeoutError:
            raise
        except (SQLAlchemyError, OSError) as exc:
            if token.is_cancelled():
                raise QueryCanceledError("查询已取消") from None
            message = str(exc)
            if "statement timeout" in message or "QueryCanceled" in message:
                raise QueryTimeoutError("查询超时") from None
            raise DataSourceCheckError(
                "QUERY_FAILED",
                "数据库查询失败",
                retryable=False,
            ) from None
        finally:
            if connection is not None:
                with suppress(SQLAlchemyError):
                    connection.close()
            engine.dispose()

    def inspect_schema(self) -> SchemaSummaryRead:
        try:
            with self._connection(30, QueryCancelToken()) as (connection, _deadline):
                inspector = inspect(connection)
                names = inspector.get_table_names(schema="public")
                if len(names) > 200:
                    raise DataSourceCheckError(
                        "DATASOURCE_CHECK_FAILED", "数据库表数量超过检查上限"
                    )
                if not names:
                    raise DataSourceCheckError(
                        "DATASOURCE_CHECK_FAILED", "数据库 public Schema 中没有可用的数据表"
                    )
                tables = []
                for name in names:
                    columns = inspector.get_columns(name, schema="public")
                    if len(columns) > MAX_RESULT_COLUMNS:
                        raise DataSourceCheckError(
                            "DATASOURCE_CHECK_FAILED", "数据表字段数量超过上限"
                        )
                    quoted = connection.dialect.identifier_preparer.quote_identifier(name)
                    count_row = connection.exec_driver_sql(
                        f"SELECT COUNT(*) FROM public.{quoted}"
                    ).fetchone()
                    tables.append(
                        SchemaTableRead(
                            name=name,
                            columns=[
                                SchemaColumnRead(
                                    name=column["name"],
                                    type=str(column["type"]).lower(),
                                    nullable=bool(column["nullable"]),
                                )
                                for column in columns
                            ],
                            primary_key=(
                                inspector.get_pk_constraint(name, schema="public").get(
                                    "constrained_columns"
                                )
                                or []
                            ),
                            foreign_keys=[
                                ForeignKeyRead(
                                    columns=key["constrained_columns"],
                                    referenced_table=key["referred_table"],
                                    referenced_columns=key["referred_columns"],
                                )
                                for key in inspector.get_foreign_keys(name, schema="public")
                                if key.get("referred_schema") in (None, "public")
                            ],
                            row_count=int(count_row[0]),
                        )
                    )
                return SchemaSummaryRead(
                    datasource_id=self.source.datasource_id,
                    dialect="postgres",
                    tables=tables,
                )
        except DataSourceCheckError:
            raise
        except (QueryTimeoutError, SQLAlchemyError):
            raise DataSourceCheckError(
                "DATASOURCE_CHECK_FAILED", "数据库结构检查失败", retryable=False
            ) from None

    def preview_table(self, table_name: str, limit: int) -> TableDataRead:
        if self.source.schema is None or table_name not in {
            table.name for table in self.source.schema.tables
        }:
            raise DataSourceCheckError("UNKNOWN_TABLE", "数据表不存在")
        with self._connection(30, QueryCancelToken()) as (connection, _deadline):
            quoted = connection.dialect.identifier_preparer.quote_identifier(table_name)
            cursor = connection.execution_options(stream_results=True).exec_driver_sql(
                f"SELECT * FROM public.{quoted} LIMIT {max(1, min(limit, 50))}"
            )
            return _bounded_result(cursor)

    def run_sql(
        self, sql: str, timeout_seconds: int, cancel_token: QueryCancelToken
    ) -> TableDataRead:
        with self._connection(timeout_seconds, cancel_token) as (connection, deadline):
            cursor = connection.execution_options(stream_results=True).exec_driver_sql(sql)
            result = _bounded_result(cursor)
            if cancel_token.is_cancelled():
                raise QueryCanceledError("查询已取消")
            if time.monotonic() > deadline:
                raise QueryTimeoutError("查询超时")
            return result
