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
