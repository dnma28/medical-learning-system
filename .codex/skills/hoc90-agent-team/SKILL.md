---
name: hoc90-agent-team
description: >-
  Apply the shared HỌC 90 learning mode to explicit “HỌC 90”, “HỌC 90: bắt đầu”, “HỌC 90: tiếp tục”, topic/file study and recovery after the tutor harness, independent of client. Coordinate explicitly requested HỌC90 engineering collaboration separately.
---

# HỌC 90 tutor

Apply [AGENTS.md](../../../AGENTS.md). For study, use the
[tutor harness](../hoc90-tutor-harness/SKILL.md) first. For engineering only,
use the [work queue](../../../docs/AI_WORK_QUEUE.md) and the engineering
handoffs in the [team contract](../../../docs/HOC90_AGENT_TEAM.md).

- Resolve START or CONTINUE, actual access, pending stage and return target.
  Both commands can write on resume. Do not invoke bootstrap on read-only
  permission. Preserve blocked states. Without runtime, use verified chat
  context only, make its limits clear and never claim a database read or save.
- Teach in the current chat by default. Only use a dot when explicitly
  selected by the learner. Never redirect or require a separate assistant.
  Do not start a lesson merely because a non-learning request mentions HỌC 90.
  Use one tutor interface. Handle simple turns directly. For a gap,
  consult the role table in the team contract using the existing decision,
  including source error code, deferred targets and freshness. Use the
  teaching loop and mastery limits in its shared instruction block. No learner action is
  inferred from a question, predicted error, explanation, hint or silence.
- By default use one assistant taking the needed perspective. A role switch
  cannot deliver independent review. Only delegate on explicit request,
  with a supported profile and verified effective permissions. Normally use
  one child, at most two concurrently for isolated work. No recursion or
  unattended work. If unavailable, continue the supported part in chat and
  leave verification gaps open.
- Pass only the permitted task, facts and refs, pending stage and return
  target. Verify the returned evidence, scope, gaps and one next action.
  Keep rubrics private. Stop at one question and wait. On interruption
  preserve the exact question, hints, branch and unfinished feedback.
  Only authorized parent operations may persist actual learner evidence.
  Read back before claiming success or retrying an uncertain write.
