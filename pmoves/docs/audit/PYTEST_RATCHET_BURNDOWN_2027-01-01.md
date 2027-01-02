# Pytest Ratchet Burn-Down Ledger (Path A Companion)

**Baseline:** `pmoves/configs/pytest_ratchet/_known_failures.yaml` — **163 entries** (98 FAIL, 65 ERROR across 80 modules).
**Policy:** Operator-approved **Path B + Path A burn-down** (2027-01-01): the 9 unbaselined regressions that landed with `#3645` (`A0-CARTOGRAPHER`) were **repaired at source** rather than baselined (`PR #3672`, count stays **163 -> 163**, zero growth). Every one of the 163 pre-existing baselined entries is tracked below in burn-down wave order so the ratchet only ever moves down.

> Rule from `_known_failures.yaml`: never run `--write-baseline` on a developer laptop (worktrees + initialized submodules diverge from CI). Fix a cluster, verify CI passes those tests, then prune those exact entries from `_known_failures.yaml` — any fixed-but-still-listed test fails the gate as STALE, enforcing real burn-down.

## Wave Summary

| Wave | Cluster | Entries | Expected Leverage |
|---|---|---:|---|
| **Wave 1** | Core unit / tooling / contract + ClawZ submodule | 37 (12 FAIL, 25 ERROR) | High — missing test deps in `.github/requirements-tests.txt` (e.g. `creator-operator`, `clap-embed`, `clip-embed`, `sso-auth`) and uninitialized ClawZ checkout; single-PR wins like the 2026-08-16 `-57` `python-multipart` drop |
| **Wave 2** | Env/tier layout + Docker/compose hardening | 24 (24 FAIL, 0 ERROR) | High — deterministic static checks (`TestTierFilesExist`, `TestNonRootUser`, `TestDockerfileSecurity`, `TestHardenedServicesExist`); no running stack needed |
| **Wave 3** | Service unit/API + CHIT/CGP/geometry/beats | 49 (28 FAIL, 21 ERROR) | Medium — isolated service fixtures (`gateway_agent` 23, `semantic-cache` 16, `chit_contract_schemas` 5, `flute` 7, `cymatic` 6, `p7-room` 3, `a2a` 1); many share import/env aliases (`pmoves.services.semantic_cache`, `deepresearch` concatenated `from __future__`) |
| **Wave 4** | Live-service / integration / functional | 53 (34 FAIL, 19 ERROR) | Hardest in unit-only CI — either mark `@pytest.mark.integration` / move to live-stack smoke lane, or supply deterministic mock fixtures (`pr483_critical_path` 9, `PMOVES.yt/test_integration` 7, `a2ui_bridge_integration` 5, `voice_relay_e2e`, etc.) |
| **Total** | **80 modules** | **163** | **Ratchet floor: downward-only** |

## Related CI Blockers (Separate from Python Ratchet)

- **`claude-review` workflow** (`Claude Code Review`): failing on every branch with `Claude execution failed: result is_error:true` (`ANTHROPIC_API_KEY` empty — `CLAUDE_CODE_OAUTH_TOKEN` expired/invalid in Actions secrets). Not a required branch-protection context on `main` (`["python-tests", "hardening-validation", "verify", "submodule-gitlink-gate"]`), but `pr_closeout.py` checks all non-neutral check runs; operator secret refresh clears it fleet-wide.
- **`Review Collect` workflow**: failing with `create-github-app-token: A JSON web token could not be decoded` — operator GH App private key (`GH_APP_SEC`) refresh per `CANONICAL_NAMES` §5.

## Wave 1 — Core unit / tooling / contract (34)

| Module | Count | Entries |
|---|---:|---|
| `tests.services.test_content_provenance_gate` | 3 | FAIL: `test_new_content_topics_validate_against_contracts`; FAIL: `test_preview_pipeline_rejects_low_signal_content`; FAIL: `test_preview_pipeline_shapes_attests_and_accepts` |
| `tests.test_github_app_setup.TestGitHubAppSetup` | 2 | FAIL: `test_env_shared_contains_gh_app_credentials`; FAIL: `test_env_shared_exists` |
| `docs.PMOVES.AI PLANS.PMOVES.yt.test_n8n_workflow` | 1 | ERROR: `test_workflow` |
| `pmoves/tests/integration/test_voice_relay_e2e.py` | 1 | ERROR: `<pytest-harness>` |
| `services.clap-embed.tests.test_app` | 1 | ERROR: `<collection-error>` |
| `services.clap-embed.tests.test_embedder` | 1 | ERROR: `<collection-error>` |
| `services.clap-embed.tests.test_nats_responder` | 1 | ERROR: `<collection-error>` |
| `services.clip-embed.tests.test_app` | 1 | ERROR: `<collection-error>` |
| `services.clip-embed.tests.test_embedder` | 1 | ERROR: `<collection-error>` |
| `services.common.tests.test_topology_networks_wiring` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_app` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_attribution` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_dispatcher` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_fanout` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_models` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_n8n_export` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_omnivoice_client` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_operator` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_operator_select` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_router` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_schemas` | 1 | ERROR: `<collection-error>` |
| `services.creator-operator.tests.test_voice_operator` | 1 | ERROR: `<collection-error>` |
| `services.sso-auth.tests.test_jwt_verify` | 1 | ERROR: `<collection-error>` |
| `services.sso-auth.tests.test_login` | 1 | ERROR: `<collection-error>` |
| `services.sso-auth.tests.test_oidc` | 1 | ERROR: `<collection-error>` |
| `services.tokenism-simulator.tests.test_approval_gate` | 1 | ERROR: `<collection-error>` |
| `tests.services.test_voice_cloning.TestCloningSynthesisProvider` | 1 | FAIL: `test_synthesis_provider_initialization` |
| `tests.test_hirag_gateway` | 1 | FAIL: `test_hirag_query_returns_stubbed_results` |
| `tests.test_multiagent_workflow` | 1 | FAIL: `test_multiagent_video_to_search_pipeline` |
| `tests.test_pmoves_yt` | 1 | FAIL: `test_yt_download_uses_stubs` |
| `tests.test_tools` | 1 | ERROR: `<collection-error>` |

## Wave 1 — Submodule / ClawZ field (3)

| Module | Count | Entries |
|---|---:|---|
| `tests.test_clawz_field.TestClawZSubmodule` | 3 | FAIL: `test_core_channel_count`; FAIL: `test_extension_count`; FAIL: `test_package_json_valid` |

## Wave 2 — Generated / node-local env & tier files (12)

| Module | Count | Entries |
|---|---:|---|
| `tests.fresh_start.test_env_layout.TestTierFilesExist` | 7 | FAIL: `test_all_tier_files_exist`; FAIL: `test_tier_file_exists[agent]`; FAIL: `test_tier_file_exists[api]`; FAIL: `test_tier_file_exists[data]`; *(+3 more)* |
| `tests.fresh_start.test_chit_integration.TestCHITManifestV2` | 1 | FAIL: `test_manifest_entries_have_tier` |
| `tests.fresh_start.test_env_layout.TestCHITManifestV2` | 1 | FAIL: `test_manifest_v2_entries_have_tier` |
| `tests.fresh_start.test_env_layout.TestDockerComposeAnchors` | 1 | FAIL: `test_invidious_uses_tier_media_anchor` |
| `tests.fresh_start.test_env_layout.TestNoLegacyEnvGenerated` | 1 | FAIL: `test_no_services_use_legacy_env` |
| `tests.fresh_start.test_fresh_deployment.TestDatabaseMigrations` | 1 | FAIL: `test_supabase_migrations_are_valid_sql` |

## Wave 2 — Docker / compose hardening (12)

| Module | Count | Entries |
|---|---:|---|
| `tests.hardening.test_docker_hardening.TestNonRootUser` | 7 | FAIL: `test_service_has_user_directive[botz-gateway]`; FAIL: `test_service_has_user_directive[flute-gateway]`; FAIL: `test_service_has_user_directive[gateway-agent]`; FAIL: `test_service_has_user_directive[github-runner-ctl]`; *(+3 more)* |
| `tests.hardening.test_docker_hardening.TestDockerfileSecurity` | 2 | FAIL: `test_dockerfile_uses_specific_uid[flute-gateway-pmoves/services/flute-gateway/Dockerfile]`; FAIL: `test_dockerfile_uses_specific_uid[tokenism-simulator-pmoves/services/tokenism-simulator/Dockerfile]` |
| `tests.hardening.test_docker_hardening.TestHardenedServicesExist` | 1 | FAIL: `test_critical_hardened_services_defined` |
| `tests.hardening.test_docker_hardening.TestSecretsManagement` | 1 | FAIL: `test_github_runner_uses_secrets` |
| `tests.hardening.test_docker_hardening.TestValidationScriptIntegration` | 1 | FAIL: `test_validation_script_checks_flute_gateway` |

## Wave 3 — Service unit/API tests (36)

| Module | Count | Entries |
|---|---:|---|
| `services.deepresearch.tests.test_parsing` | 5 | FAIL: `test_parse_model_output_falls_back_to_text`; FAIL: `test_parse_model_output_from_code_block`; FAIL: `test_parse_model_output_handles_inline_json`; FAIL: `test_prepare_result_normalises_sources[sources0-expected_urls0]`; *(+1 more)* |
| `services.semantic-cache.tests.test_cipher_layer.TestCipherSearch` | 4 | FAIL: `test_search_disabled`; FAIL: `test_search_hit`; FAIL: `test_search_http_error_fail_open`; FAIL: `test_search_miss` |
| `services.semantic-cache.tests.test_cache.TestCacheLookup` | 3 | ERROR: `test_lookup_hit`; ERROR: `test_lookup_miss_no_rows`; ERROR: `test_lookup_rpc_failure_fail_open` |
| `services.semantic-cache.tests.test_cipher_layer.TestCipherStore` | 3 | FAIL: `test_store`; FAIL: `test_store_failure_is_non_blocking`; FAIL: `test_store_network_exception_fail_open` |
| `services.semantic-cache.tests.test_proxy.TestPassthroughNonCacheable` | 3 | ERROR: `test_passthrough_high_temperature`; ERROR: `test_passthrough_more_than_three_messages`; ERROR: `test_passthrough_tools` |
| `services.nats_event_bus.tests.test_app` | 2 | FAIL: `test_read_events_limit_is_respected`; FAIL: `test_subscriber_disabled_when_nats_url_empty` |
| `services.semantic-cache.tests.test_cache.TestCacheStore` | 2 | ERROR: `test_store_failure_is_non_blocking`; ERROR: `test_store_new_entry` |
| `services.semantic-cache.tests.test_cache.TestCacheStoreLifecycle` | 2 | ERROR: `test_close_releases_client`; ERROR: `test_init_creates_client` |
| `services.semantic-cache.tests.test_cipher_layer.TestCipherLifecycle` | 2 | FAIL: `test_close`; FAIL: `test_init` |
| `services.semantic-cache.tests.test_proxy.TestCacheHit` | 2 | ERROR: `test_cache_hit_cipher_l0`; ERROR: `test_cache_hit_pgvector_l1` |
| `services.deepresearch.tests.test_worker` | 1 | ERROR: `<collection-error>` |
| `services.semantic-cache.tests.test_cache.TestCacheCount` | 1 | ERROR: `test_count_returns_total` |
| `services.semantic-cache.tests.test_cache.TestCacheDimensionFilter` | 1 | ERROR: `test_dimension_mismatch_filtered_by_sql` |
| `services.semantic-cache.tests.test_cache.TestCacheIncrement` | 1 | ERROR: `test_increment_hit` |
| `services.semantic-cache.tests.test_cache.TestCacheTTL` | 1 | ERROR: `test_ttl_expired_entries_not_returned` |
| `services.semantic-cache.tests.test_proxy.TestCacheMissForward` | 1 | ERROR: `test_cache_miss_forwards_to_tensorzero` |
| `services.semantic-cache.tests.test_proxy.TestHealthEndpoint` | 1 | ERROR: `test_health_endpoint` |
| `services.semantic-cache.tests.test_proxy.TestMetricsEndpoint` | 1 | ERROR: `test_metrics_endpoint` |

## Wave 3 — CHIT / CGP / geometry / beats (13)

| Module | Count | Entries |
|---|---:|---|
| `tools.tests.test_cymatic` | 6 | FAIL: `test_cymatic_features_shape`; FAIL: `test_glyph_params_driven_by_real_cymatic_features`; FAIL: `test_harmonic_tone_more_harmonic_than_noise`; FAIL: `test_harmonicity_symmetry_empty_safe`; *(+2 more)* |
| `tests.test_chit_contract_schemas` | 5 | FAIL: `test_geometry_cgp_schema_accepts_wire_specs[chit.cgp.v0.2-contracts_dir1]`; FAIL: `test_geometry_cgp_schema_accepts_wire_specs[chit.cgp.v1.0-contracts_dir1]`; FAIL: `test_swarm_meta_schema_tightens_fitness_and_unknown_fields[contracts_dir1]`; FAIL: `test_tokenism_topics_are_registered_and_payloads_validate[contracts_dir1]`; *(+1 more)* |
| `services.flute-gateway.test_cgp_consumer` | 1 | ERROR: `<collection-error>` |
| `tests.test_wger_cgp_validation.TestHealthConstellationExamples` | 1 | FAIL: `test_workout_constellation_example` |

## Wave 4 — Live-service / integration / functional (53)

| Module | Count | Entries |
|---|---:|---|
| `tests.integration.test_pr483_critical_path` | 9 | ERROR: `test_critical_path_agent_zero`; ERROR: `test_critical_path_hirag_v2`; ERROR: `test_critical_path_nats`; ERROR: `test_critical_path_supabase`; *(+5 more)* |
| `docs.PMOVES.AI PLANS.PMOVES.yt.test_integration` | 7 | ERROR: `test_full_ingest`; ERROR: `test_hirag_emit`; ERROR: `test_jellyfin_mapping`; ERROR: `test_n8n_workflow`; *(+3 more)* |
| `tests.functional.test_a2ui_bridge_integration` | 5 | FAIL: `test_a2ui_bridge_health`; FAIL: `test_a2ui_bridge_metrics`; FAIL: `test_a2ui_event_publish`; FAIL: `test_a2ui_simulate_endpoint`; *(+1 more)* |
| `tests.integration.test_gateway_agent_integration.TestHealthAndMetrics` | 5 | ERROR: `test_secrets_endpoint_masks`; ERROR: `test_secrets_endpoint_rejects_invalid_key`; ERROR: `test_secrets_endpoint_requires_auth`; ERROR: `test_secrets_endpoint_structure`; *(+1 more)* |
| `tests.integration.test_gateway_agent_integration.TestToolDiscovery` | 5 | FAIL: `test_discover_tools_from_gateway`; FAIL: `test_fallback_tools_when_agent_zero_down`; FAIL: `test_tool_cache_refresh`; FAIL: `test_tools_category_filter`; *(+1 more)* |
| `tests.integration.test_gateway_agent_integration.TestServiceHealth` | 4 | FAIL: `test_agent_zero_accessible`; FAIL: `test_cipher_accessible`; FAIL: `test_gateway_agent_accessible`; FAIL: `test_tensorzero_accessible` |
| `tests.integration.test_gateway_agent_integration.TestSkillsStorage` | 4 | FAIL: `test_search_skills`; FAIL: `test_search_skills_with_category`; FAIL: `test_store_skill_missing_fields`; FAIL: `test_store_skill_request_format` |
| `tests.integration.test_gateway_agent_integration.TestEndToEndWorkflows` | 3 | FAIL: `test_category_browse_workflow`; FAIL: `test_discovery_to_execution_workflow`; FAIL: `test_health_dependency_workflow` |
| `tests.integration.test_gateway_agent_integration.TestToolExecution` | 3 | FAIL: `test_execute_nonexistent_tool`; FAIL: `test_execute_tool_response_format`; FAIL: `test_execute_with_timeout` |
| `tests.integration.test_gateway_agent_integration.TestErrorHandling` | 2 | ERROR: `test_concurrent_requests`; FAIL: `test_invalid_json_request` |
| `tests.integration.test_gateway_agent_integration.TestOpenAPIDocumentation` | 2 | FAIL: `test_openapi_paths_documented`; FAIL: `test_openapi_schema` |
| `tests.smoke.test_critical_path` | 1 | FAIL: `test_postgres_health` |
| `tests.smoke.test_health_endpoints` | 1 | FAIL: `test_service_health_endpoint[postgres]` |
| `tests.smoke.test_supabase_network` | 1 | FAIL: `test_supabase_network_exists` |
| `tests.smoke.test_supabase_selfhosted` | 1 | FAIL: `test_supabase_network_exists` |

