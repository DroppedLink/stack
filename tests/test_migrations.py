import pytest
from stack.core.migrations import MigrationRunner


@pytest.fixture
async def runner(tmp_path):
    db_path = str(tmp_path / "test.db")
    r = MigrationRunner(db_path)
    await r.connect()
    yield r
    await r.close()


async def test_fresh_db_starts_at_version_0(runner):
    version = await runner.current_version()
    assert version == 0


async def test_apply_migration_increments_version(runner, tmp_path):
    sql_file = tmp_path / "001_create_test.sql"
    sql_file.write_text("CREATE TABLE test_table (id TEXT PRIMARY KEY);")
    await runner.apply(sql_file.read_text(), 1)
    assert await runner.current_version() == 1


async def test_migration_is_idempotent(runner, tmp_path):
    sql_file = tmp_path / "001_create_test.sql"
    sql_file.write_text("CREATE TABLE test_table (id TEXT PRIMARY KEY);")
    await runner.apply(sql_file.read_text(), 1)
    # Applying again should not raise
    await runner.apply(sql_file.read_text(), 1)
    assert await runner.current_version() == 1


async def test_migration_failure_does_not_advance_version(runner, tmp_path):
    bad_sql = "CREATE TABLE good (id TEXT); INVALID SQL SYNTAX HERE;"
    with pytest.raises(Exception):
        await runner.apply(bad_sql, 1)
    # Version should not have advanced
    assert await runner.current_version() == 0
