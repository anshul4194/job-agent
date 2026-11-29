import pytest

from jobagent.db import MemoryStore


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()
