import json
from unittest.mock import MagicMock, Mock, patch

import psycopg
import pytest

from pipeline import supabase_diagnostic as diagnostic


PASSWORD = "offline-test-secret"
URI = f"postgresql://pooler.user:{PASSWORD}@pooler.invalid:5432/postgres"


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    # Every test has a synthetic env path and a connection stub by default.
    monkeypatch.setattr(diagnostic, "ENV_FILE", tmp_path / ".env")
    monkeypatch.delenv(diagnostic.ENV_KEY, raising=False)
    monkeypatch.setattr(diagnostic.psycopg, "connect", Mock(side_effect=AssertionError("offline only")))


@pytest.mark.parametrize("quote", ["", "'", '"'])
def test_env_file_loads_only_the_requested_assignment(quote):
    diagnostic.ENV_FILE.write_text(
        f"UNRELATED=$(unused)\nexport SUPABASE_DB_URL = {quote}{URI}{quote} # comment\n",
        encoding="utf-8",
    )
    params = diagnostic.connection_parameters()
    assert params["host"] == "pooler.invalid"
    assert params["password"] == PASSWORD
    assert params["sslmode"] == "require"
    assert params["gssencmode"] == "disable"
    assert params["connect_timeout"] == "10"


def test_environment_wins_and_libpq_decodes_password(monkeypatch):
    monkeypatch.setenv(diagnostic.ENV_KEY, URI.replace(PASSWORD, "encoded%40secret") + "?sslmode=verify-full")
    with patch.object(diagnostic, "read_env_file", side_effect=AssertionError("file fallback used")):
        params = diagnostic.connection_parameters()
    assert params["password"] == "encoded@secret"
    assert params["sslmode"] == "verify-full"


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        f"password={PASSWORD}",
        URI.replace(f":{PASSWORD}", ""),
        URI.replace("/postgres", "/"),
        URI.replace("pooler.invalid", ""),
        URI.replace("pooler.invalid", "pooler.invalid,other.invalid"),
        URI.replace("pooler.invalid", "%2Ftmp"),
        URI.replace(":5432", ":99999"),
        URI + "?sslmode=prefer",
        URI + "?hostaddr=127.0.0.1",
        URI + "?connect_timeout=9999",
        URI + "?bad_option=" + PASSWORD,
    ],
)
def test_bad_config_is_redacted_and_does_not_connect(value, monkeypatch, capsys):
    if value is not None:
        monkeypatch.setenv(diagnostic.ENV_KEY, value)
    assert diagnostic.main([]) == 2
    assert_redacted_failure(capsys, "Supabase FAIL")
    diagnostic.psycopg.connect.assert_not_called()


@pytest.mark.parametrize("contents", [b"SUPABASE_DB_URL='unterminated-offline-test-secret\n", b"\xff"])
def test_bad_env_file_is_redacted(contents, capsys):
    diagnostic.ENV_FILE.write_bytes(contents)
    assert diagnostic.main([]) == 2
    assert_redacted_failure(capsys, "Supabase FAIL")
    diagnostic.psycopg.connect.assert_not_called()


def assert_redacted_failure(capsys, expected):
    output = capsys.readouterr()
    assert not output.out
    assert expected in output.err
    assert PASSWORD not in output.err
    assert "pooler.invalid" not in output.err
    assert "postgresql://" not in output.err


def expected_rows():
    return [
        ("A", json.dumps([1.0, 0.0] + [0.0] * 766), 768, 0.0, 1.0),
        ("B", json.dumps([0.0, 1.0] + [0.0] * 766), 768, 1.0, 0.0),
        ("C", json.dumps([-1.0, 0.0] + [0.0] * 766), 768, 2.0, -1.0),
    ]


def test_validation_accepts_rounding_within_absolute_tolerance():
    rows = expected_rows()
    vector = json.dumps([1.0, 0.0000005] + [0.0] * 766)
    rows[0] = ("A", vector, 768, 0.0000005, 0.9999995)
    diagnostic.validate_rows(rows)


@pytest.mark.parametrize(
    ("replacement", "message"),
    [
        (("B", "[]", 768, 0.0, 1.0), "ranking"),
        (("A", "[]", 768, 0.0, 1.0), "dimensions"),
        (("A", expected_rows()[0][1], 767, 0.0, 1.0), "dimensions"),
        (("A", json.dumps([0.999] + [0.0] * 767), 768, 0.0, 1.0), "components"),
        (("A", json.dumps([float("nan")] + [0.0] * 767), 768, 0.0, 1.0), "components"),
        (("A", expected_rows()[0][1], 768, 0.000002, 1.0), "distances"),
        (("A", expected_rows()[0][1], 768, 0.0, -1.0), "similarities"),
    ],
)
def test_validation_rejects_invalid_rows(replacement, message):
    with pytest.raises(diagnostic.DiagnosticError, match=message):
        diagnostic.validate_rows([replacement, *expected_rows()[1:]])


@pytest.fixture
def database(monkeypatch):
    monkeypatch.setenv(diagnostic.ENV_KEY, URI + "?sslmode=require")
    connection = MagicMock()
    connection.pgconn.ssl_in_use = True
    connect = Mock(return_value=connection)
    monkeypatch.setattr(diagnostic.psycopg, "connect", connect)
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (170012, "0.8.2", "extensions")
    cursor.fetchall.return_value = expected_rows()
    return connect, connection, cursor


def assert_cleanup(connection):
    connection.rollback.assert_called_once_with()
    connection.close.assert_called_once_with()
    connection.commit.assert_not_called()
    after_cursor = [call[0] for call in connection.mock_calls][-3:]
    assert after_cursor == ["cursor().__exit__", "rollback", "close"]


def test_success_checks_tls_storage_and_rolls_back(database, capsys):
    connect, connection, cursor = database
    assert diagnostic.main([]) == 0
    connect.assert_called_once_with(**diagnostic.connection_parameters())
    statements = [call.args[0] for call in cursor.execute.call_args_list]
    assert statements[0] == "SET LOCAL statement_timeout = 5000"
    assert "pg_catalog.pg_extension" in statements[1]
    assert "CREATE TEMP TABLE" in statements[2]
    assert "extensions.vector(768)" in statements[2]
    assert "OPERATOR(extensions.<=>)" in statements[3]
    assert "extensions.vector_dims" in statements[3]
    assert "ORDER BY distance, label" in statements[3]
    insert_sql, inserts = cursor.executemany.call_args.args
    assert "INSERT INTO pg_temp.veriscope_vector_probe" in insert_sql
    assert [(label, json.loads(value)) for label, value in inserts] == [
        (label, json.loads(value)) for label, value, *_ in expected_rows()
    ]
    assert_cleanup(connection)
    output = capsys.readouterr()
    assert output.err == ""
    assert "TLS, PostgreSQL 17.12, pgvector 0.8.2 (extensions)" in output.out
    assert "rollback" in output.out
    assert PASSWORD not in output.out


@pytest.mark.parametrize(
    ("metadata", "message"),
    [
        ((90601, "0.8.2", "extensions"), "PostgreSQL server version"),
        ((170012, None, None), "extensions schema"),
        ((170012, "0.8.2", "public"), "extensions schema"),
        ((170012, PASSWORD, "extensions"), "pgvector version"),
    ],
)
def test_bad_server_metadata_fails_before_insert(database, capsys, metadata, message):
    _, connection, cursor = database
    cursor.fetchone.return_value = metadata
    assert diagnostic.main([]) == 1
    assert_redacted_failure(capsys, message)
    cursor.executemany.assert_not_called()
    assert_cleanup(connection)


def test_no_tls_closes_without_running_sql(database, capsys):
    _, connection, _ = database
    connection.pgconn.ssl_in_use = False
    assert diagnostic.main([]) == 1
    assert_redacted_failure(capsys, "did not negotiate TLS")
    connection.cursor.assert_not_called()
    connection.close.assert_called_once_with()


def test_missing_rows_fails_and_rolls_back(database, capsys):
    _, connection, cursor = database
    cursor.fetchall.return_value = expected_rows()[:2]
    assert diagnostic.main([]) == 1
    assert_redacted_failure(capsys, "Expected exactly three")
    assert_cleanup(connection)


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (psycopg.errors.QueryCanceled, "timed out or was canceled"),
        (psycopg.errors.InsufficientPrivilege, "lacks permission"),
        (RuntimeError, "failed unexpectedly"),
    ],
)
def test_query_errors_roll_back_and_hide_raw_error(database, capsys, error, message):
    _, connection, cursor = database
    cursor.fetchone.side_effect = error(URI)
    assert diagnostic.main([]) == 1
    assert_redacted_failure(capsys, message)
    assert_cleanup(connection)


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (psycopg.OperationalError, "Database connection failed"),
        (psycopg.errors.ConnectionTimeout, "Database connection timed out"),
    ],
)
def test_connection_error_is_redacted(database, capsys, error, message):
    connect, connection, _ = database
    connect.side_effect = error(URI)
    assert diagnostic.main([]) == 1
    assert_redacted_failure(capsys, message)
    connection.cursor.assert_not_called()


def test_rollback_failure_is_redacted_and_still_closes(database, capsys):
    _, connection, _ = database
    connection.rollback.side_effect = psycopg.OperationalError(URI)
    assert diagnostic.main([]) == 1
    assert_redacted_failure(capsys, "Database connection failed")
    assert_cleanup(connection)
