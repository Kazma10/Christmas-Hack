import pytest

from ppa import limits


@pytest.fixture(autouse=True)
def _reset_limits():
    limits.reset()
    yield
    limits.reset()
