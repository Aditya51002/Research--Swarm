"""Regression tests for REBUILD step 1 (problems 1-11, 24, 36, 37)."""

import io
import json
import signal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import fakeredis.aioredis
import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError

from agents.analyst import AnalystAgent
from agents.critic import CriticAgent
from config import Settings
from core import search_client
from core.auth import create_access_token
from core.llm_router import LLMRouter
from core.orchestrator import Orchestrator
from core.schemas import ResearchQuery
from core.search_client import _domain_key
from core.task_dag import TaskDAG
from core.types import TaskStatus
from main import app

ROOT = Path(__file__).resolve().parents[2]


def _headers(user_id: str) -> dict:
    token = create_access_token({"id": user_id, "email": f"{user_id}@example.com", "name": user_id})
    return {"Authorization": f"Bearer {token}"}


# ---- 1, 11, 37, 36: config files ------------------------------------------------

def test_compose_passes_secrets_and_protects_redis():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    env = compose["services"]["backend"]["environment"]
    assert "TAVILY_API_KEY" in env
    assert "RESEARCHSWARM_JWT_SECRET" in env
    redis = compose["services"]["redis"]
    assert "ports" not in redis  # problem 11: not published to the host
    assert "--requirepass" in redis["command"]
    assert ":@" not in env["REDIS_URL"] and "REDIS_PASSWORD" in env["REDIS_URL"]


def test_frontend_dockerfile_demo_mode_defaults_to_false():
    text = (ROOT / "frontend" / "Dockerfile").read_text()
    assert "ARG VITE_DEMO_MODE=false" in text


def test_env_example_sets_jwt_secret_once_and_explains_it():
    lines = (ROOT / ".env.example").read_text().splitlines()
    assert sum(1 for line in lines if line.startswith("RESEARCHSWARM_JWT_SECRET=")) == 1
    assert "VITE_DEMO_MODE=true" not in lines
    assert any("secrets.token_urlsafe" in line or "openssl rand" in line for line in lines)


def test_ci_has_no_ec2_deploy_and_publish_is_manual():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "ci-cd.yml").read_text())
    triggers = wf.get("on", wf.get(True))
    assert "workflow_dispatch" in triggers
    assert "branches" not in (triggers["pull_request"] or {})  # tests on every PR
    assert not any("ec2" in name.lower() for name in wf["jobs"])
    publish = wf["jobs"]["build-and-push-docker"]
    assert "workflow_dispatch" in publish["if"]
    for gone in ("deploy.sh", "scripts/ec2-setup.sh", "docs/aws_ec2_deployment.md"):
        assert not (ROOT / gone).exists(), gone


# ---- 8: JWT secret ----------------------------------------------------------------

@pytest.mark.parametrize("secret", ["", "short", "   "])
def test_settings_refuse_empty_or_short_jwt_secret(monkeypatch, secret):
    monkeypatch.setenv("RESEARCHSWARM_JWT_SECRET", secret)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_accept_long_jwt_secret(monkeypatch):
    monkeypatch.setenv("RESEARCHSWARM_JWT_SECRET", "a" * 48)
    Settings(_env_file=None)


# ---- 2, 24: search --------------------------------------------------------------

def test_search_uses_ddgs_package():
    assert search_client.DDG_AVAILABLE is True


@pytest.mark.asyncio
async def test_ddg_results_are_normalised(monkeypatch):
    class FakeDDGS:
        def text(self, query, max_results=5):
            return [{"title": "T", "href": "https://example.org/a", "body": "B"}]

    monkeypatch.setattr(search_client, "DDGS", FakeDDGS)
    out = await search_client.TavilySearchClient("")._search_ddg("q")
    assert out[0]["url"] == "https://example.org/a" and out[0]["degraded"] is False


@pytest.mark.parametrize(
    "a,b",
    [
        ("https://data.gov.in/x", "https://mha.gov.in/y"),
        ("https://www.bbc.co.uk/x", "https://www.ft.co.uk/y"),
    ],
)
def test_domain_key_separates_sites_under_public_suffixes(a, b):
    assert _domain_key(a) != _domain_key(b)


def test_domain_key_groups_subdomains_of_one_site():
    assert _domain_key("https://a.example.com/x") == _domain_key("https://b.example.com/y")
    assert _domain_key("https://news.bbc.co.uk/x") == _domain_key("https://www.bbc.co.uk/y")


# ---- 3, 4: orchestrator shutdown ---------------------------------------------------

class _Redis:
    def __init__(self):
        self.store = {}

    async def set(self, key, value):
        self.store[key] = value

    async def get(self, key):
        return self.store.get(key)


class _Bus:
    def __init__(self):
        self._redis = _Redis()

    @staticmethod
    def channel_name(agent_type, session_id):
        return f"agent:{getattr(agent_type, 'value', agent_type)}:{session_id}"

    async def publish(self, channel, message):
        return None


async def _started_session(monkeypatch):
    orch = Orchestrator(_Bus(), SimpleNamespace(), SimpleNamespace())
    monkeypatch.setattr(orch, "_ensure_agents_running", AsyncMock())
    monkeypatch.setattr(orch, "_start_session_listeners", lambda sid: None)
    monkeypatch.setattr(orch, "_publish_task", AsyncMock())
    sid = await orch.start_session(ResearchQuery(user_query="test query", session_id=uuid4()))
    return orch, sid


@pytest.mark.asyncio
async def test_shutdown_keeps_finished_and_running_session_state(monkeypatch):
    orch, done_sid = await _started_session(monkeypatch)
    for task_id in orch._sessions[done_sid].dag._nodes:
        orch._sessions[done_sid].dag.set_status(task_id, TaskStatus.DONE)
    await orch._persist_dag(done_sid)
    running_sid = await orch.start_session(ResearchQuery(user_query="other query", session_id=uuid4()))

    await orch.shutdown()

    for sid, expected in ((done_sid, TaskStatus.DONE), (running_sid, TaskStatus.PENDING)):
        dag = TaskDAG.from_json(orch.message_bus._redis.store[f"session:{sid}:dag"])
        assert {n.status for n in dag._nodes.values()} == {expected}


@pytest.mark.asyncio
async def test_start_session_does_not_replace_sigterm_handler(monkeypatch):
    before = signal.getsignal(signal.SIGTERM)
    await _started_session(monkeypatch)
    assert signal.getsignal(signal.SIGTERM) is before


# ---- 5: invented confidence ----------------------------------------------------------

@pytest.mark.asyncio
async def test_critic_bad_json_is_not_approved(monkeypatch):
    monkeypatch.setenv("RESEARCHSWARM_DEMO_MODE", "false")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    critic = CriticAgent(_Bus(), SimpleNamespace())
    critic._call_llm = AsyncMock(return_value="this is not json")
    out = await critic._call_llm_for_critique({"key_insights": ["x"]})
    assert out["approved"] is False
    assert out["final_confidence"] == 0.0
    assert any("not audited" in note.lower() for note in out["critique_notes"])


@pytest.mark.asyncio
async def test_analyst_bad_json_does_not_invent_confidence(monkeypatch):
    monkeypatch.setenv("RESEARCHSWARM_DEMO_MODE", "false")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    analyst = AnalystAgent(_Bus(), SimpleNamespace())
    analyst._call_llm = AsyncMock(return_value="not json")
    out = await analyst._call_llm_for_analysis(
        {"researcher_results": [{"findings": [{"fact": "f1", "confidence": 0.4}]}]}
    )
    assert out["overall_confidence"] == pytest.approx(0.4)
    assert out["confidence_map"] == {"f1": 0.4}


# ---- 6, 7: no made-up provider output ---------------------------------------------------

def _client_with(**state):
    for key, value in state.items():
        setattr(app.state, key, value)
    return TestClient(app)


def test_voice_returns_503_without_provider():
    router = MagicMock()
    router.is_configured.return_value = False
    client = _client_with(llm_router=router)
    res = client.post(
        "/api/voice", files={"file": ("a.webm", io.BytesIO(b"audio"), "audio/webm")}, headers=_headers("u1")
    )
    assert res.status_code == 503


def test_image_returns_503_without_provider():
    router = MagicMock()
    router.is_configured.return_value = False
    client = _client_with(llm_router=router, cache=None, budget_tracker=None)
    res = client.post(
        "/api/image", files={"file": ("a.jpg", io.BytesIO(b"\xff\xd8img"), "image/jpeg")}, headers=_headers("u1")
    )
    assert res.status_code == 503


def test_image_provider_failure_is_not_faked_and_hides_details():
    router = MagicMock()
    router.is_configured.return_value = True
    router.vision_complete = AsyncMock(side_effect=RuntimeError("secret-internal-detail"))
    client = _client_with(llm_router=router, cache=None, budget_tracker=None)
    res = client.post(
        "/api/image", files={"file": ("a.jpg", io.BytesIO(b"\xff\xd8img"), "image/jpeg")}, headers=_headers("u1")
    )
    assert res.status_code == 502
    assert "secret-internal-detail" not in res.text


@pytest.mark.asyncio
async def test_vision_complete_raises_instead_of_returning_fake_findings():
    router = LLMRouter(gemini_api_key="k", groq_api_key="")
    failing = MagicMock()
    failing.aio.models.generate_content = AsyncMock(side_effect=RuntimeError("quota"))
    router.gemini_client = failing
    with pytest.raises(RuntimeError, match="vision"):
        await router.vision_complete(b"\xff\xd8img", "hash")


# ---- 9, 10: ownership -----------------------------------------------------------------------

def _seed_completed_session(redis, owner: str):
    sid = str(uuid4())

    async def seed():
        await redis.hset(f"session:{sid}:meta", mapping={"owner_id": owner})
        event = json.dumps({"timestamp_ms": 1, "event": {"type": "x", "owner": owner}})
        await redis.rpush(f"session:{sid}:events", event)

    return sid, seed


def test_recordings_are_private_to_their_owner():
    import asyncio

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    orch = SimpleNamespace(get_session_status=AsyncMock(return_value={"status": "done", "complete": True}))
    client = _client_with(redis=redis, orchestrator=orch)

    sid_a, seed_a = _seed_completed_session(redis, "alice")
    sid_b, seed_b = _seed_completed_session(redis, "bob")
    asyncio.run(seed_a())
    asyncio.run(seed_b())

    assert client.post(f"/api/demo/record/{sid_a}?name=mine", headers=_headers("alice")).status_code == 200
    assert client.get("/api/demo/recordings", headers=_headers("bob")).json() == {"recordings": []}
    assert client.get("/api/demo/recordings", headers=_headers("alice")).json() == {"recordings": ["mine"]}
    assert client.post("/api/demo/replay/mine", headers=_headers("bob")).status_code == 404

    # Bob saving under the same name must not overwrite Alice's recording.
    assert client.post(f"/api/demo/record/{sid_b}?name=mine", headers=_headers("bob")).status_code == 200
    stored = asyncio.run(redis.keys("demo:recording:*"))
    assert len(stored) == 2

    # Glob characters in a name cannot widen a lookup.
    assert client.post(f"/api/demo/record/{sid_a}?name=*", headers=_headers("alice")).status_code == 422


def test_image_session_id_requires_ownership():
    import asyncio

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    sid = str(uuid4())
    asyncio.run(
        redis.hset(f"session:{sid}:meta", mapping={"owner_id": "alice"})
    )
    router = MagicMock()
    router.is_configured.return_value = True
    router.vision_complete = AsyncMock(
        return_value={"findings": [], "content_type": "ocr", "usage": {"prompt_tokens": 5, "completion_tokens": 5}}
    )
    tracker = MagicMock(record=AsyncMock())
    client = _client_with(redis=redis, llm_router=router, cache=None, budget_tracker=tracker)

    def upload(user):
        return client.post(
            f"/api/image?session_id={sid}",
            files={"file": ("a.jpg", io.BytesIO(b"\xff\xd8img"), "image/jpeg")},
            headers=_headers(user),
        )

    assert upload("mallory").status_code == 404
    tracker.record.assert_not_called()
    assert upload("alice").status_code == 200
