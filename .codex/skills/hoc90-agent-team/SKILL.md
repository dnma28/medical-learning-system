---
name: hoc90-agent-team
description: Coordinate the optional HỌC90 learner and engineering agent profiles only when the user explicitly requests multi-agent collaboration for HỌC90, without changing the tutor harness or runtime authority.
---

# HỌC90 agent team

Read AGENTS.md and the [project context](../../../docs/PROJECT_CONTEXT.md). Use
the [agent-team contract](../../../docs/HOC90_AGENT_TEAM.md) for role selection,
handoff, permissions, limitations, and manual probes. For actual learner-facing
study load the [tutor harness](../hoc90-tutor-harness/SKILL.md) first; for project
work follow the [work queue](../../../docs/AI_WORK_QUEUE.md). This skill is an
opt-in coordination layer; it does not replace either harness or the command
runtime, permit persistence, or authorize a new session.

1. Parent is Chibidemon (learner-facing) or the project coordinator
   (engineering). It remains the only interface to the learner. Resolve actual
   request, source/state, pending question, return target and permission before
   delegation. If a source or state is inaccessible, report the gap.
2. Use no extra agent for a simple turn. For a bounded hard task choose one
   matching profile; only use a second simultaneously for independent, isolated
   work if explicitly requested and supported. Keep the existing three-thread
   limit (parent plus at most two children), no recursion, no unattended work.
   The current parent permission boundary must actually enforce read-only access
   for read-only advisers; profile defaults are not connector access control.
3. Give a minimal task and allowed scope, role, source/state and evidence refs
   needed for that task, return target and expected handoff. Do not pass full
   textbooks, secrets or irrelevant learner data. Review the returned evidence,
   limits and conflicts before responding. Do not expose a private grading
   rubric or solution while a learner answer is pending.
4. If agent profiles or tool access are not available, the parent may perform
   the corresponding role in chat (no independent review claim, no simulated
   source access). Never request a paid API or start a service merely to enable
   this workflow. Leave unverified gates pending.
5. Keep ordinary learning loop and runtime eligibility/commit rules intact.
   Learner/advisory profiles cannot mutate Drive, KG, Source Maps or learner
   state. Only the existing parent runtime path may persist a scoped actual
   learning event when separately authorized; verify returned state. Do not
   run repository code or backend actions in chat-only mode.
