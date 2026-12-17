import pytest


@pytest.fixture(autouse=True)
def isolated_audit(tmp_path, monkeypatch):
    monkeypatch.setattr("core.agent.DB", tmp_path / "tasks.sqlite3")
