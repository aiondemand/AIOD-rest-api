"""
The Logstash pipelines connect to the database of the API's configuration.
"""

import importlib
import re
from pathlib import Path
from types import ModuleType

import pytest

import config


def _generate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Run the generator into tmp_path; return the pipeline files by name."""
    monkeypatch.setenv("MYSQL_ROOT_PASSWORD", "root-password")
    monkeypatch.setenv("ES_USER", "elastic")
    monkeypatch.setenv("ES_PASSWORD", "es-password")
    module: ModuleType = importlib.import_module(
        "setup.logstash_setup.generate_logstash_config_files"
    )
    module = importlib.reload(module)  # the settings are read when the module is imported
    monkeypatch.setattr(module, "PATH_CONFIG", tmp_path / "config")
    monkeypatch.setattr(module, "PATH_PIPELINE", tmp_path / "pipeline")
    monkeypatch.setattr(module, "PATH_SQL", tmp_path / "sql")
    module.main()
    return {path.name: path.read_text() for path in (tmp_path / "pipeline").iterdir()}


def _connections(pipeline: str) -> set[str]:
    return set(re.findall(r'jdbc_connection_string => "([^"]*)"', pipeline))


def test_pipelines_use_the_database_of_the_default_configuration(tmp_path, monkeypatch):
    pipelines = _generate(tmp_path, monkeypatch)

    for name in ["init_table.conf", "sync_table.conf"]:
        assert _connections(pipelines[name]) == {"jdbc:mysql://sqlserver:3306/aiod"}, name  # noqa: S101


def test_pipelines_use_the_database_of_the_configuration(tmp_path, monkeypatch):
    monkeypatch.setitem(config.DB_CONFIG, "host", "aiod-metadata-catalogue-mysql-svc")
    monkeypatch.setitem(config.DB_CONFIG, "port", 3307)

    pipelines = _generate(tmp_path, monkeypatch)

    expected = {"jdbc:mysql://aiod-metadata-catalogue-mysql-svc:3307/aiod"}
    for name in ["init_table.conf", "sync_table.conf"]:
        assert _connections(pipelines[name]) == expected, name  # noqa: S101
