"""CHECKPOINT and MIGRATE: continue a declared plan on another executor.

A handoff opts in by declaring its steps under ``state.plan``. Each finished step
is stored once per plan. MIGRATE closes the current job and opens a new handoff
that carries only the remaining steps, so the one-job-per-handoff rule still holds.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from . import storage
from .agent_jobs import LEASE_SECONDS, AgentConflict, _schema
from .core import stable_hash
from .model_bridge import build_handoff_digest

PLAN_PROTOCOL = "matverse.vproc-l1.v1"
MAX_STEPS = 50
MAX_ROOT_BYTES = 24_000
MAX_OUTPUT_BYTES = 90_000  # Total per plan, so a migrated handoff fits the 128000-byte limit.
STEP_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
# Asynchronous or tool-driven transports cannot be stopped between two steps.
UNSUPPORTED_TRANSPORTS = {"manus_tasks_v2", "base44_mcp"}
# These executors have stopped, and the unfinished step is known to be unfinished.
STOPPED = {"PARTIAL", "FAILED"}


def _size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def parse_plan(payload: dict[str, Any]) -> list[dict[str, str]] | None:
    """Return the declared steps, or None when the handoff does not opt in."""
    state = payload.get("state")
    if not isinstance(state, dict) or "plan" not in state:
        return None
    plan = state["plan"]
    if not isinstance(plan, dict) or set(plan) != {"protocol", "steps"} or plan["protocol"] != PLAN_PROTOCOL:
        raise ValueError(f"state.plan must declare protocol {PLAN_PROTOCOL} and steps")
    steps = plan["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError(f"a plan requires 1 to {MAX_STEPS} steps")
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"id", "instruction"}:
            raise ValueError("each step requires exactly an id and an instruction")
        if not isinstance(step["id"], str) or not STEP_ID.fullmatch(step["id"]):
            raise ValueError("invalid step id")
        if not isinstance(step["instruction"], str) or not step["instruction"].strip():
            raise ValueError("a step instruction must be a nonempty string")
    if len({step["id"] for step in steps}) != len(steps):
        raise ValueError("step ids must be unique")
    if _size(payload) > MAX_ROOT_BYTES:
        raise ValueError(f"a planned handoff is limited to {MAX_ROOT_BYTES} bytes")
    return steps


def load_progress(conn, handoff_id: str) -> dict[str, Any] | None:
    """Rebuild plan state from the root handoff and stored checkpoints only.

    Progress claimed inside a caller-supplied payload is never trusted.
    """
    moved = conn.execute("SELECT plan_id FROM agent_migrations WHERE to_handoff_id=?", (handoff_id,)).fetchone()
    plan_id = moved["plan_id"] if moved else handoff_id
    root = conn.execute("SELECT payload_json FROM model_handoffs WHERE handoff_id=?", (plan_id,)).fetchone()
    if root is None:
        return None
    payload = json.loads(root["payload_json"])
    try:
        steps = parse_plan(payload)
    except ValueError:
        return None  # Invocation rejects a malformed plan before any job exists.
    if steps is None:
        return None
    rows = conn.execute("""SELECT step_id,agent_id,job_id,output_text,output_hash,created_at
        FROM agent_checkpoints WHERE plan_id=? ORDER BY step_index""", (plan_id,)).fetchall()
    completed = [dict(row) for row in rows]
    return {"plan_id": plan_id, "root_payload": payload, "steps": steps, "completed": completed,
            "remaining": steps[len(completed):]}


def progress_for_handoff(handoff_id: str) -> dict[str, Any] | None:
    conn = storage._connect()
    try:
        _schema(conn)
        return load_progress(conn, handoff_id)
    finally:
        conn.close()


def progress_view(progress: dict[str, Any]) -> dict[str, Any]:
    return {"plan_id": progress["plan_id"],
            "completed": [{k: row[k] for k in ("step_id", "agent_id", "output_hash")} for row in progress["completed"]],
            "remaining": [step["id"] for step in progress["remaining"]]}


def _carried(progress: dict[str, Any]) -> list[dict[str, str]]:
    return [{"id": row["step_id"], "output": row["output_text"], "output_hash": row["output_hash"]}
            for row in progress["completed"]]


def step_payload(progress: dict[str, Any], step: dict[str, str]) -> dict[str, Any]:
    """What one provider call sees: this step and the outputs it may build on."""
    root = progress["root_payload"]
    state = {k: v for k, v in root["state"].items() if k != "plan"}
    state.update({"plan_id": progress["plan_id"], "step": step, "completed": _carried(progress)})
    return {"kind": "agent_step", "public_summary": root.get("public_summary", ""), "state": state}


def final_payload(progress: dict[str, Any]) -> dict[str, Any]:
    outputs = [{"id": row["step_id"], "output_hash": row["output_hash"]} for row in progress["completed"]]
    return {"kind": "agent_reply",
            "public_summary": "\n\n".join(row["output_text"] for row in progress["completed"]),
            "state": {"plan_id": progress["plan_id"], "steps": outputs},
            # Independent of which executor ran each step.
            "metadata": {"result_hash": stable_hash(outputs)}}


def checkpoint(job_id: str, step_id: str, output: str) -> dict[str, Any]:
    """Store the next step's result once and renew the job's lease."""
    if not isinstance(output, str) or not output.strip():
        raise ValueError("a checkpoint requires a nonempty output")
    conn = storage._connect()
    try:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        job = conn.execute("SELECT * FROM agent_jobs WHERE job_id=?", (job_id,)).fetchone()
        if job is None:
            raise LookupError("agent job not found")
        progress = load_progress(conn, job["handoff_id"])
        if progress is None:
            raise AgentConflict("job has no declared plan")
        digest = stable_hash({"step_id": step_id, "output": output})
        stored = next((row for row in progress["completed"] if row["step_id"] == step_id), None)
        if stored:
            if stored["output_hash"] != digest:
                raise AgentConflict("a completed step cannot be replaced")
            conn.commit()
            return {**progress_view(progress), "idempotent": True}
        # Fencing: a superseded executor can no longer write into the plan.
        if job["status"] not in {"DISPATCHING", "WAITING_EXTERNAL"}:
            raise AgentConflict("job no longer owns this plan")
        if not progress["remaining"] or progress["remaining"][0]["id"] != step_id:
            raise AgentConflict("checkpoint must follow the declared step order")
        if sum(_size(row["output_text"]) for row in progress["completed"]) + _size(output) > MAX_OUTPUT_BYTES:
            raise ValueError(f"plan outputs are limited to {MAX_OUTPUT_BYTES} bytes")
        conn.execute("INSERT INTO agent_checkpoints VALUES(?,?,?,?,?,?,?,?)",
                     (progress["plan_id"], step_id, len(progress["completed"]), job_id, job["agent_id"],
                      output, digest, storage._now()))
        conn.execute("UPDATE agent_jobs SET deadline=? WHERE job_id=?", (int(time.time()) + LEASE_SECONDS, job_id))
        storage._append_ledger_tx(conn, {"event_type": "AGENT_CHECKPOINT", "plan_id": progress["plan_id"],
            "job_id": job_id, "agent_id": job["agent_id"], "step_id": step_id, "output_hash": digest}, "PASS")
        updated = load_progress(conn, job["handoff_id"])
        conn.commit()
        return {**progress_view(updated), "idempotent": False}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def migrate(job_id: str, *, to_agent: str, actor: str, reason: str, accept_uncertain: bool = False) -> dict[str, Any]:
    """Close a job and hand its remaining steps to another enrolled agent."""
    conn = storage._connect()
    try:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        job = conn.execute("SELECT * FROM agent_jobs WHERE job_id=?", (job_id,)).fetchone()
        if job is None:
            raise LookupError("agent job not found")
        progress = load_progress(conn, job["handoff_id"])
        if progress is None:
            raise AgentConflict("job has no declared plan")
        view = progress_view(progress)
        prior = conn.execute("SELECT * FROM agent_migrations WHERE from_job_id=?", (job_id,)).fetchone()
        if prior:
            if prior["to_agent"] != to_agent:
                raise AgentConflict("job was already migrated to another agent")
            conn.commit()
            return {**view, "from_job_id": job_id, "to_agent": to_agent,
                    "handoff_id": prior["to_handoff_id"], "idempotent": True}
        if job["status"] == "COMPLETE":
            raise AgentConflict("completed job cannot be migrated")
        if job["status"] == "DISPATCHING" and int(time.time()) <= job["deadline"]:
            raise AgentConflict("executor may still be running; wait for the job deadline")
        # An external agent handing over its own work knows where it stopped.
        voluntary = job["status"] == "WAITING_EXTERNAL" and actor == job["agent_id"]
        if job["status"] not in STOPPED and not voluntary and not accept_uncertain:
            raise AgentConflict("the step in flight may have run; set accept_uncertain to repeat it")
        source = conn.execute("SELECT * FROM model_handoffs WHERE handoff_id=?", (job["handoff_id"],)).fetchone()
        session = conn.execute("SELECT * FROM model_sessions WHERE session_id=?", (job["session_id"],)).fetchone()
        if source["status"] != "PENDING":
            raise AgentConflict("source handoff was already acknowledged")
        if session["contract_hash"] != job["contract_hash"]:
            raise PermissionError("frozen contract hash mismatch")
        if to_agent not in {p["participant_id"] for p in json.loads(session["participants_json"])}:
            raise PermissionError("target agent is not enrolled in this session")
        if to_agent == source["from_participant"]:
            raise AgentConflict("the requester cannot execute its own handoff")
        root = progress["root_payload"]
        payload = {**root, "state": {**{k: v for k, v in root["state"].items() if k != "plan"},
            "plan": {"protocol": PLAN_PROTOCOL, "steps": progress["remaining"]},
            "plan_id": progress["plan_id"], "completed": _carried(progress)}}
        sequence = conn.execute("SELECT COALESCE(MAX(session_seq),0)+1 n FROM model_handoffs WHERE session_id=?",
                                (job["session_id"],)).fetchone()["n"]
        digest = build_handoff_digest(session_id=job["session_id"], sequence=sequence,
            from_participant=source["from_participant"], to_participant=to_agent,
            parent_handoff_id=source["handoff_id"], payload=payload, frozen_contract_hash=job["contract_hash"])
        handoff_id, now = "mh_" + digest[:32], storage._now()
        conn.execute("""INSERT INTO model_handoffs(
            handoff_id,session_id,session_seq,from_participant,to_participant,parent_handoff_id,
            payload_json,payload_hash,contract_hash,status,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,'PENDING',?)""",
            (handoff_id, job["session_id"], sequence, source["from_participant"], to_agent,
             source["handoff_id"], storage._canonical_json(payload), digest, job["contract_hash"], now))
        conn.execute("UPDATE model_handoffs SET status='ACKED',acked_at=? WHERE handoff_id=?", (now, source["handoff_id"]))
        conn.execute("INSERT INTO agent_migrations VALUES(?,?,?,?,?,?,?)",
                     (job_id, handoff_id, progress["plan_id"], to_agent, actor, reason, now))
        result = {**json.loads(job["result_json"]), "previous_status": job["status"],
                  "migrated_to": to_agent, "handoff_id": handoff_id, "reason": reason}
        conn.execute("UPDATE agent_jobs SET status='MIGRATED',result_json=? WHERE job_id=?",
                     (storage._canonical_json(result), job_id))
        storage._append_ledger_tx(conn, {"event_type": "AGENT_MIGRATED", "plan_id": progress["plan_id"],
            "from_job_id": job_id, "from_agent": job["agent_id"], "to_agent": to_agent, "handoff_id": handoff_id,
            "previous_status": job["status"], "accept_uncertain": accept_uncertain,
            "completed_steps": len(progress["completed"]), "actor": actor, "reason": reason}, "PASS")
        conn.commit()
        return {**view, "from_job_id": job_id, "to_agent": to_agent, "handoff_id": handoff_id, "idempotent": False}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def with_progress(job: dict[str, Any]) -> dict[str, Any]:
    progress = progress_for_handoff(job["handoff_id"])
    return {**job, "plan": progress_view(progress)} if progress else job

