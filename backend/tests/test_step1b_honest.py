"""Regression tests for REBUILD step 1b (problems 42, 43)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import fakeredis.aioredis
import pytest
from fastapi.testclient import TestClient

from agents.researcher import ResearcherAgent
from agents.writer import WriterAgent
from core import search_client
from core.auth import create_access_token
from main import app

KEYS = ("GROQ_API_KEY", "GEMINI_API_KEY", "RESEARCHSWARM_DEMO_MODE")


def _agent(cls=ResearcherAgent, **kw):
    bus = SimpleNamespace(channel_name=lambda *a: "c", publish=AsyncMock())
    return cls(bus, SimpleNamespace(complete=AsyncMock()), *kw.values())


def _headers():
    token = create_access_token({"id": "u1", "email": "u1@example.com", "name": "u1"})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def clean_env(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


# ---- 42 -------------------------------------------------------------------------

def test_no_llm_key_does_not_turn_demo_on(clean_env):
    assert _agent(search_client=None)._demo_mode_enabled() is False


def test_demo_only_when_explicit(clean_env):
    clean_env.setenv("RESEARCHSWARM_DEMO_MODE", "true")
    assert _agent(search_client=None)._demo_mode_enabled() is True


def test_demo_report_is_labelled(clean_env):
    report = WriterAgent._demo_report(object.__new__(WriterAgent), {})
    assert report.startswith("> **DEMO REPORT")


def test_demo_research_is_labelled(clean_env):
    parsed, *_ = _agent(search_client=None)._demo_research("evaluate x", ["k"])
    assert all(f["fact"].startswith("[DEMO]") for f in parsed["findings"])


def _create(clean_env, configured, demo=False):
    if demo:
        clean_env.setenv("RESEARCHSWARM_DEMO_MODE", "true")
    router = MagicMock()
    router.is_configured.return_value = configured
    orch = MagicMock()
    orch.start_session = AsyncMock(return_value="11111111-1111-1111-1111-111111111111")
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    for k, v in dict(llm_router=router, orchestrator=orch, redis=redis).items():
        setattr(app.state, k, v)
    res = TestClient(app).post("/api/sessions", json={"query": "solar power in India"}, headers=_headers())
    return res, orch


def test_create_session_503_without_key(clean_env):
    res, orch = _create(clean_env, configured=False)
    assert res.status_code == 503
    orch.start_session.assert_not_called()


def test_demo_seed_503_without_key(clean_env):
    router = MagicMock()
    router.is_configured.return_value = False
    orch = MagicMock()
    orch.start_session = AsyncMock()
    app.state.llm_router, app.state.orchestrator = router, orch
    res = TestClient(app).post("/api/demo/seed", headers=_headers())
    assert res.status_code == 503
    orch.start_session.assert_not_called()


def test_create_session_allowed_in_demo_mode_without_key(clean_env):
    res, orch = _create(clean_env, configured=False, demo=True)
    assert res.status_code == 200
    orch.start_session.assert_called_once()


# ---- 43 -------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ddg_results_are_not_degraded(monkeypatch):
    class FakeDDGS:
        def text(self, query, max_results=5):
            return [{"title": "T", "href": "https://example.org/a", "body": "B"}]

    monkeypatch.setattr(search_client, "DDGS", FakeDDGS)
    out = await search_client.TavilySearchClient("")._search_ddg("q")
    assert out[0]["degraded"] is False


@pytest.mark.asyncio
async def test_researcher_keeps_ddg_sources_and_confidence():
    results = [{"title": "T", "url": "https://example.org/a", "content": "B", "score": 0.3, "degraded": False}]
    sc = SimpleNamespace(search_many=AsyncMock(return_value=results))
    agent = ResearcherAgent(SimpleNamespace(), SimpleNamespace(), sc)
    agent._call_llm = AsyncMock(return_value='{"findings": [{"fact": "f", "source": "https://example.org/a", "confidence": 0.8}]}')
    parsed, _, sources, count, all_degraded = await agent._research("q", ["k"])
    assert sources == ["https://example.org/a"] and all_degraded is False


@pytest.mark.asyncio
async def test_researcher_degraded_means_no_results():
    sc = SimpleNamespace(search_many=AsyncMock(return_value=[]))
    agent = ResearcherAgent(SimpleNamespace(), SimpleNamespace(), sc)
    agent._call_llm = AsyncMock(return_value="{}")
    *_, count, all_degraded = await agent._research("q", ["k"])
    assert count == 0 and all_degraded is True
