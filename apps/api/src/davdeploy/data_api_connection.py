"""Aurora Data API connection that opens a transaction only when one is needed.

Every Data API call is an HTTPS round trip. The stock driver begins a transaction
before the first statement and rolls it back afterwards, so a request that only
reads pays two extra round trips per session.

PostgreSQL's default READ COMMITTED isolation gives each statement its own
snapshot, so a plain SELECT returns the same rows inside or outside a transaction.
Anything else (a write, a row lock, a function that changes state) begins the
transaction first, and every later statement joins it until commit or rollback.

The Data API also refuses any result over 1 MiB. Such a read is repeated through a
server-side cursor, in pages that shrink until each one fits.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterator
from typing import Any

from aurora_data_api import AuroraDataAPIClient, AuroraDataAPICursor

_SELECT = re.compile(r"\s*SELECT\b", re.IGNORECASE)
# Row locks, SELECT INTO, and functions with side effects. A false match only costs
# the old behaviour, so this errs towards opening a transaction.
_NEEDS_TRANSACTION = re.compile(
    r"\bFOR\s+(NO\s+KEY\s+|KEY\s+)?(UPDATE|SHARE)\b|\bINTO\b|\bpg_|\b(nextval|setval|set_config|lo_\w+)\b"
    r"|\bdavdeploy_\w+\s*\(",
    re.IGNORECASE,
)


def is_plain_read(sql: str) -> bool:
    return bool(_SELECT.match(sql)) and not _NEEDS_TRANSACTION.search(sql)


# The Data API's current and former errors for a result over its size limit.
_TOO_LARGE = re.compile(r"size limit|Please paginate your query", re.IGNORECASE)
LARGE_RESULT_PAGE = 200


class LazyTransactionCursor(AuroraDataAPICursor):
    def __init__(self, connection: LazyTransactionConnection, **arguments: Any) -> None:
        super().__init__(**arguments)
        self._connection = connection

    def execute(self, operation: str, parameters: Any = None) -> None:
        try:
            super().execute(operation, parameters)
        except self._client.exceptions.UnsupportedResultException as error:
            # The driver knows only the former error. A write must never be repeated.
            if not _TOO_LARGE.search(str(error)) or not is_plain_read(operation):
                raise
            arguments = dict(self._prepare_execute_args(operation), includeResultMetadata=True)
            if parameters:
                arguments["parameters"] = self._format_parameter_set(parameters)
            self._start_paginated_query(arguments, LARGE_RESULT_PAGE)
            self._iterator = iter(self)
        if self._paging_state:
            # SQLAlchemy reads the column descriptions before the first row, and only a
            # page carries them.
            first = list(itertools.islice(self._iterator, 1))
            self._iterator = itertools.chain(first, self._iterator)

    def __iter__(self) -> Iterator[Any]:
        if not self._paging_state:
            yield from super().__iter__()
            return
        state, delivered = self._paging_state, 0
        errors = self._client.exceptions
        while True:
            size = state["records_per_page"]
            statement = f"FETCH {size} FROM {state['pg_cursor_name']}"
            try:
                page = self._client.execute_statement(
                    **dict(state["execute_statement_args"], sql=statement)
                )
            except (errors.BadRequestException, errors.UnsupportedResultException) as error:
                if size == 1 or not _TOO_LARGE.search(str(error)):
                    raise
                # The refused page moved the cursor. An absolute position is exact even when
                # that page was the last, shorter one.
                self.scroll(delivered, mode="absolute")
                state["records_per_page"] = size // 2
                continue
            if not self.description:
                self._set_description(page.get("columnMetadata", []))
            if not page["records"]:
                return
            delivered += len(page["records"])
            yield from self._render_response(page)["records"]

    def _prepare_execute_args(self, operation: str) -> dict[str, Any]:
        if not is_plain_read(operation):
            self._connection.begin()
        self._transaction_id = self._connection.transaction_id
        return super()._prepare_execute_args(operation)

    def _start_paginated_query(self, execute_statement_args, records_per_page=None) -> None:
        # A large result is read through a server-side cursor, which lives in a transaction.
        self._connection.begin()
        self._transaction_id = self._connection.transaction_id
        execute_statement_args["transactionId"] = self._transaction_id
        super()._start_paginated_query(execute_statement_args, records_per_page)


class LazyTransactionConnection(AuroraDataAPIClient):
    @property
    def transaction_id(self) -> str | None:
        return self._transaction_id

    def begin(self) -> None:
        if self._transaction_id is None:
            self._transaction_id = self._client.begin_transaction(
                database=self._dbname,
                resourceArn=self._aurora_cluster_arn,
                secretArn=self._secret_arn,
            )["transactionId"]

    def cursor(self) -> LazyTransactionCursor:
        return LazyTransactionCursor(
            self,
            client=self._client,
            dbname=self._dbname,
            aurora_cluster_arn=self._aurora_cluster_arn,
            secret_arn=self._secret_arn,
            transaction_id=self._transaction_id,
            continue_after_timeout=self._continue_after_timeout,
        )
