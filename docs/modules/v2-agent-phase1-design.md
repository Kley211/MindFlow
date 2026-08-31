# V2 Agent Phase 1: Bounded Learning Agent Core

## Scope

This phase adds the local Agent kernel. It does not require a cloud server,
public HTTPS, a new model provider, or a background queue. A user goal is
normalized, classified into a small intent set, and converted into a bounded
plan whose steps declare their tools, evidence requirements, and dependencies.

## Safety Contract

- Plans contain at most five steps, with three as the default practical limit.
- Knowledge work starts with retrieval and every answer-producing step requires
  evidence.
- The executor can call only tools explicitly registered by the application.
- A missing tool, failed dependency, or tool exception fails closed.
- The execution trace records each step status and output for replay/debugging.
- This phase does not permit autonomous writes, account changes, file deletion,
  or unreviewed external side effects.

## Current Intents

- `question`: retrieve evidence, then answer or refuse.
- `summary`: retrieve evidence, then summarize it.
- `practice`: retrieve evidence, draft exercises, then check grounding.

`retrieve_knowledge` is the first integrated read-only tool. It delegates to
the existing project-scoped Retriever, so document ownership, indexed status,
vector version, and source checksum checks remain in one place. The tool only
returns serialized evidence snapshots and has no write side effects.

`answer_question` is now the second integrated tool. It delegates to the
existing RAG service and serializes its QueryResult, including refusal status,
Citation snapshots, and telemetry. It does not implement a second answer path.

`summarize_knowledge` is the third tool. It requires the previous retrieval
step to contain at least one evidence item, then delegates to the same RAG
service with an explicit summary instruction. This preserves the existing
quota, refusal, persistence, and Citation behavior while the RAG layer does not
yet expose context injection for avoiding a second retrieval.

`draft_practice` is the fourth tool. It uses the same evidence gate and RAG
path, but rejects a successful-looking response unless it is marked sufficient
and includes at least one verified Citation. It returns a draft only; it does
not save exercises or alter user data.

`check_grounding` is the fifth tool. It compares Citation identity and source
ranges against the preceding retrieval snapshot. It returns an explicit
`grounded` boolean and issue list; an empty or mismatched Citation set is never
reported as grounded.

`save_note` is the sixth tool and the first write-capable tool. It requires
`confirm=true`, a sufficient answer result, and a valid persisted message ID;
otherwise it fails before opening the ChatService write path. Duplicate saves
remain idempotent through the existing source-message uniqueness rule.

`build_learning_plan` is the seventh tool. It produces a draft plan from
retrieved evidence and optional cited practice output. The plan links every
unit to source tokens, exposes review checkpoints, and has no persistence or
progress claims; future iterations can add explicit user progress storage.

## API Entry Point

`POST /api/v1/projects/{project_id}/agent/run` accepts a goal plus optional
session, retrieval scope, and confirmation fields. It returns the bounded plan
and each execution result, making failures and intermediate evidence visible to
the client. The endpoint uses the existing query rate limit and authenticated
project scope. It does not introduce background execution or autonomous loops.

## Verification

The unit suite covers normalization, intent selection, bounded plans,
dependency ordering, missing-tool failures, and replayable traces. Real model
calls and remote deployment remain separate acceptance gates.
