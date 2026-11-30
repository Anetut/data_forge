"""Rules the database itself enforces, checked against the migrated test database."""

from datetime import timedelta

import psycopg
import pytest
from psycopg import sql

SET_UPDATED_AT = "EXECUTE FUNCTION set_updated_at()"


def _insert_manager(conn, updated_at):
    row = conn.execute(
        "INSERT INTO manager (name, email, hire_date, updated_at) "
        "VALUES ('Trigger Test', 'trigger-test@example.com', current_date, %s) "
        "RETURNING id",
        (updated_at,),
    ).fetchone()
    assert row is not None
    return row[0]


def test_insert_ignores_client_supplied_updated_at(conn, now):
    last_week = now - timedelta(days=7)
    manager_id = _insert_manager(conn, updated_at=last_week)
    # The whole test is one transaction, so now() is the exact value the trigger wrote.
    row = conn.execute(
        "SELECT updated_at, now() FROM manager WHERE id = %s", (manager_id,)
    ).fetchone()
    assert row is not None
    updated_at, transaction_time = row
    assert updated_at != last_week
    assert updated_at == transaction_time


def test_update_ignores_client_supplied_updated_at(conn, now):
    manager_id = _insert_manager(conn, updated_at=now)
    last_week = now - timedelta(days=7)
    row = conn.execute(
        "UPDATE manager SET name = 'Renamed', updated_at = %s WHERE id = %s "
        "RETURNING updated_at, now()",
        (last_week, manager_id),
    ).fetchone()
    assert row is not None
    updated_at, transaction_time = row
    assert updated_at != last_week
    assert updated_at == transaction_time


def test_every_table_with_updated_at_sets_it_on_insert_and_update(conn):
    """Guards future migrations: a new table with `updated_at` but no trigger fails here."""
    tables = {
        table
        for (table,) in conn.execute(
            "SELECT table_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name = 'updated_at'"
        )
    }
    # One row per trigger and event: a correct trigger shows up once for INSERT, once for UPDATE.
    covered = set(
        conn.execute(
            "SELECT event_object_table, event_manipulation FROM information_schema.triggers "
            "WHERE trigger_schema = 'public' AND action_timing = 'BEFORE' "
            "AND action_orientation = 'ROW' AND action_statement = %s",
            (SET_UPDATED_AT,),
        )
    )
    required = {(table, event) for table in tables for event in ("INSERT", "UPDATE")}
    missing = sorted(required - covered)
    assert tables, "no table with an updated_at column found"
    assert missing == [], f"missing set_updated_at triggers: {missing}"


# Least-privilege roles (V3). Each test acts as a role with SET LOCAL ROLE inside its own
# transaction: it checks the role's rights, not its login, and ends with the rollback.
APP = "dataforge_app"
READER = "dataforge_reader"


def _act_as(conn, role):
    conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))


def test_app_can_insert_update_and_delete_rows(conn, now):
    _act_as(conn, APP)
    manager_id = _insert_manager(conn, updated_at=now)
    conn.execute("UPDATE manager SET name = 'Renamed' WHERE id = %s", (manager_id,))
    conn.execute("DELETE FROM manager WHERE id = %s", (manager_id,))


def test_reader_can_select(conn):
    _act_as(conn, READER)
    conn.execute("SELECT count(*) FROM order_item").fetchone()


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO category (name) VALUES ('reader test')",
        "UPDATE manager SET name = name",
        "DELETE FROM manager",
    ],
)
def test_reader_cannot_change_rows(conn, statement):
    _act_as(conn, READER)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(statement)


@pytest.mark.parametrize("role", [APP, READER])
@pytest.mark.parametrize(
    "statement",
    [
        # The point of the roles: nobody but the owner can switch off what the database enforces.
        "ALTER TABLE order_item DISABLE TRIGGER order_item_set_updated_at",
        "TRUNCATE order_item",
        "DROP TABLE order_item",
        "CREATE TABLE intruder (id int)",
    ],
)
def test_roles_cannot_change_the_schema(conn, role, statement):
    _act_as(conn, role)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(statement)


@pytest.mark.parametrize("role", [APP, READER])
def test_roles_cannot_read_migration_history(conn, role):
    _act_as(conn, role)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM flyway_schema_history")


def test_tables_created_later_get_the_same_rights(conn):
    """Default privileges: a table from a future migration is usable without a new GRANT."""
    conn.execute("CREATE TABLE later_table (id int)")
    _act_as(conn, APP)
    conn.execute("INSERT INTO later_table VALUES (1)")
    conn.execute("RESET ROLE")
    _act_as(conn, READER)
    row = conn.execute("SELECT count(*) FROM later_table").fetchone()
    assert row is not None and row[0] == 1
