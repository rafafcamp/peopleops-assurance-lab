from pathlib import Path

import pytest

from opsguard.database import connect, initialize_database
from opsguard.lifecycle_service import seed_lifecycle_items
from opsguard.synthetic_data import seed_synthetic_data


@pytest.fixture
def populated_database(tmp_path: Path):
    database_path = tmp_path / "test-opsguard.db"
    initialize_database(database_path)
    with connect(database_path) as connection:
        seed_synthetic_data(connection)
        seed_lifecycle_items(connection)
        yield connection
