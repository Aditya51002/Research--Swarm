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
- Demo mode still switches on by itself when no LLM key is set (`base_agent._demo_mode_enabled`), which returns canned text. Not in the 41 problems; goes away with the new engine in step 4.
- Recordings saved before this change sit under old unscoped Redis keys and are no longer listed. They were not deleted.
- README still mentions the removed EC2 files (problem 41, step 8).
- Problems 12-23, 25-35, 38-41 are not started.
