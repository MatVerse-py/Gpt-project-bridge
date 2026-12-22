from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

import conftest
from app import storage
from app.agent_mcp import BridgeMCP
from conftest import auth_request
from test_agent_bridge import install_transport, settings
from test_agent_continuity import enroll

CITIZENS = ["claude", "claude-web", "gpt", "kilo"]


@pytest.fixture
def council(client, monkeypatch):
    settings(monkeypatch)
    for name in ("claude", "kilo", "claude-web"):
        monkeypatch.setitem(conftest.PRINCIPALS, name, {"secret": name.ljust(32, "x"),
            "capabilities": ["council:read", "council:speak", "council:vote"]})
    monkeypatch.setitem(conftest.PRINCIPALS["gpt"], "capabilities", ["council:read", "council:speak", "council:vote", "council:ratify"])
    monkeypatch.setenv("MATVERSE_PRINCIPALS_JSON", json.dumps(conftest.PRINCIPALS))
    session = enroll(client)
    r = auth_request(client, "admin", "POST", "/councils", {"session_id": session["session_id"]})
    assert r.status_code == 200, r.text
    assert sorted(r.json()["citizens"]) == CITIZENS
    return session, "/councils/" + r.json()["council_id"]


def post(client, who, path, body):
    return auth_request(client, who, "POST", path, body)


def turn(client, path, office, task="t1", **extra):
    return post(client, "admin", path + "/assignments", {"office": office, "task_ref": task, **extra})


def ballot(client, path, choices, **proposal):
    pid = post(client, "gpt", path + "/proposals", {"text": "motion", **proposal}).json()["proposal_id"]
    route = f"{path}/proposals/{pid}"
    for citizen, choice in choices.items():
        assert post(client, citizen, route + "/votes", {"citizen": citizen, "choice": choice}).status_code == 200
    return route


def test_only_a_citizen_uses_its_own_voice(client, council):
    _, path = council
    assert post(client, "claude", path + "/messages", {"citizen": "claude", "text": "hello"}).status_code == 200
    assert post(client, "claude", path + "/messages", {"citizen": "kilo", "text": "forged"}).status_code == 403
    assert post(client, "admin", path + "/messages", {"citizen": "kilo", "text": "forged"}).status_code == 403
    assert post(client, "claude", path + "/assignments", {"office": "executor", "task_ref": "t"}).status_code == 403


def test_relay_takes_words_and_vote_from_the_agents_own_reply(client, council, monkeypatch):
    session, path = council
    pid = post(client, "gpt", path + "/proposals", {"text": "motion"}).json()["proposal_id"]
    answers = ["Reasoning.\nVOTE: AGAINST", "VOTE: FOR\nVOTE: AGAINST"]
    install_transport(monkeypatch, lambda req: httpx.Response(200, json={"id": "m", "model": "claude-unit-model",
        "stop_reason": "end_turn", "usage": {}, "content": [{"type": "text", "text": answers.pop(0)}]}))
    def ask(state):
        h = post(client, "admin", f"/model-bridge/sessions/{session['session_id']}/handoffs", {"from_participant": "gpt",
            "to_participant": "claude", "expected_contract_hash": session["contract_hash"],
            "payload": {"public_summary": "Vote.", "state": state}}).json()["handoff_id"]
        return post(client, "admin", "/agents/claude/invoke", {"session_id": session["session_id"], "handoff_id": h,
            "expected_contract_hash": session["contract_hash"]}).json()["job_id"]
    route = f"{path}/proposals/{pid}/votes"
    job = ask({"proposal_id": pid})
    assert post(client, "admin", route, {"citizen": "kilo", "job_id": job}).status_code == 403
    assert post(client, "admin", path + "/messages", {"citizen": "claude", "job_id": job}).status_code == 403
    assert post(client, "admin", route, {"citizen": "claude", "job_id": job}).json()["choice"] == "AGAINST"
    assert post(client, "admin", route, {"citizen": "claude", "job_id": ask({"proposal_id": pid})}).status_code == 422
    assert post(client, "admin", route, {"citizen": "claude", "job_id": "aj_" + "0" * 32}).status_code == 403


def test_rotation_shares_load_and_keeps_a_reviewer(client, council):
    _, path = council
    holders = [turn(client, path, "executor").json()["citizen"] for _ in range(6)]
    assert all(a != b for a, b in zip(holders, holders[1:]))
    assert {holders.count(c) for c in set(holders)} == {2} and len(set(holders)) == 3
    reviewer = turn(client, path, "reviewer").json()["citizen"]
    assert reviewer not in holders
    assert turn(client, path, "executor").json()["citizen"] != reviewer
    assert turn(client, path, "executor", "t2", exclude=CITIZENS).status_code == 409


def test_votes_are_final_and_counted_only_when_complete(client, council):
    _, path = council
    route = ballot(client, path, {"claude": "FOR", "kilo": "FOR", "gpt": "FOR"})
    assert post(client, "claude", route + "/votes", {"citizen": "claude", "choice": "AGAINST"}).status_code == 409
    assert post(client, "admin", route + "/close", {}).status_code == 409
    post(client, "claude-web", route + "/votes", {"citizen": "claude-web", "choice": "AGAINST"})
    assert post(client, "admin", route + "/close", {}).json()["status"] == "APPROVED"


@pytest.mark.parametrize("choices,expected", [
    ({"claude": "FOR", "kilo": "FOR"}, "NO_QUORUM"),
    ({"claude": "FOR", "kilo": "AGAINST", "gpt": "ABSTAIN"}, "REJECTED"),
    ({"claude": "FOR", "kilo": "ABSTAIN", "gpt": "ABSTAIN"}, "APPROVED")])
def test_result_after_the_voting_window(client, council, monkeypatch, choices, expected):
    _, path = council
    route = ballot(client, path, choices)
    conn = storage._connect()
    conn.execute("UPDATE council_proposals SET closes_at=0")
    conn.commit()
    conn.close()
    assert post(client, "claude-web", route + "/votes", {"citizen": "claude-web", "choice": "FOR"}).status_code == 409
    assert post(client, "admin", route + "/close", {}).json()["status"] == expected


def test_amendment_needs_a_vote_and_a_human(client, council):
    _, path = council
    everyone = dict.fromkeys(CITIZENS, "FOR")
    route = ballot(client, path, everyone, amendment={"rotation.max_steps_per_turn": 5})
    assert post(client, "admin", route + "/ratify", {}).status_code == 409
    assert post(client, "admin", route + "/close", {}).json()["status"] == "AWAITING_RATIFICATION"
    assert turn(client, path, "executor").json()["max_steps"] == 2
    assert post(client, "gpt", route + "/ratify", {}).status_code == 403
    assert post(client, "admin", route + "/ratify", {}).json()["version"] == 2
    assert turn(client, path, "executor").json()["max_steps"] == 5
    for bad in ({"offices.executor": 1}, {"voting.quorum_percent": 1}, {}):
        assert post(client, "gpt", path + "/proposals", {"text": "x", "amendment": bad}).status_code == 422
    assert storage.verify_chain()["ok"]


def test_mcp_client_speaks_and_votes_as_itself(client, council, monkeypatch):
    _, path = council
    pid = post(client, "gpt", path + "/proposals", {"text": "motion"}).json()["proposal_id"]
    mcp = BridgeMCP()
    monkeypatch.setenv("MATVERSE_AGENT_PRINCIPAL", "claude-web")
    monkeypatch.setattr(mcp, "_request", lambda method, route, body=None: auth_request(client, "claude-web", method, route, body).json())
    cid = path.rsplit("/", 1)[1]
    mcp.call("bridge_council_speak", {"council_id": cid, "text": "present"})
    mcp.call("bridge_council_vote", {"council_id": cid, "proposal_id": pid, "choice": "FOR"})
    seen = mcp.call("bridge_council_read", {"council_id": cid})
    assert seen["messages"][0]["citizen"] == "claude-web"
    assert seen["proposals"][0]["votes"] == {"claude-web": "FOR"}
    with pytest.raises(ValueError):
        mcp.call("bridge_council_read", {"council_id": "../agents"})


def test_simulated_meeting_script(tmp_path):
    script = Path(__file__).parents[1] / "scripts" / "agent_council.py"
    run = subprocess.run([sys.executable, str(script), "--simulate", "--topic", "T"] + ["--step", "a"] * 5,
                         capture_output=True, text=True, cwd=tmp_path, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "SIMULATION" in run.stdout and "COMPLETE" in run.stdout and "No problems found" in run.stdout


def test_council_list_is_limited_to_participants(client, council, monkeypatch):
    _, path = council
    monkeypatch.setitem(conftest.PRINCIPALS, "outsider", {"secret": "o" * 32, "capabilities": ["council:read"]})
    monkeypatch.setenv("MATVERSE_PRINCIPALS_JSON", json.dumps(conftest.PRINCIPALS))
    listed = lambda who: auth_request(client, who, "GET", "/councils").json()["councils"]
    assert ["/councils/" + c["council_id"] for c in listed("claude")] == [path]
    assert listed("outsider") == []
    assert auth_request(client, "outsider", "GET", path).status_code == 403
