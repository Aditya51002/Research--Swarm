# Rebuild progress

Resume here in a new session. Status per problem; "proof" is the test that fails without the fix.

## Step 1: urgent fixes (branch `step1-urgent-fixes`)

Tests: `backend/tests/test_step1_urgent.py` (run `cd backend && pytest`; 59 pass).

| # | Status | Proof |
|---|--------|-------|
| 1 | fixed | test_compose_passes_secrets_and_protects_redis |
| 2 | fixed (checked with one real ddgs call) | test_search_uses_ddgs_package, test_ddg_results_are_normalised |
| 3 | fixed | test_shutdown_keeps_finished_and_running_session_state |
| 4 | fixed | test_start_session_does_not_replace_sigterm_handler |
| 5 | fixed | test_critic_bad_json_is_not_approved, test_analyst_bad_json_does_not_invent_confidence |
| 6 | fixed | test_voice_returns_503_without_provider, test_image_returns_503_without_provider, test_image_provider_failure_is_not_faked_and_hides_details, test_vision_complete_raises_instead_of_returning_fake_findings |
| 7 | fixed | test_vision_complete_raises_instead_of_returning_fake_findings (no NameError) |
| 8 | fixed | test_settings_refuse_empty_or_short_jwt_secret, test_env_example_sets_jwt_secret_once_and_explains_it |
| 9 | fixed | test_recordings_are_private_to_their_owner |
| 10 | fixed | test_image_session_id_requires_ownership |
| 11 | fixed in config, not run | test_compose_passes_secrets_and_protects_redis (Docker is not installed on this machine, so `docker compose up` was not run) |
| 24 | fixed (suffix list, see `shortcut:` in search_client.py) | test_domain_key_* |
| 36 | fixed | test_ci_has_no_ec2_deploy_and_publish_is_manual |
| 37 | fixed | test_frontend_dockerfile_demo_mode_defaults_to_false |

Open notes from step 1:
- (Demo auto-on without a key is now problem 42, fixed in step 1b.)
- Recordings saved before this change sit under old unscoped Redis keys and are no longer listed. They were not deleted.
- README still mentions the removed EC2 files (problem 41, step 8).
- Problems 12-23, 25-35, 38-41 are not started.

## Step 1b: honest output (branch `step1b-honest-output`)

Tests: `backend/tests/test_step1b_honest.py` (run `cd backend && pytest`; 69 pass).

| # | Status | Proof |
|---|--------|-------|
| 42 | fixed | test_no_llm_key_does_not_turn_demo_on, test_demo_only_when_explicit, test_demo_report_is_labelled, test_demo_research_is_labelled, test_create_session_503_without_key, test_demo_seed_503_without_key, test_create_session_allowed_in_demo_mode_without_key |
| 43 | fixed | test_ddg_results_are_not_degraded, test_researcher_keeps_ddg_sources_and_confidence, test_researcher_degraded_means_no_results |

Not checked: a real run through the API (no Redis or Docker on this machine).

## Later problems (added to the plan)

| # | Status | Planned in |
|---|--------|-----------|
| 44 Cancel button (DELETE /api/sessions/{id}) | open | step 6 |
| 45 History page (GET /api/sessions) | open | step 6 |
| 46 Password reset, account deletion | open, email service not chosen yet (ask first) | step 9 |
| 47 Frontend tests (login, run, failed/partial, cancel, history) | open | step 6 |
| 48 Readable validation errors | open | step 5 |

Order: 1b, 2, 3, 4, 5 (+48), 6 (+44, 45, 47), 7, 8, 9 (46). Full plan: `docs/REBUILD_PLAN.md`.
Docker has not been run on any machine yet; mark it verified only after the owner confirms.

## Security hardening (branch `security-hardening`, branched from `step1b-honest-output` because PR #2 was not merged)

Tests: `backend/tests/test_security_hardening.py` (run `cd backend && pytest`; 135 pass), `frontend/src/utils/safeUrl.test.ts` (`cd frontend && npm test`; 11 pass).
Also run against a real uvicorn + real sockets (Redis stand-in: fakeredis TCP server): 413s, WebSocket first-message auth, logout, login slowdown, docs 404.

| # | Item | Status | Proof |
|---|------|--------|-------|
| S1 | Size limits before the body is read (image 500 KB, voice 24 MB, rest 1 MB; no login, no Content-Length) + nginx limits | done | test_oversized_content_length_is_refused_without_reading_body, test_oversized_chunked_body_is_cut_off_early, test_bad_content_length_is_400, test_nginx_body_limits_match. Limits include 8 KB multipart slack; routes still check the exact file size. |
| S2 | Per-user rate limits on image, voice, demo seed; seed is POST | done | test_heavy_endpoints_are_rate_limited_per_user, test_demo_seed_is_post_only |
| S3 | WebSocket token as first message, 5 s timeout, no token/api_key in any URL | done | test_ws_first_message_token_is_accepted, test_ws_token_in_url_is_not_enough, test_ws_closes_if_no_token_arrives, test_ws_bad_first_message_is_refused, test_api_key_in_url_is_not_accepted, test_frontend_never_puts_credentials_in_urls. A service client may still send X-API-Key as a header (not a URL). uvicorn runs with --ws-max-size 65536. |
| S4 | Login: same work for unknown emails; per-account slowdown that never locks out (free 5 tries, then 1, 2, 4, 8 s cap, counted for unknown emails too) | done | test_unknown_email_still_pays_for_a_bcrypt_check, test_guessing_gets_slower_but_owner_is_never_locked_out, test_slowdown_applies_to_unknown_emails_too, test_other_accounts_are_not_slowed |
| S5 | 24 h token with an id; POST /api/auth/logout revokes it in Redis; tokens without an id are refused (everyone logs in again once) | done | test_token_lives_24_hours_and_has_an_id, test_token_without_id_is_refused, test_logout_revokes_the_token_only, test_revoked_token_cannot_open_a_websocket, test_frontend_logout_calls_the_server |
| S6 | Generic 500 with request id; details only in server log; X-Request-ID on every response | done | test_server_errors_are_generic_and_carry_a_request_id, test_every_response_has_a_fresh_request_id, test_logs_never_contain_the_bearer_token. Not covered: agent error text still goes into live events (problem 30, step 5). |
| S7 | Only http(s) links, backend and frontend | done | test_is_http_url, test_report_drops_non_http_sources_and_claim_links, safeUrl.test.ts, test_frontend_links_go_through_safe_url_helper |
| S8 | Search text marked untrusted in all four agent prompts; sources come only from search results; unknown citation URLs dropped (finding source, report sources, report body links) | done | test_every_prompt_marks_search_text_as_untrusted, test_researcher_drops_citation_urls_search_did_not_return, test_researcher_never_takes_sources_from_model_text, test_researcher_sends_search_text_inside_an_untrusted_envelope, test_writer_removes_links_that_are_not_sources |
| S9 | nginx CSP, nosniff, frame-ancestors 'none', Referrer-Policy; /docs off unless ENABLE_DOCS | done in config; nginx not run | test_nginx_sets_security_headers_everywhere, test_docs_are_off_unless_enabled; live: /docs and /openapi.json return 404 |
| S10 | Backend runs as non-root; VITE_API_KEY removed everywhere | done in config; image not built | test_backend_image_runs_as_non_root, test_vite_api_key_is_gone |
| S11 | FastAPI 0.168.4 (Starlette 1.11.2), PyJWT 2.15.1, python-dotenv 1.2.4, pydantic-settings 2.16.4, pydantic 2.14.4, pytest 9.2.0, websockets 15.0.1, langsmith pinned to the 0.8 line; npm audit fix (Vite 8.4.6 etc.) | done, one advisory left | test_dependencies_are_past_the_fixed_versions (fails on the old requirements.txt). pip-audit: only orjson 3.13.0 (4 advisories, no fixed release exists; it comes in through langchain, our code does not call it). npm audit: 0 vulnerabilities. CI ignores those 4 ids until a fix ships. |
| S12 | Old server IP removed from ReviewerDisclaimerModal | done | test_old_server_address_is_gone |
| S13 | CI: gitleaks secret scan, pip-audit, npm audit, frontend tests; publish waits for them | done in workflow; not run on GitHub | test_ci_scans_for_secrets_and_vulnerable_dependencies |

Side effects worth knowing:
- Problem 34 is fixed on the way: `config.ts` now uses the page's own address (the CSP only allows that origin). Vite dev proxies /api and /ws to localhost:8000. `.env.example` now leaves VITE_API_BASE_URL empty.
- Existing tests changed: `test_auth.py` uses fakeredis instead of a hand-written stub; `test_step1b_honest.py` calls the seed with POST; `conftest.py` gives every test a fresh Redis. No test was weakened or removed.
- The researcher no longer falls back to "general-knowledge" sources or URLs found in model text.
- Researcher cache entries written before this change may still hold unfiltered sources until they expire.
