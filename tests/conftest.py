import asyncio
import os
import pytest

from stack.config import StackConfig


@pytest.fixture
def config():
    return StackConfig()


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "test.db")
