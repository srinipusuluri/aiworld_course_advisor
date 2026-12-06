# AIVU Course Advisor — API contract

RAG + context-graph advisor for AI Virtual University (see `PLAN.html`). The LLM never invents courses or URLs: courses come from the
catalog and graph, every URL is checked against the KB allowlist, and a deterministic templated answer is always available.

## Setup
```
uv sync                      # add --extra bedrock for Bedrock support
make kb                      # builds data/build (catalog.json, graph.json, chroma/)
ollama pull qwen3:8b         # local LLM (Ollama must be running on :11434)
```

## Run
| Command | What |
|---|---|
| `make chat` | interactive CLI (`uv run python -m advisor_agent.cli --student-id <id> --thread <id> --provider ollama\|bedrock\|fake [--no-store] [--forget]`) |
| `make api` | FastAPI on http://127.0.0.1:8000 (docs at `/docs`) |
| `make test` | all deterministic tests (FakeLLM, no network); live tests are excluded |
| `make test-live` | 6 persona tests + follow-up/FAQ/off-topic against real Ollama; prints latency per turn |

## Environment variables
| Var | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | `ollama` \| `bedrock` \| `fake` (offline demo) |
| `OLLAMA_MODEL` / `OLLAMA_BASE_URL` | `qwen3:8b` / `http://localhost:11434` | |
| `BEDROCK_MODEL_ID`, `AWS_REGION` | - / `us-east-1` | needed for `bedrock` (constructible, not live-tested) |
| `AIVU_KB_DIR` | `data/build` | KB location |
| `AIVU_RUNTIME_DIR`, `CHECKPOINT_DB`, `PROFILE_DB` | `data/runtime`, `<runtime>/checkpoints.sqlite`, `<runtime>/profiles.sqlite` | memory stores |
| `SUMMARIZE_AFTER` | `16` | messages in a thread before older turns are compacted into a summary |
| `ALLOWED_ORIGINS` | `http://localhost:5173` | comma-separated CORS origins |
| `RATE_LIMIT_IP_PER_MIN` / `RATE_LIMIT_STUDENT_PER_MIN` | `60` / `20` | in-memory sliding windows |
| `MAX_TURNS_PER_THREAD` / `MAX_TOKENS_PER_THREAD` | `60` / `60000` | per-thread caps (tokens estimated as chars/4) |
| `MAX_BODY_BYTES` / `MAX_UPLOAD_BYTES` / `MAX_MESSAGE_CHARS` | 1 MB / 5 MB / 12000 | request size limits |
| `TRUSTED_PROXY_HOPS` | `0` | `0`: the socket peer is the client IP (X-Forwarded-For ignored). `n`: use the n-th X-Forwarded-For entry from the right (set to the number of proxies you run, e.g. ALB/App Runner). Always run uvicorn with `--no-proxy-headers` (as `make api` does): its default trusts X-Forwarded-For from 127.0.0.1, which lets a local caller spoof the rate-limit key. |

## Architecture (src/)
- `advisor_core/` deterministic KB access: `search`, `learning_path`, `gap_analysis`, `rank_roles`, `valid_urls`, `resolve`.
- `advisor_agent/` LangGraph agent.
  `ingest -> router -> [profile_extract -> update_memory -> (intake_ask | retrieve -> plan_path -> compose)] | [retrieve -> compose] (followup/faq) | offtopic/smalltalk -> link_guard -> finalize`
  - `llm.py` provider factory behind a tiny `LLM` protocol (`complete`, `extract`); Qwen3 thinking is disabled with `reasoning=False` and stray `<think>` text is stripped. `fake_llm.py` is the test double.
  - `rules.py` regex floor for extraction/routing (hours, years, background, explicit goal wording); the LLM only adds to it. A tier is accepted only from explicit wording.
  - `planning.py` fully deterministic: maps profile to `learning_path`; cards = the portal plan's first 3 programs; advisor-curated prerequisites are returned separately (`prerequisites`) as soft advice.
  - `guard.py` link_guard: URLs not in `valid_urls()` are removed; bolded/quoted multi-word names, and un-bolded Title Case phrases containing a course word (Bootcamp, Fundamentals, Certificate, 101...), that are not catalog names (programs, courses, lessons, roles, tiers, guides, books, glossary) or the student's own words, plus durations/amounts not present in the facts (e.g. "660 hours per week"), trigger one regeneration, then the templated answer. Plan warnings/notes are appended deterministically (the LLM is told not to discuss them). The "Open in portal" block (root link + breadcrumb, free guides/books) is appended deterministically, never written by the LLM.
  - `sanitize.py` pasted text is data: control chars and our delimiters removed, emails/phones replaced, truncated to 12k chars, wrapped in `<<<PROFILE_TEXT ... PROFILE_TEXT>>>`, extractor output is schema-constrained and short free-text values that look like instructions are dropped. Pasted text is carried in a ContextVar, never in graph state; the thread stores only a placeholder.
  - `memory.py` `Memory` protocol + `SqliteMemory` (profiles, last recommendations, thread registry, and the LangGraph `SqliteSaver` checkpointer). `forget(student_id)` deletes all of it. A DynamoDB class only has to implement the same methods. The long-term profile is stored only when `consent_stored` is true.
  - `graphview.py` per-student sub-graph JSON (Student/Background/Skill/Role/Program; HAS_BACKGROUND, HAS_SKILL, WANTS_ROLE, COMPLETED, RECOMMENDED).
- `advisor_api/` FastAPI: SSE chat, upload, graph, forget, health, limits.

Streaming note: the prose is generated and validated by `link_guard` before anything is sent, then re-chunked into `token` events, so time-to-first-token equals the full generation time. To keep the UI responsive, the deterministic cards/path are sent in a `plan` event as soon as `plan_path` finishes (typically 3-7 s into a 12-19 s turn), before the LLM writes the prose; `status` events (node names) are emitted while the graph runs. If the client disconnects, the turn stops at the next node boundary and the thread is unlocked.

## API contract
All errors (including unknown routes `404 not_found` and `405 method_not_allowed`): `{"error": {"code": str, "message": str}}`. Invalid ids anywhere give `422 validation_error`. `student_id` and `thread_id` must be UUIDs. No login: the random student UUID is the capability.

### POST /chat  (SSE, `text/event-stream`)
Body: `{"student_id", "thread_id", "message", "consent_stored": false}`. Pre-stream HTTP errors: 403 thread belongs to another student, 409 previous message still running, 413 too long, 422 invalid, 429 `rate_limited_ip|rate_limited_student|turn_limit|token_limit` (rate limits send `Retry-After`).
Events, in order:
- `status` `{"node": "router"|"profile_extract"|"retrieve"|"plan_path"|"compose"|...}` (each node name at most once)
- `plan` `{recommendations[], prerequisites[], path}` (at most once, right after `status` `plan_path`, only on turns that compute a plan; same shapes as in `final`, and `final` repeats them, so a UI can render cards early and simply overwrite them with `final`)
- `token` `{"text": "..."}` (many; concatenation equals `final.message`)
- `final` `{message, intent, phase, recommendations[], prerequisites[], path, profile, quick_replies[], guard, returning, latency_ms}`; `guard`: `{removed_urls[], unknown_names[], unsupported_numbers[], regenerated, fallback}` (diagnostics only)
- `error` `{"code": "internal_error", "message"}` (instead of token/final)
- `done` `{}` always last
`recommendations[]` card: `{order, program_id, name, level, hours, estimated_weeks:[min,max]|null, portal_weeks:[min,max], prerequisite, why[], evidence[{kind,text}], link, breadcrumb, courses[{id,name,number}], guides[{id,name,url}], books[{id,name,url}], kind}`. `prerequisites[]` has the same card shape (advisor-suggested, optional).
`path`: `{role_id, role_name, background_id, kind, reason, total_hours, estimated_weeks:[min,max]|null, portal_weeks:[min,max], steps[{order,program_id,name,hours}], prerequisites[], skipped[], warnings[], order_notes[], tier_suggestion}` (null until a plan exists).

**Time model (do not display `hours`/`total_hours`).** The portal states each program's length as `duration` (e.g. "16–22 weeks", `portal_weeks`) planned for 3–5 study hours a week. Its "≈N study hours" label is just lessons x 6 (`RP_HOURS_PER_LESSON`) and contradicts those durations (Machine Learning: 660 "hours" in 16–22 weeks), so `hours`/`total_hours` are nominal, kept only for compatibility, and must not be shown as a time commitment. `estimated_weeks` = `[ceil(min x 4/h), ceil(max x 4/h)]` for the student's `hours_per_week` h (portal pace midpoint 4): a rough estimate that scales the portal's duration; label it as such. Path-level `portal_weeks` is the sum of the steps' durations.
`profile`: `{background_id, background, current_role, years_experience, education, goal_role_id, goal, goal_text, skills[], known_programs[{id,name}], hours_per_week, preferred_tier, linkedin_url, consent_stored, missing[]}`.
`quick_replies`: `[{label, value}]` (send `value` as the next message). `phase`: `intake|recommended`. `intent`: `intake|profile_paste|recommend|followup|faq|offtopic|smalltalk`.

### POST /profile/upload  (multipart: `file`, `student_id`, `thread_id`, `consent_stored`)
PDF (magic bytes `%PDF-`, <=5 MB, <=30 pages, no encryption), `.txt` or `.md`. Returns the same JSON as the SSE `final` event (not streamed). Errors: 413 `too_large`, 415 `unsupported_type`, 400 `type_mismatch|empty|bad_pdf|bad_text|encrypted`, 422 `no_text`. The file is never stored; text goes through the same sanitising and extraction as a paste.

### GET /student/{id}/graph[?thread_id=]
`{student_id, nodes:[{id,type,label}], edges:[{source,target,type,order?}]}`.

### DELETE /student/{id}
Forget me: `{"deleted": true, "threads_deleted": n, "profile_deleted": bool}`; removes profile, recommendations, thread registry and all checkpoints. `409 busy` while a message of this student is still being answered (otherwise that turn would write the data back): retry after it finishes.

### GET /healthz
`{status: "ok"|"degraded", kb_loaded, llm_reachable, kb:{programs,courses,chunks}, llm}`; HTTP 503 only when the KB is not loaded.

## Privacy
No message content is logged (only a hashed student id, intent and latency); student/thread UUIDs in uvicorn access-log paths are redacted to `<id>`. Deleted rows are overwritten (`secure_delete`) and the checkpoint WAL is truncated on forget. Emails/phones are stripped before anything is stored or sent to a prompt. LinkedIn URLs are kept as a reference only and never fetched. Thread checkpoints hold the conversation until `forget`.
