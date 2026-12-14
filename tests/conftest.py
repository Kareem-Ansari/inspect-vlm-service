import pytest

from app import limits


@pytest.fixture(autouse=True)
def fresh_rate_limiter():
    """Every test starts with an empty rate-limit window."""
    limits.rate_limiter.hits.clear()
    yield
