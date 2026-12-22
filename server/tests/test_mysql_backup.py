import os
import time
from types import SimpleNamespace

import pytest

from app.core.config import settings
import mysql_backup


def test_backup_is_atomic_and_does_not_put_credentials_in_command_args(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "mysql+pymysql://qa:backup-test-password@127.0.0.1/qa_platform")
    monkeypatch.setattr(mysql_backup.shutil, "which", lambda name: name)
    calls = []
    def run(command, **options):
        calls.append(command)
        assert options["env"]["MYSQL_PWD"] == "backup-test-password"
        assert "backup-test-password" not in " ".join(command)
        options["stdout"].write(b'CREATE TABLE example (id INT);\n')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(mysql_backup.subprocess, "run", run)
    result = mysql_backup.backup(tmp_path)
    assert result.parent == tmp_path and result.read_text().startswith("CREATE TABLE")
    assert list(tmp_path.iterdir()) == [result]
    assert "--single-transaction" in calls[0]
    def fail(command, **options):
        options["stdout"].write(b'partial backup')
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(mysql_backup.subprocess, "run", fail)
    with pytest.raises(ValueError):
        mysql_backup.backup(tmp_path)
    assert list(tmp_path.iterdir()) == [result]


def test_restore_refuses_the_live_database_and_unconfirmed_targets(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "mysql+pymysql://qa:backup-test-password@localhost/qa_platform")
    source = tmp_path / "backup.sql"
    source.write_text("CREATE TABLE example (id INT);")
    for database, confirmation in [("qa_platform", "qa_platform"), ("qa_restore", "wrong")]:
        with pytest.raises(ValueError, match="空数据库"):
            mysql_backup.restore(source, database, confirmation)


def test_backup_retention_only_removes_expired_matching_files_after_success(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "mysql+pymysql://qa:backup-test-password@localhost/qa_platform")
    monkeypatch.setattr(mysql_backup.shutil, "which", lambda name: name)
    old = tmp_path / "qa_platform-20200101T030000000000Z.sql"
    unrelated = tmp_path / "keep-this.sql"
    for path in (old, unrelated):
        path.write_text("previous backup")
        os.utime(path, (time.time() - 30 * 86400,) * 2)
    def run(command, **options):
        options["stdout"].write(b'CREATE TABLE example (id INT);')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(mysql_backup.subprocess, "run", run)
    result = mysql_backup.backup(tmp_path, keep_days=14)
    assert not old.exists() and unrelated.exists() and result.exists()
