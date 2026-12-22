"""Agent council: identity, offices, rotation, conversation and voting.

The council organizes agents that are already enrolled in a model session. It is
advisory: nothing here grants a capability, reads a credential or skips the gate.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import storage
from .agent_jobs import AgentConflict, _schema as _job_schema
from .agent_runtime import AGENTS
from .auth import Principal, require_capability
from .core import stable_hash

CONSTITUTION = json.loads(Path(__file__).with_name("council_constitution_v1.json").read_text(encoding="utf-8"))
CHOICES = ("FOR", "AGAINST", "ABSTAIN")
VOTE_LINE = re.compile(r"^VOTE: (FOR|AGAINST|ABSTAIN)$", re.MULTILINE)
# Only these values can be amended, and only inside these bounds.
AMENDABLE = {
    "rotation.max_steps_per_turn": (1, 20),
    "rotation.cooldown_turns": (0, 10),
    "voting.quorum_percent": (50, 100),
    "voting.approval_percent": (50, 90),
    "voting.window_seconds": (60, 604_800),
}


def _connect():
    conn = storage._connect()
    _job_schema(conn)
    conn.execute("""CREATE TABLE IF NOT EXISTS councils(
        council_id TEXT PRIMARY KEY, session_id TEXT NOT NULL UNIQUE, constitution_json TEXT NOT NULL,
        version INTEGER NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        FOREIGN KEY(session_id) REFERENCES model_sessions(session_id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS council_messages(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, council_id TEXT NOT NULL, citizen TEXT NOT NULL,
        text TEXT NOT NULL, job_id TEXT UNIQUE, created_at TEXT NOT NULL,
        FOREIGN KEY(council_id) REFERENCES councils(council_id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS council_assignments(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, council_id TEXT NOT NULL, office TEXT NOT NULL,
        citizen TEXT NOT NULL, task_ref TEXT NOT NULL, created_at TEXT NOT NULL,
        FOREIGN KEY(council_id) REFERENCES councils(council_id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS council_proposals(
        proposal_id TEXT PRIMARY KEY, council_id TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
        amendment_json TEXT, proposer TEXT NOT NULL, status TEXT NOT NULL, base_version INTEGER NOT NULL,
        closes_at INTEGER NOT NULL, created_at TEXT NOT NULL,
        FOREIGN KEY(council_id) REFERENCES councils(council_id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS council_votes(
        proposal_id TEXT NOT NULL, citizen TEXT NOT NULL, choice TEXT NOT NULL, job_id TEXT,
        created_at TEXT NOT NULL, PRIMARY KEY(proposal_id,citizen),
        FOREIGN KEY(proposal_id) REFERENCES council_proposals(proposal_id))""")
    conn.commit()
    return conn


class _Transaction:
    """BEGIN IMMEDIATE, then commit on success or roll back on any error."""
    def __enter__(self):
        self.conn = _connect()
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, kind, *_):
        try:
            self.conn.rollback() if kind else self.conn.commit()
        finally:
            self.conn.close()


def _load(conn, council_id: str) -> dict[str, Any]:
    row = conn.execute("""SELECT c.*,s.participants_json FROM councils c
        JOIN model_sessions s ON s.session_id=c.session_id WHERE c.council_id=?""", (council_id,)).fetchone()
    if row is None:
        raise LookupError("council not found")
    council = dict(row)
    council["constitution"] = json.loads(council.pop("constitution_json"))
    participants = [p["participant_id"] for p in json.loads(council.pop("participants_json"))]
    council["participants"] = participants
    council["citizens"] = [p for p in participants if p in AGENTS]
    return council


def create_council(session_id: str, actor: str) -> dict[str, Any]:
    with _Transaction() as conn:
        session = conn.execute("SELECT participants_json FROM model_sessions WHERE session_id=?", (session_id,)).fetchone()
        if session is None:
            raise LookupError("model bridge session not found")
        citizens = [p["participant_id"] for p in json.loads(session["participants_json"]) if p["participant_id"] in AGENTS]
        if len(citizens) < 2:
            raise ValueError("a council requires at least two enrolled agents")
        if conn.execute("SELECT 1 FROM councils WHERE session_id=?", (session_id,)).fetchone():
            raise AgentConflict("this session already has a council")
        council_id = "cn_" + uuid.uuid4().hex
        conn.execute("INSERT INTO councils VALUES(?,?,?,?,?,?)",
                     (council_id, session_id, storage._canonical_json(CONSTITUTION), 1, actor, storage._now()))
        storage._append_ledger_tx(conn, {"event_type": "COUNCIL_CREATED", "council_id": council_id,
            "session_id": session_id, "citizens": citizens, "constitution_hash": stable_hash(CONSTITUTION),
            "actor": actor}, "PASS")
        return _load(conn, council_id)


def read_council(council_id: str) -> dict[str, Any]:
    conn = _connect()
    try:
        council = _load(conn, council_id)
        council["constitution_hash"] = stable_hash(council["constitution"])
        council["members"] = [{"citizen": c, "provider": AGENTS[c].provider, "roles": list(AGENTS[c].roles),
            "eligible_offices": [name for name, office in council["constitution"]["offices"].items()
                                 if set(office["any_role"]) & set(AGENTS[c].roles)],
            "assignments": conn.execute("SELECT COUNT(*) n FROM council_assignments WHERE council_id=? AND citizen=?",
                                        (council_id, c)).fetchone()["n"]} for c in council["citizens"]]
        council["messages"] = [dict(r) for r in conn.execute("""SELECT * FROM (SELECT seq,citizen,text,job_id,created_at
            FROM council_messages WHERE council_id=? ORDER BY seq DESC LIMIT 100) ORDER BY seq""", (council_id,))]
        council["assignments"] = [dict(r) for r in conn.execute("""SELECT seq,office,citizen,task_ref,created_at
            FROM council_assignments WHERE council_id=? ORDER BY seq DESC LIMIT 20""", (council_id,))]
        council["proposals"] = []
        for row in conn.execute("SELECT * FROM council_proposals WHERE council_id=? ORDER BY created_at", (council_id,)).fetchall():
            proposal = dict(row)
            proposal["amendment"] = json.loads(proposal.pop("amendment_json") or "null")
            proposal["votes"] = {v["citizen"]: v["choice"] for v in conn.execute(
                "SELECT citizen,choice FROM council_votes WHERE proposal_id=?", (row["proposal_id"],))}
            council["proposals"].append(proposal)
        return council
    finally:
        conn.close()


def list_councils(participant: str | None) -> list[dict[str, Any]]:
    """Newest first; None lists every council."""
    conn = _connect()
    try:
        ids = [r["council_id"] for r in conn.execute("SELECT council_id FROM councils ORDER BY created_at DESC")]
        councils = [_load(conn, council_id) for council_id in ids]
        return [{k: c[k] for k in ("council_id", "session_id", "citizens", "version", "created_at")}
                for c in councils if participant is None or participant in c["participants"]][:100]
    finally:
        conn.close()


def assign(council_id: str, *, office: str, task_ref: str, actor: str, exclude: tuple[str, ...] = ()) -> dict[str, Any]:
    """Give the next turn to the eligible citizen with the lightest load."""
    with _Transaction() as conn:
        council = _load(conn, council_id)
        offices = council["constitution"]["offices"]
        if office not in offices:
            raise ValueError("unknown office")
        needed = set(offices[office]["any_role"])
        history = conn.execute("SELECT * FROM council_assignments WHERE council_id=? ORDER BY seq", (council_id,)).fetchall()
        blocked = set(exclude)
        # Separation of powers: executing and reviewing the same task never mix.
        opposite = {"executor": "reviewer", "reviewer": "executor"}.get(office)
        blocked |= {r["citizen"] for r in history if r["task_ref"] == task_ref and r["office"] == opposite}
        eligible = [c for c in council["citizens"] if needed & set(AGENTS[c].roles) and c not in blocked]
        if not eligible:
            raise AgentConflict(f"no eligible citizen for office {office}")
        if office == "executor":
            # Keep one possible reviewer out of this task while another executor is available.
            worked = {r["citizen"] for r in history if r["task_ref"] == task_ref and r["office"] == "executor"}
            review = set(offices["reviewer"]["any_role"])
            free = {c for c in council["citizens"] if review & set(AGENTS[c].roles)} - worked
            eligible = [c for c in eligible if free - {c}] or eligible
        cooldown = council["constitution"]["rotation"]["cooldown_turns"]
        turns = [r["citizen"] for r in history if r["office"] == office]
        resting = set(turns[-cooldown:]) if cooldown else set()
        rested = [c for c in eligible if c not in resting] or eligible  # A lone candidate may repeat.
        load = {c: sum(r["citizen"] == c for r in history) for c in rested}
        last = {c: max((r["seq"] for r in history if r["citizen"] == c), default=0) for c in rested}
        citizen = min(rested, key=lambda c: (load[c], last[c], c))
        conn.execute("INSERT INTO council_assignments(council_id,office,citizen,task_ref,created_at) VALUES(?,?,?,?,?)",
                     (council_id, office, citizen, task_ref, storage._now()))
        storage._append_ledger_tx(conn, {"event_type": "COUNCIL_TURN_ASSIGNED", "council_id": council_id,
            "office": office, "citizen": citizen, "task_ref": task_ref, "actor": actor}, "PASS")
        return {"citizen": citizen, "office": office, "task_ref": task_ref, "duty": offices[office]["duty"],
                "max_steps": council["constitution"]["rotation"]["max_steps_per_turn"]}


def _relayed_reply(conn, council: dict[str, Any], citizen: str, job_id: str, key: str, value: str) -> str:
    """Read a citizen's words from its own committed reply, never from the relaying caller."""
    job = conn.execute("SELECT * FROM agent_jobs WHERE job_id=?", (job_id,)).fetchone()
    if job is None or job["agent_id"] != citizen or job["session_id"] != council["session_id"] or job["status"] != "COMPLETE":
        raise PermissionError("relay requires a completed job of this citizen in this session")
    asked = json.loads(conn.execute("SELECT payload_json FROM model_handoffs WHERE handoff_id=?",
                                    (job["handoff_id"],)).fetchone()["payload_json"])
    if not isinstance(asked.get("state"), dict) or asked["state"].get(key) != value:
        raise PermissionError("the job does not answer this request")
    reply = conn.execute("SELECT payload_json FROM model_handoffs WHERE handoff_id=?",
                         (json.loads(job["result_json"])["reply_handoff_id"],)).fetchone()
    return json.loads(reply["payload_json"])["public_summary"]


def _citizen(council: dict[str, Any], citizen: str) -> None:
    if citizen not in council["citizens"]:
        raise PermissionError("speaker is not a citizen of this council")


def speak(council_id: str, *, citizen: str, text: str | None = None, job_id: str | None = None) -> dict[str, Any]:
    with _Transaction() as conn:
        council = _load(conn, council_id)
        _citizen(council, citizen)
        if job_id:
            text = _relayed_reply(conn, council, citizen, job_id, "council_id", council_id)
            if conn.execute("SELECT 1 FROM council_messages WHERE job_id=?", (job_id,)).fetchone():
                raise AgentConflict("this reply was already recorded")
        if not text or not text.strip() or len(text) > 20_000:
            raise ValueError("a speech requires 1 to 20000 characters")
        cur = conn.execute("INSERT INTO council_messages(council_id,citizen,text,job_id,created_at) VALUES(?,?,?,?,?)",
                           (council_id, citizen, text, job_id, storage._now()))
        storage._append_ledger_tx(conn, {"event_type": "COUNCIL_SPEECH", "council_id": council_id, "citizen": citizen,
            "text_hash": stable_hash(text), "job_id": job_id}, "PASS")
        return {"seq": cur.lastrowid, "citizen": citizen, "text": text}


def _check_amendment(amendment: dict[str, int]) -> None:
    if not amendment:
        raise ValueError("an amendment requires at least one change")
    for path, value in amendment.items():
        if path not in AMENDABLE:
            raise ValueError(f"{path} is not amendable")
        low, high = AMENDABLE[path]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"{path} must be an integer from {low} to {high}")


def propose(council_id: str, *, proposer: str, text: str, amendment: dict[str, int] | None = None) -> dict[str, Any]:
    if amendment is not None:
        _check_amendment(amendment)
    with _Transaction() as conn:
        council = _load(conn, council_id)
        proposal_id = "pr_" + uuid.uuid4().hex
        kind = "AMENDMENT" if amendment is not None else "MOTION"
        closes_at = int(time.time()) + council["constitution"]["voting"]["window_seconds"]
        conn.execute("INSERT INTO council_proposals VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (proposal_id, council_id, kind, text, storage._canonical_json(amendment) if amendment else None,
                      proposer, "OPEN", council["version"], closes_at, storage._now()))
        storage._append_ledger_tx(conn, {"event_type": "COUNCIL_PROPOSAL", "council_id": council_id,
            "proposal_id": proposal_id, "kind": kind, "text_hash": stable_hash(text), "amendment": amendment,
            "proposer": proposer}, "PASS")
        return {"proposal_id": proposal_id, "kind": kind, "status": "OPEN", "closes_at": closes_at}


def _proposal(conn, council_id: str, proposal_id: str):
    row = conn.execute("SELECT * FROM council_proposals WHERE proposal_id=? AND council_id=?",
                       (proposal_id, council_id)).fetchone()
    if row is None:
        raise LookupError("proposal not found")
    return row


def vote(council_id: str, proposal_id: str, *, citizen: str, choice: str | None = None,
         job_id: str | None = None) -> dict[str, Any]:
    with _Transaction() as conn:
        council = _load(conn, council_id)
        _citizen(council, citizen)
        proposal = _proposal(conn, council_id, proposal_id)
        if job_id:
            found = VOTE_LINE.findall(_relayed_reply(conn, council, citizen, job_id, "proposal_id", proposal_id))
            if len(found) != 1:
                raise ValueError("the reply must contain exactly one VOTE line")
            choice = found[0]
        if choice not in CHOICES:
            raise ValueError("choice must be FOR, AGAINST or ABSTAIN")
        prior = conn.execute("SELECT choice FROM council_votes WHERE proposal_id=? AND citizen=?",
                             (proposal_id, citizen)).fetchone()
        if prior:
            if prior["choice"] != choice:
                raise AgentConflict("a vote cannot be changed")
            return {"citizen": citizen, "choice": choice, "idempotent": True}
        if proposal["status"] != "OPEN" or int(time.time()) > proposal["closes_at"]:
            raise AgentConflict("voting is closed")
        conn.execute("INSERT INTO council_votes VALUES(?,?,?,?,?)", (proposal_id, citizen, choice, job_id, storage._now()))
        storage._append_ledger_tx(conn, {"event_type": "COUNCIL_VOTE", "proposal_id": proposal_id,
            "citizen": citizen, "choice": choice, "job_id": job_id}, "PASS")
        return {"citizen": citizen, "choice": choice, "idempotent": False}


def close(council_id: str, proposal_id: str, *, actor: str) -> dict[str, Any]:
    """Count once everyone voted or the window ended, so nobody can close on a favorable partial count."""
    with _Transaction() as conn:
        council = _load(conn, council_id)
        proposal = _proposal(conn, council_id, proposal_id)
        votes = [r["choice"] for r in conn.execute("SELECT choice FROM council_votes WHERE proposal_id=?", (proposal_id,))]
        tally = {choice: votes.count(choice) for choice in CHOICES}
        if proposal["status"] != "OPEN":
            return {"proposal_id": proposal_id, "status": proposal["status"], "tally": tally}
        if len(votes) < len(council["citizens"]) and int(time.time()) <= proposal["closes_at"]:
            raise AgentConflict("citizens may still vote")
        rules = council["constitution"]["voting"]
        decided = tally["FOR"] + tally["AGAINST"]
        if len(votes) * 100 < rules["quorum_percent"] * len(council["citizens"]):
            status = "NO_QUORUM"
        elif tally["FOR"] * 100 <= rules["approval_percent"] * decided:
            status = "REJECTED"  # Includes ties and all-abstain.
        else:
            status = "AWAITING_RATIFICATION" if proposal["kind"] == "AMENDMENT" else "APPROVED"
        conn.execute("UPDATE council_proposals SET status=? WHERE proposal_id=?", (status, proposal_id))
        storage._append_ledger_tx(conn, {"event_type": "COUNCIL_VOTE_CLOSED", "proposal_id": proposal_id,
            "status": status, "tally": tally, "actor": actor}, "HOLD" if status == "AWAITING_RATIFICATION" else "PASS")
        return {"proposal_id": proposal_id, "status": status, "tally": tally}


def ratify(council_id: str, proposal_id: str, *, actor: str) -> dict[str, Any]:
    with _Transaction() as conn:
        council = _load(conn, council_id)
        if actor in AGENTS:
            raise PermissionError("an agent cannot ratify an amendment")
        proposal = _proposal(conn, council_id, proposal_id)
        if proposal["status"] != "AWAITING_RATIFICATION":
            raise AgentConflict("proposal is not awaiting ratification")
        if proposal["base_version"] != council["version"]:
            raise AgentConflict("the constitution changed since this amendment was proposed")
        constitution = council["constitution"]
        for path, value in json.loads(proposal["amendment_json"]).items():
            section, field = path.split(".")
            constitution[section][field] = value
        version = council["version"] + 1
        conn.execute("UPDATE councils SET constitution_json=?,version=? WHERE council_id=?",
                     (storage._canonical_json(constitution), version, council_id))
        conn.execute("UPDATE council_proposals SET status='RATIFIED' WHERE proposal_id=?", (proposal_id,))
        storage._append_ledger_tx(conn, {"event_type": "COUNCIL_AMENDED", "council_id": council_id,
            "proposal_id": proposal_id, "version": version, "constitution_hash": stable_hash(constitution),
            "actor": actor}, "PASS")
        return {"version": version, "constitution": constitution}


router = APIRouter(prefix="/councils", tags=["council"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CouncilCreate(_Body):
    session_id: str = Field(pattern=r"^mbs_[a-f0-9]{32}$")


class AssignmentRequest(_Body):
    office: str = Field(min_length=1, max_length=64)
    task_ref: str = Field(min_length=1, max_length=128)
    exclude: list[str] = Field(default_factory=list, max_length=16)


class SpeechRequest(_Body):
    citizen: str
    text: str | None = None
    job_id: str | None = Field(default=None, pattern=r"^aj_[a-f0-9]{32}$")


class ProposalRequest(_Body):
    text: str = Field(min_length=1, max_length=8000)
    amendment: dict[str, int] | None = None


class VoteRequest(_Body):
    citizen: str
    choice: Literal["FOR", "AGAINST", "ABSTAIN"] | None = None
    job_id: str | None = Field(default=None, pattern=r"^aj_[a-f0-9]{32}$")


def _run(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except LookupError as exc:
        raise HTTPException(404, detail=str(exc)) from None
    except PermissionError as exc:
        raise HTTPException(403, detail=str(exc)) from None
    except AgentConflict as exc:
        raise HTTPException(409, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None


def _member(principal: Principal, council_id: str) -> dict[str, Any]:
    council = _run(read_council, council_id)
    if principal.principal_id not in council["participants"] and not principal.allows("council:any"):
        raise HTTPException(403, detail="principal is not a participant of this council's session")
    return council


def _own_words(principal: Principal, citizen: str, direct: Any, job_id: str | None) -> None:
    """Direct words come only from the citizen; anyone else must relay a committed reply."""
    if (direct is None) == (job_id is None):
        raise HTTPException(422, detail="provide either direct content or a job_id")
    if direct is not None and principal.principal_id != citizen:
        raise HTTPException(403, detail="only the citizen can speak or vote directly")
    if job_id is not None and not principal.allows("council:manage"):
        raise HTTPException(403, detail="relaying requires council:manage")


@router.post("")
def create_route(req: CouncilCreate, principal: Principal = Depends(require_capability("council:manage"))):
    session = storage.get_model_session(req.session_id)
    if session and principal.principal_id not in {p["participant_id"] for p in session["participants"]} \
            and not principal.allows("council:any"):
        raise HTTPException(403, detail="principal is not a session participant")
    return _run(create_council, req.session_id, principal.principal_id)


@router.get("")
def list_route(principal: Principal = Depends(require_capability("council:read"))):
    return {"councils": list_councils(None if principal.allows("council:any") else principal.principal_id)}


@router.get("/{council_id}")
def read_route(council_id: str, principal: Principal = Depends(require_capability("council:read"))):
    return _member(principal, council_id)


@router.post("/{council_id}/assignments")
def assign_route(council_id: str, req: AssignmentRequest,
                 principal: Principal = Depends(require_capability("council:manage"))):
    _member(principal, council_id)
    return _run(assign, council_id, office=req.office, task_ref=req.task_ref, actor=principal.principal_id,
                exclude=tuple(req.exclude))


@router.post("/{council_id}/messages")
def speak_route(council_id: str, req: SpeechRequest, principal: Principal = Depends(require_capability("council:speak"))):
    _member(principal, council_id)
    _own_words(principal, req.citizen, req.text, req.job_id)
    return _run(speak, council_id, citizen=req.citizen, text=req.text, job_id=req.job_id)


@router.post("/{council_id}/proposals")
def propose_route(council_id: str, req: ProposalRequest,
                  principal: Principal = Depends(require_capability("council:speak"))):
    _member(principal, council_id)
    return _run(propose, council_id, proposer=principal.principal_id, text=req.text, amendment=req.amendment)


@router.post("/{council_id}/proposals/{proposal_id}/votes")
def vote_route(council_id: str, proposal_id: str, req: VoteRequest,
               principal: Principal = Depends(require_capability("council:vote"))):
    _member(principal, council_id)
    _own_words(principal, req.citizen, req.choice, req.job_id)
    return _run(vote, council_id, proposal_id, citizen=req.citizen, choice=req.choice, job_id=req.job_id)


@router.post("/{council_id}/proposals/{proposal_id}/close")
def close_route(council_id: str, proposal_id: str, principal: Principal = Depends(require_capability("council:manage"))):
    _member(principal, council_id)
    return _run(close, council_id, proposal_id, actor=principal.principal_id)


@router.post("/{council_id}/proposals/{proposal_id}/ratify")
def ratify_route(council_id: str, proposal_id: str, principal: Principal = Depends(require_capability("council:ratify"))):
    _member(principal, council_id)
    return _run(ratify, council_id, proposal_id, actor=principal.principal_id)
