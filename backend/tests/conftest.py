import os

# Settings refuses to load without a real JWT secret; tests use a throwaway one.
os.environ.setdefault("RESEARCHSWARM_JWT_SECRET", "test-only-secret-" + "x" * 32)


import fakeredis.aioredis
import pytest


@pytest.fixture(autouse=True)
def _fresh_redis():
    """Every test starts with an empty Redis; tests that need their own set app.state.redis again."""

    from main import app

    app.state.redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    yield
