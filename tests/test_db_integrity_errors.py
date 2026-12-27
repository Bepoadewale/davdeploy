"""Aurora Data API duplicates reach the code as IntegrityError, as they do with psycopg."""
from types import SimpleNamespace

import pytest
from davdeploy.db import _report_integrity_errors, make_engine
from sqlalchemy import event
from sqlalchemy.exc import DatabaseError, IntegrityError


class DataApiError(Exception):
    pass


def _context(message: str):
    original = DataApiError(message)
    return SimpleNamespace(original_exception=original, statement="INSERT INTO projects ...", parameters={},
                           sqlalchemy_exception=DatabaseError("INSERT INTO projects ...", {}, original))


def test_a_data_api_unique_violation_is_an_integrity_error():
    message = ('An error occurred (DatabaseErrorException) when calling the ExecuteStatement operation: ERROR: '
               'duplicate key value violates unique constraint "uq_project_org_name"; SQLState: 23505')
    with pytest.raises(IntegrityError) as raised:
        _report_integrity_errors(_context(message))
    assert "uq_project_org_name" in str(raised.value)


def test_other_database_errors_are_left_alone():
    _report_integrity_errors(_context("ERROR: relation does not exist; SQLState: 42P01"))


def test_every_engine_reports_them():
    assert event.contains(make_engine("sqlite://"), "handle_error", _report_integrity_errors)
