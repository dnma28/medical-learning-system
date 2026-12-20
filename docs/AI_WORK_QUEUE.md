# AI work queue for the medical learning system

GitHub Issues are the durable work queue. A bounded issue owns one deliverable; a branch and PR carry its code. Google Drive remains the original textbook store, and Supabase stores runtime learner/source state. ChatGPT or a local agent session may act as the coordinator, but a chat transcript is not the handoff record.

This protocol supplements `AGENTS.md` and the Source Map staging contract. It does not change medical truth, curriculum, or production permissions.

## Roles and concurrency

| Role | Responsibility | Write boundary |
| --- | --- | --- |
| Coordinator | Read live main, issue/PR queue and dependencies; split a milestone into bounded issues; assign owner, reviewer and acceptance criteria; track blocked work. | Issues and project board only; no medical promotion. |
| Source evidence worker | Extract TOC, headings, source identity and page locators from original Drive files; report unresolved observations. | Versioned external staging drafts; no runtime import or certificate. |
| Engineer | Make a focused branch for parser, Source Map, Supabase or HỌC90 implementation; run relevant tests. | Scoped code/schema/test paths in the assigned issue. |
| Reviewer | Independently check source evidence, contract invariants, tests and changed paths; resolve disagreements with evidence. | Review comments; a reviewer may request changes but cannot manufacture missing evidence. |
| Maintainer | Check reviews, required CI and migration/source gates; merge reviewed PRs. | Merge/release only after gates. |

Default to one Luna 6 source-evidence writer and one Sol 6 independent reviewer/coordinator for one book and one frozen batch at a time. The deterministic runner handles unchanged extraction and QA; Luna handles the finite evidence exceptions, then Sol reviews the exact immutable packet and gate once. Sol may implement scoped code on a separate issue, but must not independently approve an artifact or PR it materially authored. The coordinator role is a responsibility, not an additional model session. Keep batch-level review and book-level certificate/promotion distinct. Increase concurrency only for frozen, non-overlapping scopes with separate leases and review capacity.

## Task lifecycle

1. Coordinator reads current main, open PRs, issue dependencies and external draft versions. Create or update one issue per bounded artifact; use the issue template. A milestone issue such as #97 remains the parent, not a shared writable task.
2. Mark `Ready` only when inputs and acceptance checks are specified. Record one owner and one independent reviewer in the issue. A worker still posts `CLAIM: <handle/session>; scope: <paths/book/batch>; base: <main SHA>; expires: <UTC time>` for human audit, but mutable Source Map work also requires the atomic Supabase work lease for the exact frozen work key/scope/manifest. GitHub comments are not locks. A worker without the live lease must not classify, upload, stage, or checkpoint mutable evidence. Heartbeat the lease during long runs; after verified Drive readback, complete it with the artifact reference/SHA. If the lease expires, re-read live state and re-claim only if the work key is not completed. A completed work key cannot be silently rerun.
3. Code workers use one branch/PR per issue, cite the issue and base commit, and stay within the declared paths. Evidence workers save versioned drafts outside Git and link a manifest without textbook text, PDF bytes or secrets. Record fingerprints, parser/version, physical Drive file identity, unresolved cases and QA result. Never equate an extracted candidate count with the printed/body TOC denominator.
4. Hand off with changed paths or draft version, exact checks and results, remaining gaps, and next action. A worker may create subissues but the coordinator approves dependencies and nonoverlapping scopes before parallel execution.
5. Reviewer compares the output with original source evidence where needed, checks affected sibling code and calls, and either approves or returns specific changes. Conflicting conclusions become `REVIEW_REQUIRED` or `SOURCE_GAP` with both claims and locators retained; no majority vote.
6. Maintainer merges only when the independent review and required CI pass, no newer main invalidates the branch, and the issue's risk-specific gates pass. Record resulting SHA and close the issue. On failure, retain the branch/draft and mark `Blocked`; never silently retry a production write.

For code PRs, an independent model-review session may replace a second GitHub account when the writer and reviewer sessions differ. The reviewer must inspect the final exact HEAD, CI and relevant source/data invariants, then post a PR review comment with `Model-Review: PASS`, `Reviewed-Commit`, `Writer-Session`, `Reviewer-Session`, `Evidence-Checks`, `Unresolved-Blocking-Findings: 0`, and a concrete summary. The PR `## Review` section links to that actual PR review ID and declares `Mode: MODEL_INDEPENDENT`. The handoff checker fetches the review object and binds its ID and commit to HEAD. These session labels are process attestations under the same GitHub account, not cryptographic identity proof; the coordinator must verify that the model review actually ran independently. Drafts remain PENDING. Any new commit invalidates the review. This path does not replace source-backed independent audit for a Source Map certificate or the post-deployment readback.

Suggested Project columns: Backlog, Ready, Claimed, In progress, Review, Blocked, Done. The issue and PR remain the source of truth if Projects is unavailable. Labels are optional; issue fields and comments are sufficient to start. Never use a file such as `TASK_STATE.json` as a competing mutable queue.

## Gates by change

| Change | Required evidence before merge or promotion |
| --- | --- |
| Documentation or task policy | Scope review and consistency with `AGENTS.md`; no runtime change. |
| Code/parser | Focused regression test for nontrivial behavior, full CI, reviewer checks provenance and other callers. |
| SQL/runtime migration | Dry run, synthetic transactional integration and rollback, access grants/RLS review, CI; production apply is a separate recorded step. |
| Source Map draft | Original Drive identity and physical/extraction fingerprints; TOC, hierarchy, locator and binding QA. Retain unresolved nodes in staging. |
| Source Map certificate/promotion | Full printed/body TOC denominator, zero unresolved required cases, independent source audit, exact immutable staging digest, expected runtime version, atomic RPC and readback. See `SOURCE_MAP_STAGING_PROMOTION.md`. |
| Canonical medical claim/current clinical protocol | Passage/figure/table provenance plus validation; check current clinical evidence separately. No automated promotion from parser or LLM output. |
| Curriculum or learner state | User approval for major curriculum changes; append-only learner events and observed performance for mastery changes. |

## Parser routing and cost

Use native PDF extraction and Docling for textbook PDFs where page/layout provenance matters. With the existing `pdf-native` optional dependency installed, at intake `mls-pdf-preflight SOURCE.pdf --output REPORT.json --expected-sha256 HASH --expected-size BYTES` reports physical-page native text availability without copying textbook passages; use `--start-page`/`--end-page` for a bounded diagnostic. Only a full range may report complete coverage. Low-text pages require visual assessment; the preflight does not prove OCR quality, edition, TOC denominator, or page anchors. Reuse the existing Source Map page cache during batch work. MarkItDown 0.1.8 is already installed as an optional Office/HTML/EPUB/text fallback through `markitdown_adapter.py`; it turns content into `ParsedDocument`. Its Markdown does not establish PDF page coordinates, printed page labels, verified ranges or a full-book denominator. If it is explicitly used on a PDF, preserve the fallback flag and independently verify every anchor before certification. Avoid a second orchestrator or parser platform until measured failures justify it.

Prefer batch deterministic extraction and small review queues. Run models on ambiguous cases with source snippets and locators rather than sending whole copyrighted books into GitHub issues, logs or PRs. CI should be deterministic and avoid model/API calls. One coordinator can operate from ChatGPT sessions using GitHub as durable state; continuous unattended execution would need separate credentials, runner, budgets and access controls. This protocol does not imply that a ChatGPT session continues after it ends.

## Current priority

**First priority: useful study from learner-selected Drive materials.** Use
[Drive-first HỌC90](HOC90_DRIVE_FIRST.md), with metadata-only discovery and bounded
source reads. Prioritize gaps that block the learner's next real learning task.
No need to complete, classify or certify an entire library before studying.

Milestone #97 remains **Complete Source Maps — 16 logical books**, a separate
curated-source/navigation backlog. #210 remains its bounded conversion work.
When working on that lane, keep immutable staging → independent review →
certificate → explicit single-book promotion. Refresh live readiness before
choosing source-map work; do not infer the queue from dated counts.

As of the 2026-09-28 live refresh, **6/16** books are promoted and `ready_for_hoc90`: Costanzo, Kandel, Magee, Stryer, Bates, and Ganong. Guyton/Hall is the current serial closure target; its remaining B3 classification must stay in small independently reviewed batches. Neumann, Junqueira, Katzung, Kisner, and Robbins retain explicit source/access/corruption/binding blockers and must not be advanced by inference. See `SOURCE_MAP_EXECUTION_PLAN.md` for resume/no-progress rules and the corpus transition gate. Do not bulk-promote, infer `page_end`, or use MarkItDown to turn uncertain PDF locators into `verified`.
