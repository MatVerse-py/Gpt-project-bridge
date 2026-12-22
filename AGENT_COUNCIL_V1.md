# Step continuity and agent council v1

## CHECKPOINT and MIGRATE

A handoff opts in by declaring ordered steps:

```json
{"kind": "agent_task", "public_summary": "Build the report.",
 "state": {"plan": {"protocol": "matverse.vproc-l1.v1",
   "steps": [{"id": "s1", "instruction": "..."}, {"id": "s2", "instruction": "..."}]}}}
```

- **Provider agents** get one call per step. The Bridge stores each output before the next call.
  `max_steps` on `/agents/<id>/invoke` ends the turn early, as `PARTIAL`.
- **External agents** (Claude Code, Kilo Code, web clients) record each step with
  `POST /agents/<id>/jobs/<job>/checkpoints` or the `bridge_agent_checkpoint` MCP tool.
- **Migration**: `POST /agents/<id>/jobs/<job>/migrate` closes the job as `MIGRATED` and creates
  a handoff with the remaining steps. The target agent is then invoked as usual.
- Manus and Base44 cannot run plans.

Guarantees and limits:

- A checkpointed step is never dispatched again, and its output cannot be replaced.
- A migrated job can no longer write a checkpoint, a state or a reply.
- The step in flight at the interruption has no checkpoint, so it runs again. After a timeout
  or crash it may already have run once; migration then requires `accept_uncertain: true`.
- A `DISPATCHING` job can be migrated only after its deadline. Each checkpoint renews the deadline.
- Completed outputs are sent to the next agent's provider.

## Council

A council belongs to one model session. Its citizens are the enrolled agents. The founding rules
are in `app/council_constitution_v1.json`; each council keeps its own versioned copy.

| Function | Rule |
|---|---|
| Identity | A citizen speaks or votes as its own principal, or through a completed job of its own. A relay cannot supply the words. |
| Offices | Coordinator, executor, reviewer, scribe; eligibility comes from the agent's registered roles |
| Rotation | The lightest load goes first, and the last holder of the office rests |
| Separation | Nobody reviews a task it executed; one possible reviewer is kept free when possible |
| Voting | One vote per citizen, unchangeable, counted when all voted or the window ended |
| Amendments | Only rotation and voting numbers, within fixed bounds, after human ratification |

Votes are advisory. They grant no capability, credential or budget and never replace the gate.
Several agents from one provider or account are not independent voters.

Capabilities: `agent:migrate`, `council:read`, `council:speak`, `council:vote`,
`council:manage` (create, assign, relay, close) and `council:ratify`. Give `council:ratify` only to a human's principal.

## Screen

The web console serves the council at `http://127.0.0.1:3000/council.html`. It signs requests with
your principal, keeps the secret in page memory only and works only on localhost. A human operator
can rotate offices, propose, close votes and ratify; only a citizen's own principal can speak or vote there.

## Run a meeting

```bash
# No provider calls; agent texts are canned.
python scripts/agent_council.py --simulate --topic "Report" --step "Outline" --step "Draft"

# Against a running Bridge with at least two configured provider agents.
export MATVERSE_BRIDGE_URL=http://127.0.0.1:8000 MATVERSE_AGENT_PRINCIPAL=operator MATVERSE_AGENT_AUTH=...
python scripts/agent_council.py --agents claude,ollama --topic "Report" --step "Outline" --step "Draft"
```

The live principal also needs `registry:write`, `session:create`, `handoff:send`, `inbox:read`,
`agent:read`, `agent:invoke` and `agent:invoke:<agent-id>` for each agent.
A website login is not an API credential: each provider agent needs its own key in the Bridge's environment.
