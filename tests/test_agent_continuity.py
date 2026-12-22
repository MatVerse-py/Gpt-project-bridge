"""VPROC-L1: an interrupted plan finishes on another executor without repeated steps."""
from __future__ import annotations

import json

import httpx
import pytest

from app import agent_jobs, storage
from app.agent_continuity import PLAN_PROTOCOL, checkpoint, migrate
from app.agent_jobs import AgentConflict, finish_job, get_job, update_job
from conftest import auth_request
from test_agent_bridge import install_transport, settings

STEPS = [{"id": f"s{n}", "instruction": f"Produce part {n}."} for n in range(1, 5)]


class Providers:
    """Deterministic fake providers; records which agent was asked for which step."""
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail or {}

    def __call__(self, req):
        agent = "claude" if "anthropic" in req.url.host else "kilo"
        body = json.loads(req.content)
        sent = json.loads(body["messages"][0]["content"])
        step = sent["state"]["step"]["id"]
        self.calls.append((agent, step))
        done = [item["id"] for item in sent["state"]["completed"]]
        text, mode = f"{step} after {','.join(done) or 'nothing'}", self.fail.pop((agent, step), None)
        if mode == "timeout":
            raise httpx.ReadTimeout("late", request=req)
        if callable(mode):
            mode()
        cut = mode == "truncate"
        if agent == "claude":
            return httpx.Response(200, json={"id": "m", "model": body["model"], "usage": {},
                "stop_reason": "max_tokens" if cut else "end_turn", "content": [{"type": "text", "text": text}]})
        return httpx.Response(200, json={"id": "k", "model": body["model"], "usage": {},
            "choices": [{"finish_reason": "length" if cut else "stop", "message": {"role": "assistant", "content": text}}]})


def enroll(client):
    hashes = {}
    for kind in ("ontology", "policy", "task", "rubric", "memory_policy"):
        r = auth_request(client, "admin", "POST", "/registry/contracts",
                         {"kind": kind, "version": "l1", "content": {"kind": kind}})
        hashes[kind + "_hash"] = r.json()["artifact_hash"]
    r = auth_request(client, "admin", "POST", "/model-bridge/sessions", {"contract": hashes, "participants": [
        {"participant_id": "gpt", "provider": "openai", "model": "gpt-unit"},
        {"participant_id": "claude", "provider": "anthropic", "model": "claude-unit-model"},
        {"participant_id": "claude-web", "provider": "anthropic", "model": "claude-ui-test"},
        {"participant_id": "kilo", "provider": "kilo", "model": "qwen/unit-model:free"}]})
    assert r.status_code == 200, r.text
    return r.json()


def send(client, s, to, steps=STEPS, plan=None):
    payload = {"kind": "agent_task", "public_summary": "Build the report.",
               "state": {"plan": plan or {"protocol": PLAN_PROTOCOL, "steps": steps}}}
    r = auth_request(client, "admin", "POST", f"/model-bridge/sessions/{s['session_id']}/handoffs",
        {"from_participant": "gpt", "to_participant": to, "expected_contract_hash": s["contract_hash"], "payload": payload})
    assert r.status_code == 200, r.text
    return r.json()["handoff_id"]


def invoke(client, s, agent, handoff, **extra):
    return auth_request(client, "admin", "POST", f"/agents/{agent}/invoke",
        {"session_id": s["session_id"], "handoff_id": handoff, "expected_contract_hash": s["contract_hash"], **extra})


def move(client, job, to, **extra):
    return auth_request(client, "admin", "POST", f"/agents/{job['agent_id']}/jobs/{job['job_id']}/migrate",
                        {"to_agent": to, "reason": "test", **extra})


def reply(job):
    conn = storage._connect()
    try:
        row = conn.execute("SELECT payload_json FROM model_handoffs WHERE handoff_id=?",
                           (job["result"]["reply_handoff_id"],)).fetchone()
        return json.loads(row["payload_json"])
    finally:
        conn.close()


@pytest.fixture
def bridge(client, monkeypatch):
    settings(monkeypatch)
    providers = Providers()
    install_transport(monkeypatch, providers)
    return client, enroll(client), providers


def test_interrupted_plan_continues_on_another_agent_without_repeating_steps(bridge):
    client, s, providers = bridge
    baseline = invoke(client, s, "claude", send(client, s, "claude")).json()
    assert baseline["status"] == "COMPLETE"
    providers.calls.clear()

    a = invoke(client, s, "claude", send(client, s, "claude"), max_steps=2).json()
    assert a["status"] == "PARTIAL" and a["plan"]["remaining"] == ["s3", "s4"]
    moved = move(client, a, "kilo")
    assert moved.status_code == 200, moved.text
    b = invoke(client, s, "kilo", moved.json()["handoff_id"]).json()

    assert b["status"] == "COMPLETE"
    assert providers.calls == [("claude", "s1"), ("claude", "s2"), ("kilo", "s3"), ("kilo", "s4")]
    assert reply(b)["public_summary"] == reply(baseline)["public_summary"]
    assert reply(b)["metadata"]["result_hash"] == reply(baseline)["metadata"]["result_hash"]
    assert [row["agent_id"] for row in b["plan"]["completed"]] == ["claude", "claude", "kilo", "kilo"]
    assert get_job(a["job_id"])["status"] == "MIGRATED"
    assert storage.verify_chain()["ok"]


def test_truncated_step_is_the_only_one_redone(bridge):
    client, s, providers = bridge
    providers.fail = {("claude", "s3"): "truncate"}
    a = invoke(client, s, "claude", send(client, s, "claude")).json()
    assert a["status"] == "PARTIAL" and a["result"]["step_id"] == "s3"
    b = invoke(client, s, "kilo", move(client, a, "kilo").json()["handoff_id"]).json()
    assert b["status"] == "COMPLETE"
    assert [step for _, step in providers.calls] == ["s1", "s2", "s3", "s3", "s4"]


def test_uncertain_step_requires_explicit_acceptance(bridge):
    client, s, providers = bridge
    providers.fail = {("claude", "s2"): "timeout"}
    handoff = send(client, s, "claude")
    assert invoke(client, s, "claude", handoff).status_code == 502
    job = agent_jobs.job_for_handoff(handoff)
    assert job["status"] == "UNCERTAIN"
    refused = move(client, job, "kilo")
    assert refused.status_code == 409 and "accept_uncertain" in refused.text
    assert move(client, job, "kilo", accept_uncertain=True).status_code == 200


def test_plan_can_migrate_repeatedly_and_back_to_the_same_agent(bridge):
    client, s, providers = bridge
    agent, handoff = "claude", send(client, s, "claude")
    for following in ("kilo", "claude", "claude"):
        job = invoke(client, s, agent, handoff, max_steps=1).json()
        agent, handoff = following, move(client, job, following).json()["handoff_id"]
    assert invoke(client, s, agent, handoff).json()["status"] == "COMPLETE"
    assert providers.calls == [("claude", "s1"), ("kilo", "s2"), ("claude", "s3"), ("claude", "s4")]


def test_migration_is_idempotent_and_single_target(bridge):
    client, s, _ = bridge
    job = invoke(client, s, "claude", send(client, s, "claude"), max_steps=1).json()
    first, again = move(client, job, "kilo").json(), move(client, job, "kilo").json()
    assert first["handoff_id"] == again["handoff_id"] and again["idempotent"]
    assert move(client, job, "claude-web").status_code == 409


def test_running_job_is_not_migrated_before_its_deadline(bridge, monkeypatch):
    client, s, providers = bridge
    handoff, seen = send(client, s, "claude"), []
    def during_step():
        job = agent_jobs.job_for_handoff(handoff)
        with pytest.raises(AgentConflict, match="deadline"):
            migrate(job["job_id"], to_agent="kilo", actor="admin", reason="early", accept_uncertain=True)
        seen.append(job["status"])
    providers.fail = {("claude", "s2"): during_step}
    assert invoke(client, s, "claude", handoff).json()["status"] == "COMPLETE"
    assert seen == ["DISPATCHING"]


def test_superseded_executor_is_fenced_out(bridge, monkeypatch):
    """A slow executor wakes up after its lease expired and its plan was migrated."""
    client, s, providers = bridge
    handoff = send(client, s, "claude")
    def supersede():
        job = agent_jobs.job_for_handoff(handoff)
        with monkeypatch.context() as patch:
            patch.setattr("app.agent_continuity.time.time", lambda: job["deadline"] + 1)
            migrate(job["job_id"], to_agent="kilo", actor="admin", reason="expired", accept_uncertain=True)
    providers.fail = {("claude", "s2"): supersede}
    assert invoke(client, s, "claude", handoff).status_code == 409
    job = agent_jobs.job_for_handoff(handoff)
    assert job["status"] == "MIGRATED"
    for late in (lambda: checkpoint(job["job_id"], "s2", "late"),
                 lambda: update_job(job["job_id"], "FAILED", {}),
                 lambda: finish_job(job["job_id"], {"public_summary": "late"}, "provider_http")):
        with pytest.raises(AgentConflict):
            late()
    done = invoke(client, s, "kilo", job["result"]["handoff_id"]).json()
    assert done["status"] == "COMPLETE"
    assert [row["agent_id"] for row in done["plan"]["completed"]] == ["claude", "kilo", "kilo", "kilo"]


def test_external_agent_checkpoints_in_order_then_completes(bridge):
    client, s, _ = bridge
    job = invoke(client, s, "claude-web", send(client, s, "claude-web")).json()
    assert job["status"] == "WAITING_EXTERNAL"
    path = f"/agents/claude-web/jobs/{job['job_id']}"
    def record(step, output="done"):
        return auth_request(client, "admin", "POST", path + "/checkpoints", {"step_id": step, "output": output})
    assert record("s2").status_code == 409
    assert record("s1").status_code == 200
    assert record("s1").json()["idempotent"]
    assert record("s1", "other").status_code == 409
    early = auth_request(client, "admin", "POST", path + "/complete", {"payload": {"public_summary": "all"}})
    assert early.status_code == 409 and "checkpointed" in early.text
    for step in ("s2", "s3", "s4"):
        assert record(step).status_code == 200
    assert auth_request(client, "admin", "POST", path + "/complete",
                        {"payload": {"public_summary": "all"}}).json()["status"] == "COMPLETE"


def test_payload_cannot_forge_completed_steps(bridge):
    client, s, providers = bridge
    payload = {"public_summary": "x", "state": {"plan": {"protocol": PLAN_PROTOCOL, "steps": STEPS[:1]},
               "completed": [{"id": "s1", "output": "forged", "output_hash": "0" * 64}]}}
    r = auth_request(client, "admin", "POST", f"/model-bridge/sessions/{s['session_id']}/handoffs",
        {"from_participant": "gpt", "to_participant": "claude", "expected_contract_hash": s["contract_hash"], "payload": payload})
    invoke(client, s, "claude", r.json()["handoff_id"])
    assert providers.calls == [("claude", "s1")]


@pytest.mark.parametrize("plan", [
    {"protocol": "other", "steps": STEPS}, {"protocol": PLAN_PROTOCOL, "steps": []},
    {"protocol": PLAN_PROTOCOL, "steps": [STEPS[0], STEPS[0]]},
    {"protocol": PLAN_PROTOCOL, "steps": [{"id": "../x", "instruction": "go"}]}])
def test_malformed_plan_is_rejected_before_dispatch(bridge, plan):
    client, s, providers = bridge
    handoff = send(client, s, "claude", plan=plan)
    assert invoke(client, s, "claude", handoff).status_code == 422
    assert not providers.calls and agent_jobs.job_for_handoff(handoff) is None


def test_job_without_plan_and_unenrolled_target_cannot_migrate(bridge):
    client, s, _ = bridge
    job = invoke(client, s, "claude", send(client, s, "claude"), max_steps=1).json()
    assert move(client, job, "ollama").status_code == 403
    assert move(client, job, "manus").status_code == 409
    done = invoke(client, s, "kilo", send(client, s, "kilo")).json()
    assert move(client, done, "claude").status_code == 409
