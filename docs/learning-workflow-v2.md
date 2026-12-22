# Evidence and learning workflow (schema v2)

zdWiki separates **verification of evidence**, **publication approval**, and **personal reflection**. None of these is proof that a human understands the subject, or that a submitted log is authentic. Actors are recorded attribution, not authenticated identities.

## Workflow

1. Start a loop with `python zdwiki.py loop start --title "Cache fix" --goal "Bound memory" --json`.
2. Record the test result or evidence review using the operations below.
3. Verify the current work revision. A later implementation/test change invalidates that verification.
4. Propose a lesson. Before verification, proposals are explicitly unverified; after verification they carry the loop evidence and revision.
5. Review the proposal content and approve or reject it. Approval does not itself verify evidence.
6. Optionally write a reflection, or skip it. Agent text remains a suggestion, separate from human submissions.
7. Record a lesson's reuse in another loop with its knowledge revision and outcome.

Open a loop's **Inspect Record → Evidence & learning** panel in the console, or `/knowledge/<loop-id>`. The same panel on source records provides deterministic compilation and opt-in semantic compilation. The standalone sources page also supports review.

## Shared operations and contracts

API routes begin with `/api`. `POST /loops/{id}/{operation}` accepts the operations below. The legacy `PATCH /loops/{id}/stage` remains supported. `GET /proposals` lists source and lesson proposals. `POST /proposals/{id}/approve` and `/reject` review either kind; legacy source proposal routes remain aliases.

CLI equivalent: `python zdwiki.py workflow <operation> <id> --data-file payload.json`. The file is UTF-8 JSON (BOM accepted). This avoids shell interpolation of evidence. Existing `loop update` and `lesson propose` use the same service.

MCP equivalent: `learning_operation` with `{ "operation": "...", "id": "...", "data": {...} }`. Existing `record_test_result`, `record_verification`, `propose_lesson`, and `update_loop` route to the same service. Mutations and compilation are unavailable in read-only mode.

All attributed operations take `actor` and `actor_kind` (`human`, `agent`, `mixed`, `unknown`). Actor kind defaults to `agent` for adapter-supplied records; use explicit human attribution for reflection. The UI uses `local-user` unless a name is entered.

| Operation | Required payload and behavior |
| --- | --- |
| `stage` | `stage`, optional `status` (`completed`, `failed`, `in_progress`, `pending`), `note`, `evidence`. Cannot bypass verification with a status string. `stop` requires current verification. |
| `test-results` | `command`, `result` (`passed`/`failed`), `evidence`, actor. Latest test must pass for the current work generation. Recording does not execute the command. |
| `verification` | `method`, `work_kind`, `acceptance_criteria`, `outcomes`, `evidence`, actor. Every criterion must have a passed outcome. Code requires automated tests; review requires review method, references and limitations. |
| `lesson-proposals` | `title`, `summary`, actor; optional `type` (default `debug_playbook`) and `domain`. Returns persisted proposal ID, draft ID and Markdown. |
| `reflections` | `status` (`draft`, `submitted`, `skipped`, `suggestion`), actor. Submitted human reflection requires `cause`, `changed_mind`, `boundaries`, `next_time`. Agents may only append suggestions. |
| `reuse` | `event_id`, `knowledge_id`, `knowledge_revision`, `result` (`success`, `failure`, `inconclusive`), `evidence`, actor. Success requires a verified loop; duplicate identical events are idempotent. |
| `approve` | actor; conflicts require `resolution` (`disputed`/`separate`); separate applicability also requires `context`. |
| `reject` | Rejects a pending proposal, preserving it for inspection. |

Example test record:

```json
{
  "actor": "developer", "actor_kind": "human",
  "command": "python -m pytest tests/test_cache.py -q",
  "result": "passed", "evidence": "2 tests passed; bounded eviction and cache hit cases"
}
```

Example verification:

```json
{
  "actor": "developer", "actor_kind": "human",
  "method": "automated_test", "work_kind": "code",
  "acceptance_criteria": ["Cache evicts at capacity"],
  "outcomes": [{"criterion": "Cache evicts at capacity", "result": "passed"}],
  "evidence": "Eviction regression passed for capacity 100; log attached in the test record"
}
```

For analysis use `method: "review"`, `work_kind: "analysis"`, plus `review_method`, `references` (list), and `limitations`. Do not present review as runtime test coverage.

Responses use HTTP 422 for invalid input, 404 for missing references, 409 for failed gate/stale revision/busy workflow, and 503 when canonical data was saved but indexing failed. MCP/CLI include the same numeric code as a string. CLI exits 3 for missing objects, 2 for other workflow errors. A failed index is recovered with `python zdwiki.py index`.

## Storage, provenance and recovery

- Optional frontmatter fields: `schema_version: 2`, `workflow`, `provenance`, `verifications`. Legacy files remain readable without rewriting them.
- Workflow contains current stage, stage history, work generation, test records, criteria, reflections and reuse records. Loop status is independent of knowledge lifecycle.
- Content hashes bind verification, proposal targets and reuse to a specific revision. Reflection/provenance changes do not invalidate technical verification. Semantic content, criteria and tests do.
- Each verification records actor, timestamp, method, criterion outcomes, evidence, revision and review limitations where applicable. Learned lessons also link the source loop revision.
- Reflection history is append-only. `submitted` records mean a human submitted text; no automatic comprehension score is inferred. Agent suggestions never replace human responses.
- Missing historical authorship is `unknown`. Legacy verified labels without structured evidence produce lint warnings, not silently fabricated verification.
- Proposals persist under `knowledge/proposals/`. The Markdown body is the content used for preview and approval, including legacy files with a duplicate body in frontmatter. Editing it changes the candidate revision: a verified candidate whose evidence no longer matches cannot be approved until its verification is reassessed.
- Approval checks source/target revisions and persists `applying` before writing canonical content. It marks `approved` only after indexing and source linkage finish. Retry approval (also available in the UI) to recover an interrupted operation without publishing twice. An already-applied proposal cannot be rejected, including legacy pending intents. If the applied knowledge was subsequently edited, recovery stops for reconciliation rather than overwriting that edit. `zdwiki index` repairs the index but does not itself finish proposal approval.
- Canonical writes are atomic; local workflow mutations use a per-vault cross-process lock. The generic knowledge API uses the application service, preserves server-owned paths, rejects changes to an existing object's type, and cannot overwrite an engineering loop by submitting another type.
- Reuse outcomes live in loop Markdown. SQLite success/failure counters are rebuilt from those records and only count the current knowledge revision; editing knowledge refreshes those counters immediately. Historical events remain available for inspection. Retrieval/open counts are not reuse evidence. Successful reuse whose loop has since changed no longer boosts ranking. A failed outcome does not automatically invalidate the knowledge.
- Original raw files remain untouched. Canonical repository writes are restricted to `wiki/` and `sources/`.

Audit old verification labels without changing them:

```powershell
python zdwiki.py learning-audit
```

After reviewing that report, `python zdwiki.py learning-audit --apply` explicitly demotes affected labels to unverified, records the audit and rebuilds the index. It preserves the text and historical evidence; it never infers a valid verification from legacy body prose. Legacy proposals without revision checks must be recompiled before approval.

## Compilation

`POST /sources/{id}/compile?mode=deterministic` remains the default. It uses normalized, redacted source registry content. It extracts candidates and produces proposals, not automatic canonical edits.

Opt-in semantic mode: `POST /sources/{id}/compile?mode=semantic`, CLI `python zdwiki.py source compile <id> --mode semantic`, or MCP `compile_source` with `source_id` and `mode`.

Semantic mode supplies at most 20,000 source characters and five retrieved knowledge pages totaling 20,000 characters. It makes one provider generation operation without application-level retry/fallback and accepts at most ten proposals. Gemini output is capped at 8,192 tokens. The proposal reason reports context truncation. Source content and retrieved context are redacted and passed as data, separate from system instructions.

Outputs are validated against a JSON schema. Citations must quote the exact bounded input and reference supplied source/section or knowledge revision. Suspected contradictions require citations from both sides and `REQUIRE_REVIEW`; a reviewer chooses disputed claims, separate applicability, or rejection. Version-specific differences may create a separate version rather than superseding old knowledge.

No configured real provider, malformed output, fabricated citation or provider failure returns an explicit error and no successful semantic result. Deterministic mode remains usable. Tests use stub providers; real-model synthesis quality still needs evaluation on representative sources.

## Verification and rollout

Implementations share application services across Web/API/CLI/MCP. Tests isolate the legacy global settings in a temporary copy of the vault, preventing writes to real knowledge.

Run backend tests with `python -m pytest apps/api/tests -q`, frontend tests with `npm --prefix apps/web test`, type-check using the installed TypeScript compiler, and build with `npm --prefix apps/web run build`. Regression coverage includes failed/missing/stale evidence, review-only analysis, approval metadata and interrupted retry, reflection attribution, reused-event deduplication/rebuild, provider errors, citation validation and adapter parity.

The initial rollout is additive. Run the dry-run audit, review warnings, then migrate only explicitly selected operational data. No external connector, user authentication, remote test executor, or automatic comprehension grading is introduced.
