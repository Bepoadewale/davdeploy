"""The Data API connection opens a transaction only for statements that need one."""

from types import SimpleNamespace

import pytest
from davdeploy.data_api_connection import LazyTransactionConnection, is_plain_read


class DataApi:
    exceptions = SimpleNamespace(
        BadRequestException=type("BadRequestException", (Exception,), {}),
        DatabaseErrorException=type("DatabaseErrorException", (Exception,), {}),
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
