from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.policies import PolicySet, load_policies


@pytest.fixture(scope="session")
def policies() -> PolicySet:
    return load_policies(Settings().policy_dir)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(gap_db=tmp_path / "gaps.db", hr_admin_token="secret")


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))
