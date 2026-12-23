# HỌC90 START / CONTINUE runtime command

`Hoc90RuntimeService` is the backend orchestration boundary for the two learner-facing
commands:

- `HỌC 90: bắt đầu` → `Hoc90Command.START`
- `HỌC 90: tiếp tục` → `Hoc90Command.CONTINUE`

It coordinates runtime state only. It does not select a curriculum position, create medical
content, evaluate learner answers, or award mastery.

## Decision order

1. If an ACTIVE or PAUSED session exists, START and CONTINUE both resume it.
2. CONTINUE with no resumable session returns `NEEDS_BLUEPRINT`; it never invents a new
   session.
3. START may reuse the curriculum position stored in an ACTIVE blueprint; ACTIVE is the
   persisted runtime state of a previously approved blueprint, so the learner does not have
   to repeat the position on every session start.
4. START with neither a persisted active-blueprint position nor an explicit approved position
   returns `NEEDS_CURRICULUM`.
5. START with an approved position but no ACTIVE blueprint returns `NEEDS_BLUEPRINT`.
6. START with a matching ACTIVE blueprint creates one 90-minute ACTIVE session from that
   blueprint.
7. If the caller supplies an explicit position and the active blueprint targets a different
   position, bootstrap fails closed.

Structured `SourceSpineRef` values are copied exactly, including a nullable
`learning_value`. Using a source in HỌC90 never converts curriculum-neutral structure
into `CORE_MASTERY`.

## Pending work and verified evidence

When a DeepTutor interaction is pending, both commands return the same
paused checkpoint. Keep it PAUSED until the atomic submission commits.
ACTIVE with a pending interaction requires reconciliation. The bootstrap
CLI returns only the interaction ID in place of the private pending payload.
Keep all output private. A quiz cannot replace a native retrieval or a
source/current-validity gate.

For native free recall, keep the returned turn and exact question ID privately.
Before an authorized append, call `validate_retrieval_event` with that turn,
the previously asked ID, the response event, resolver, newly verified item
and the fresh node-level check. It re-reads the session and queue, checks
evidence and refuses drift. This read-only preflight cannot grant access,
perform an atomic write or enforce checks inside a separate persistence client.
Keep the transactional checks at commit. Use existing FSRS only on rated,
independent free recall. Preserve observed errors until a supported retest.
Do not tune retention without authorized delayed records.

New pending interactions bind a source snapshot. Legacy checkpoints require
a structured source and cannot gain retrospective proof of a missing snapshot.
On a commit timeout, read back the same interaction and normalized submission.
If unavailable, keep the result unknown. Verify before any retry. Keep the
same interaction ID and answer when retrying.

## Session creation

The runtime creates only a neutral 90-minute stage skeleton:

- retrieval — 15 min
- source reasoning — 25 min
- self-explanation — 20 min
- transfer — 20 min
- consolidation — 10 min

The active blueprint supplies the source spine and learner-approved objectives. No learner
response, Error Graph node, ConceptMastery row, or SkillState row is synthesized during
bootstrap.

## CLI smoke

```bash
mls-hoc90-bootstrap continue
mls-hoc90-bootstrap start --approved-curriculum-position <position>
```

The CLI prints the bootstrap plan/session as JSON and uses the same Supabase learner-state
store as the rest of HỌC90.
