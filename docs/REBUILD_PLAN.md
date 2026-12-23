# ResearchSwarm rebuild plan

Master prompt for the rebuild. Read this and `docs/REBUILD_PROGRESS.md` at the start of every session, then resume.

Goal: fix every open problem below and make each research run finish or fail clearly, survive restarts, and give claims backed by real sources.

## First action (each session)
1. Pull main and read docs/REBUILD_PROGRESS.md.
2. Resume at the first step not marked done.

## Environment
- No live server. No deploy, no AWS.
- Everything runs locally with one command: `docker compose up --build`. Secrets come from the root `.env`.
- If Docker is missing, give the exact commands and expected result. Do not mark Docker verified until the owner confirms.
- Never print, log or commit secrets.

## Skills
- Before writing code, use ponytail:ponytail (level full): smallest complete change, no unrequested abstractions.
- Before each push, run ponytail:ponytail-review on the full diff. Fix every real finding and repeat until clean.

## Git rules
- The owner is the only author. Use the existing git user.name and user.email.
- No tool names in commits, branches, PRs or comments.
- Before each push, run `git log origin/main..HEAD --format='%an <%ae> | %cn <%ce>%n%B'` and confirm only the owner appears.
- Never push to main, force-push, rewrite history or merge. The owner merges.
- One branch and one PR per step. If the previous PR is not merged, branch from it and say so in the PR.
- Small commits with plain messages.

## How to work
For every step:
1. Read the code and all its callers. Confirm each problem still exists.
2. Write a failing test, then make the smallest fix for the root cause.
3. Run all backend tests, the frontend build, and a real run through the API.
4. Review, fix findings, rerun the tests.
5. Update docs/REBUILD_PROGRESS.md: problem number, status, and the test that proves it.
6. Commit, push, open the PR, report real test results, risks and what was not checked.
Then continue to the next step without waiting.
If a fix fails three times, stop and show the evidence.
Never claim something works without running it. Never weaken, skip or delete a test to make it pass.

Stop and ask only before: deleting data, migrating real users, deleting the old engine, adding a dependency not named here, changing this design, or spending more than a few real API calls.

## Already fixed and merged (step 1)
1-11, 24, 36, 37.

## Open problems

A. Honest output (do first)
42. base_agent._demo_mode_enabled turns demo mode on when no LLM key is set, giving canned reports with real links as sources. Demo must run only when RESEARCHSWARM_DEMO_MODE=true, and its reports must be clearly labelled as demo. With no key, creating a session returns 503.
43. DuckDuckGo results are marked degraded, so their sources are dropped and confidence is cut. Treat them as real evidence. Degraded means no results at all.

B. Reliability
12. Runs hang forever if a researcher keeps failing, or the hard token limit is hit during research.
13. A dropped Redis connection ends all agent loops and nothing restarts them. /health still says "active" with Redis down.
14. restore_sessions() starts no agents and re-sends no tasks.
15. The task timeout is 45s but agents allow 60-90s, so slow tasks run twice.
16. Two engines exist. core/graph.py is used only by tests, and crashes with InvalidUpdateError on retry_rounds when 2+ retry questions run.
17. Session keys never expire, and each finished session keeps a Redis connection.
18. Orchestrator tests stub out the agents, so the full pipeline is never tested.

C. Speed and cost
19. One Planner, Analyst, Critic and Writer serve all users, so sessions queue.
20. One LLM request can trigger 18 model attempts. There is no per-call timeout, and the RPM "budget" never limits calls.
21. Sorting providers by load overrides each agent's preferred provider. The "small" model is the same as the large one.
22. get_last_usage() is shared state, so parallel calls record wrong token counts.

D. Research quality
23. The Critic never sees raw evidence, and claim URLs are not checked against search results.
25. The "broaden keywords" retry never runs.
26. Image findings are pasted into the 500-character query, which can make it too long.

E. Security and API
27. Signup can create duplicates in a race. bcrypt blocks the event loop.
28. Uploads are read fully before the size check. Voice, image and demo seed have no rate limit. Demo seed is a GET that starts work.
29. The login token is sent in the WebSocket URL. Send it as the first message instead.
30. Some errors still return internal exception text (voice and image are fixed). Check every other route.

F. Frontend
31. In useSwarm.ts the typing queue keeps adding text after the final report loads.
32. Claim sources become links without checks. Allow only http and https.
33. There are no failed, partial or cancelled screens. The status dot stays green while reconnecting.
34. config.ts forces port 8000 and bypasses the nginx proxy. Use the same address for the page, API and WebSocket.
35. The JavaScript bundle is 849 KB. Load the 3D intro only when needed.
44. There is no Cancel button. Use DELETE /api/sessions/{id}.
45. There is no history page. Use the new GET /api/sessions.
47. There are no frontend tests. Cover login, starting a run, failed and partial states, cancel and history.
48. Validation errors can show as [object Object]. Show readable text.

G. Cleanup and accounts
38. The backend image runs as root and includes test packages. langgraph is not pinned.
39. Seven test-output .txt files are committed. orchestrator.py defines several _handle_* methods twice. Agents contain unused methods.
40. PDF export turns non-Latin text such as Hindi into "?".
41. README and docs describe models, files and an engine that the live app does not use.
46. There is no password reset or account deletion. Ask the owner which email service to use first.

## Target workflow
- The API saves a "queued" run in Postgres and returns its ID. Support an idempotency key.
- A separate worker (same image, different command) runs several runs at once. It claims them with FOR UPDATE SKIP LOCKED, a 60s lease renewed every 20s, max 3 attempts. Only the current lease holder may save.
- One LangGraph run: Planner -> parallel Researchers -> Analyst -> Critic -> Writer. A Postgres checkpoint after each step lets a crashed run resume.
- Pass session_id explicitly. Agents hold no per-session state.
- Each fact has an evidence ID and a URL that the search really returned. The Critic sees raw evidence. Unknown citations are removed.
- States: queued, running, done, partial, failed, cancelled. Every run ends within 8 minutes.
- Save the report and final status in one transaction.

Failure rules:
- LLM timeout or invalid JSON: one try on the other provider, then the step fails.
- Planner fails: use the original query as the only question.
- Some researchers fail: continue, partial.
- No evidence: failed with a reason. Never write from model memory.
- Analyst fails: write from raw evidence, partial.
- Critic fails: label "not audited", partial.
- Writer fails: failed, keep evidence, a retry only rewrites.
- Token limit: stop research, skip Critic, partial.
- Worker crash: resume, up to 3 attempts, then failed.
- Redis down: pause before the next LLM call.
- Cancel: stop the current call, cancelled.

Starting limits (in config):
- Steps: Planner 45s, Researcher 60s, Analyst 60s, Critic 45s, Writer 90s. Max 1 extra research round.
- Tokens: hard limit 13,000, with 4,500 held back for Analyst and Writer.
- Shared Redis rate limiter: Groq 28/min, Gemini 14/min. Calls wait, not fail.

Data:
- Postgres: users, runs, attachments, recordings, llm_calls, plus LangGraph checkpoint tables. Plain SQL functions in db.py.
- Redis: live events (one Stream per run), cache, rate limits. All with expiry.
- Reconnecting clients get saved state plus missed events.

API: keep existing paths. Add GET /api/sessions, POST /api/sessions/{id}/retry, and attachment_ids on create. One error format with a request ID.

Allowed new dependencies: psycopg, langgraph-checkpoint-postgres, one Unicode-capable PDF library, and vitest with React Testing Library.
Do NOT add Kafka, Kubernetes, microservices, an ORM or a repository class per table.

## Steps
1. DONE.
1b. Honest output: 42 and 43, in one small PR.
2. Safety net: honest /health (part of 13) and 18. End-to-end tests with real Redis and a fake LLM, one per failure rule. Must include: a researcher that always fails, the token limit hit during research, a dropped Redis connection, a backend restart mid-run, and an Analyst slower than the timeout. Mark tests for unbuilt behaviour as expected failures.
3. Postgres: db.py, users (27), and a migration script with a dry run and backup.
4. New engine: 12-17, 19-23, 25. Fix graph.py, rewrite llm_router.py as the provider gateway, add worker.py, behind a RUN_ENGINE flag. The old engine stays the default.
5. API and live events: 26, 28-30, 48, new endpoints, Redis Streams.
6. Frontend: 31-35, 44, 45, 47.
7. Switch over: run 5 real queries on both engines, compare time, tokens, sources and failures, and show the owner. After approval, delete orchestrator.py, task_dag.py and message_bus.py.
8. Cleanup: 38-41.
9. Accounts: 46.

## Done means
- A fresh clone plus .env starts with one command, and a real query produces a cited report.
- Every failure rule has a passing test, with no expected failures left.
- Killing the worker mid-run, restarting Redis and restarting the API each leave the run finished or clearly failed, never stuck.
- 10 runs at once all reach a final state.
- Every web citation opens a URL returned by the search. Image evidence is labelled as an upload.
- Two users cannot see each other's runs, images or recordings.
- All 48 problems are marked in docs/REBUILD_PROGRESS.md with proof, or listed as open with a reason.

Final report: what changed, real test results, what is still open, and what could not be checked.
