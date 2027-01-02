"""The Data API connection opens a transaction only for statements that need one."""

from types import SimpleNamespace

import pytest
from davdeploy.data_api_connection import LazyTransactionConnection, is_plain_read


class DataApi:
    exceptions = SimpleNamespace(
        BadRequestException=type("BadRequestException", (Exception,), {}),
        DatabaseErrorException=type("DatabaseErrorException", (Exception,), {}),
        UnsupportedResultException=type("UnsupportedResultException", (Exception,), {}),
    )

    def __init__(self, too_large=False):
        self.calls, self.too_large = [], too_large

    def begin_transaction(self, **_):
        self.calls.append(("begin", None))
        return {"transactionId": "tx"}

    def commit_transaction(self, **arguments):
        self.calls.append(("commit", arguments["transactionId"]))
        return {"transactionStatus": "Transaction Committed"}

    def rollback_transaction(self, **arguments):
        self.calls.append(("rollback", arguments["transactionId"]))

    def execute_statement(self, **arguments):
        self.calls.append((arguments["sql"].split()[0], arguments.get("transactionId")))
        if self.too_large and arguments["sql"].startswith("SELECT"):
            raise self.exceptions.BadRequestException("Please paginate your query")
        return {"records": [], "columnMetadata": []}


def connect(api):
    return LazyTransactionConnection(
        dbname="davdeploy", aurora_cluster_arn="arn:c", secret_arn="arn:s", rds_data_client=api
    )


def test_reads_make_one_call_each_and_rollback_is_free():
    api = DataApi()
    connection = connect(api)
    connection.cursor().execute("SELECT id FROM users")
    connection.cursor().execute("SELECT id FROM projects")
    connection.rollback()
    connection.commit()
    assert api.calls == [("SELECT", None), ("SELECT", None)]


def test_a_write_begins_the_transaction_and_later_reads_join_it():
    api = DataApi()
    connection = connect(api)
    connection.cursor().execute("SELECT id FROM users")
    reader = connection.cursor()
    connection.cursor().execute("INSERT INTO users VALUES (1)")
    reader.execute("SELECT id FROM users")
    connection.commit()
    connection.cursor().execute("SELECT id FROM users")
    assert api.calls == [
        ("SELECT", None), ("begin", None), ("INSERT", "tx"), ("SELECT", "tx"), ("commit", "tx"), ("SELECT", None),
    ]


def test_a_failed_write_is_rolled_back():
    api = DataApi()
    connection = connect(api)
    connection.cursor().execute("DELETE FROM users")
    connection.rollback()
    assert api.calls[-1] == ("rollback", "tx")


def test_a_large_read_is_paged_inside_a_transaction():
    api = DataApi(too_large=True)
    cursor = connect(api).cursor()
    cursor.execute("SELECT detail FROM audit_events")
    assert cursor.fetchall() == []
    assert api.calls == [("SELECT", None), ("begin", None), ("DECLARE", "tx"), ("FETCH", "tx")]


class SizedDataApi(DataApi):
    """A PostgreSQL cursor behind the Data API's limit on the size of one result."""

    def __init__(self, sizes, limit):
        super().__init__()
        self.rows, self.limit, self.position = list(enumerate(sizes)), limit, 0

    def answer(self, rows):
        if sum(size for _, size in rows) > self.limit:
            raise self.exceptions.UnsupportedResultException(
                "The result exceeds the size limit 1 MB."
            )
        return {
            "records": [[{"longValue": index}] for index, _ in rows],
            "columnMetadata": [{"name": "id", "typeName": "int8"}],
        }

    def execute_statement(self, **arguments):
        words = arguments["sql"].split()
        self.calls.append((words[0], arguments.get("transactionId")))
        if words[0] == "FETCH":
            rows = self.rows[self.position : self.position + int(words[1])]
            self.position += len(rows)
            return self.answer(rows)
        if words[0] == "MOVE":
            assert words[1] == "ABSOLUTE"
            self.position = int(words[2])
        return self.answer(self.rows) if words[0] in {"SELECT", "INSERT"} else {}


@pytest.mark.parametrize("count", [1, 199, 200, 201, 450, 1000])
def test_a_read_over_the_size_limit_returns_every_row_once(count):
    # Large rows at the end make the last, short page the one that has to shrink.
    sizes = [1] * (count - count // 3) + [9] * (count // 3)
    cursor = connect(SizedDataApi(sizes, limit=max(9, sum(sizes) // 7))).cursor()
    cursor.execute("SELECT id FROM audit_events")
    assert [column.name for column in cursor.description] == ["id"]
    assert cursor.fetchall() == [(index,) for index in range(count)]


def test_one_row_over_the_size_limit_is_an_error():
    api = SizedDataApi([5], limit=1)
    with pytest.raises(api.exceptions.UnsupportedResultException):
        connect(api).cursor().execute("SELECT id FROM audit_events")


def test_a_write_with_a_large_result_is_never_repeated():
    api = SizedDataApi([5, 5], limit=1)
    with pytest.raises(api.exceptions.UnsupportedResultException):
        connect(api).cursor().execute("INSERT INTO audit_events SELECT 1 RETURNING id")
    assert [call for call, _ in api.calls] == ["begin", "INSERT"]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id FROM jobs FOR UPDATE",
        "SELECT id FROM jobs\n FOR UPDATE SKIP LOCKED",
        "SELECT id FROM jobs FOR NO KEY UPDATE",
        "SELECT id FROM jobs FOR KEY SHARE",
        "SELECT pg_advisory_xact_lock(1)",
        "SELECT nextval('ids')",
        "SELECT * INTO copy FROM jobs",
        "WITH gone AS (DELETE FROM jobs RETURNING id) SELECT id FROM gone",
        "INSERT INTO jobs SELECT 1",
        "UPDATE jobs SET state = 'DONE'",
    ],
)
def test_statements_that_lock_or_write_are_not_plain_reads(sql):
    assert not is_plain_read(sql)


def test_plain_reads():
    assert is_plain_read("SELECT updated_at FROM jobs WHERE state = :state")
    assert is_plain_read("\n select 1")
