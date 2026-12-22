from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, inspect, select

from app.db.base import Base
from app.models.project import Project
from app.services.deployment_checks import check_database


@pytest.mark.parametrize("existing", [False, True])
def test_migrations_build_complete_schema_and_adopt_existing_data(existing):
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        if existing:
            Base.metadata.create_all(connection)
            connection.execute(Project.__table__.insert().values(name="Preserved project", base_url="http://example.test"))
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        assert set(Base.metadata.tables) <= set(inspect(connection).get_table_names())
        assert all(check["ok"] for check in check_database(connection))
        if existing:
            assert connection.scalar(select(Project.name)) == "Preserved project"
    engine.dispose()


def test_mysql_offline_upgrade_compiles_complete_schema(monkeypatch, tmp_path):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", "mysql+pymysql://qa:example@localhost/qa_migration_test")
    path = tmp_path / "migration.sql"
    with path.open("w", encoding="utf-8") as output:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"), output_buffer=output)
        command.upgrade(config, "head", sql=True)
    sql = path.read_text(encoding="utf-8")
    assert "CREATE TABLE api_cases" in sql and "CREATE TABLE case_datasets" in sql and "MEDIUMTEXT" in sql


def test_deployment_check_reports_missing_structure():
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        checks = check_database(connection)
    assert all(not check["ok"] for check in checks)
    assert "api_cases" in checks[0]["detail"]
    engine.dispose()
