# Graph Report - LTBridge  (2026-12-29)

## Corpus Check
- 274 files · ~383,599 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 23 file(s) not represented in the graph (top: .woff2 11, (none) 3, .ico 2)

## Summary
- 6394 nodes · 17572 edges · 194 communities (171 shown, 23 thin omitted)
- Extraction: 92% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 1428 edges (avg confidence: 0.89)
- Token cost: 367,399 input · 0 output

## Graph Freshness
- Built from commit: `cd38a051`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- fire_both
- routes.py
- json
- _warm_up_engine
- _resolve_static_path
- .from_env
- index-CCa7ea2Y.js
- api.ts
- t
- test_static_files.py
- Real-vLLM Bench
- Whatlang Data Generator
- conftest.py
- typing
- test_boundary.py
- Task 13 — B1 wrapper-overhead / B2 e2e sanity benchmark report
- API Endpoints & UI
- Concurrency Sweep Bench
- subprocess
- i
- Real-vLLM benchmark — Rust-free tree (2026-08-15)
- page.ts
- Segment
- test_split_runner.py
- controller.ts
- run
- html_tree.py
- test_plan_route.py
- text_cut.py
- Mr
- pytest
- fake.ts
- test_optional.py
- Package Metadata
- Nd
- post_translate
- test_html_cut.py
- check_structure
- s
- html_cut.py
- test_prompt.py
- CheckRules
- U
- main.tsx
- tf
- test_added_tags_runner.py
- test_script_text.py
- typing
- test_split_runner_fixes.py
- release_version.py
- test_piece_runner.py
- fixtures.ts
- test_config_copy_style.py
- test_html_tree.py
- test_malformed_source.py
- test_engine_info.py
- Panel.tsx
- run_html
- wl
- test_added_tags.py
- package.json
- c
- runner.ts
- check_structure
- real.spec.ts
- test_html_texts_runner.py
- test_cost_headers_core.py
- ._chat
- test_llm_client_complete.py
- test_fence.py
- script_text.py
- test_piece_route.py
- runner.py
- with
- test_an_at_value_reads_a_file
- re
- whatlang.py
- check_graph.py
- test_build_page.py
- test_join_runner.py
- smoke_wheels.py
- test_split_routes.py
- test_stats_headers_core.py
- test_observer.py
- lo
- test_split_limits.py
- Config
- test_html_texts_fix_wave.py
- join.test.ts
- test_streaming_cancel.py
- prices.py
- test_text_scripts.py
- test_plan.py
- Prompt
- controller.test.ts
- publish
- test_publish_release.py
- test_text_cut.py
- argparse
- MockBehavior
- LLMClient
- test_join.py
- _dump_script
- test_html_attrs.py
- math
- ip
- source.spec.ts
- notices.mjs
- CostTally
- Cost headers (cost protocol version 1)
- test_formatting.py
- test_streaming_stats_granian.py
- test_an_exception_in_one_batch_task_keeps_only_that_batch_and_cancels_nothing
- table
- wrapper_page
- test_split_requests_golden.py
- engine_price
- os
- test_main_passes_the_flag
- publish_release.py
- test_cost_headers_routes.py
- sys
- test_html_texts_time.py
- changelog.py
- test_release_version.py
- origin.spec.ts
- split_request_corpus.py
- LTBridge
- test_llm_client_cost.py
- pathlib
- files.spec.ts
- compilerOptions
- random
- test_workflows.py
- test_no_language_code.py
- test_prices.py
- post_app
- test_changelog.py
- Changelog
- test_config_prices.py
- call_cost
- app.py
- copy
- server/__init__.py
- test_attribute_answer_that_breaks_the_join_is_taken_back
- test_llm_client_reasoning.py
- test_release_files.py
- _RespondingClient
- test_release_command.py
- paragraphs
- ci.yml
- pathlib
- test_html_texts_off_sends_the_requests_of_today
- test_whatlang_port.py
- Request statistics in response headers (protocol version 1)
- Per-round tables
- fixtures.ts
- release.md
- Bridge API: plan, piece and info
- mock_upstream.py
- test_metrics_endpoint.py
- test_static_cache.py
- biome.json
- states.spec.ts
- frame.spec.ts
- Real-vLLM benchmark — dedicated engine box (2026-08-15, authoritative)
- @playwright/test
- Recorder
- test_errors_split.py
- valid_pair
- notices.test.ts
- tsconfig.node.json
- Response
- stats_headers.py
- test_builder_omits_a_bad_token_count
- Reply
- LTBridge
- checks.py
- round_cost
- backend/README.md

## God Nodes (most connected - your core abstractions)
1. `Reply` - 290 edges
2. `FakeEngine` - 288 edges
3. `run()` - 228 edges
4. `fake_translate()` - 157 edges
5. `t()` - 146 edges
6. `i()` - 129 edges
7. `Config` - 122 edges
8. `r()` - 119 edges
9. `Segment` - 88 edges
10. `check_structure()` - 75 edges

## Surprising Connections (you probably didn't know these)
- `Decisions and rulings` --references--> `cost_headers()`  [INFERRED]
  docs/cost-headers.md → backend/src/ltbridge/core/cost_headers.py
- `The builder` --references--> `cost_headers()`  [INFERRED]
  docs/cost-headers.md → backend/src/ltbridge/core/cost_headers.py
- `How a client joins the pieces` --references--> `space_between()`  [INFERRED]
  docs/bridge-api.md → backend/src/ltbridge/core/join.py
- ``--workers N` breaks `/metrics` (review Important-5)` --references--> `create_app()`  [INFERRED]
  bench/REPORT.md → backend/src/ltbridge/server/app.py
- `Optimizations applied (in order, each re-validated against the full differential suite)` --references--> `lifespan()`  [INFERRED]
  bench/REPORT.md → backend/src/ltbridge/server/app.py

## Import Cycles
- None detected.

## Communities (194 total, 23 thin omitted)

### Community 0 - "fire_both"
Cohesion: 0.09
Nodes (36): assert_parity(), _fire(), fire_both(), last_payload(), _snap(), Snapshot, with_text_label(), test_bridge_info_is_a_decided_difference() (+28 more)

### Community 1 - "routes.py"
Cohesion: 0.05
Nodes (41): finish(), improve_formatting(), Piece, _check_form_alternatives(), _check_params(), _check_typed_fields(), _classify_u32_failure(), detect() (+33 more)

### Community 2 - "json"
Cohesion: 0.04
Nodes (41): bad_response(), _byte_offset(), byte_position(), _closed_string_end(), empty_choices(), _enclosing_container(), fallback_reason(), field_spans() (+33 more)

### Community 3 - "_warm_up_engine"
Cohesion: 0.32
Nodes (7): _warm_up_engine(), B2 — end-to-end sanity vs. a real vLLM upstream, B2 summary: informational PASS (model dominates; no gate to fail). Two confounds found, diagnosed, and fixed (engine cold-start ordering + per-arm prefix-cache contamination); warm-up now uses the real prompt shape., Confound 1 — engine cold-start ordering (found and fixed, prior investigation), Confound 2 — prefix-cache contamination across arms (review Important-1, fixed this wave), Confound-fix follow-up — warm-up now uses the real prompt shape (review Minor-13), Fresh results (both fixes applied) — 2 runs

### Community 4 - "_resolve_static_path"
Cohesion: 0.40
Nodes (4): _resolve_static_path(), test_exact_match_only_excludes_bare_api_path(), test_resolve_static_path_root_is_canonicalized_as_slash(), test_trailing_slash_on_api_path_excluded_from_static_resolution()

### Community 5 - ".from_env"
Cohesion: 0.10
Nodes (22): env_flag(), html_flag(), split_flag(), _build_parser(), clean_ltbridge_env(), test_an_unknown_html_switch_value_gives_off_with_one_warning(), test_an_unset_html_texts_variable_gives_on(), test_bad_split_numbers_are_normalised() (+14 more)

### Community 6 - "index-CCa7ea2Y.js"
Cohesion: 0.03
Nodes (91): acquire(), ah(), as(), Bf(), bh(), bn(), bs(), bt() (+83 more)

### Community 7 - "api.ts"
Cohesion: 0.04
Nodes (88): fakeTranslate(), aborted(), fakeFetch(), manualTimers(), causeOf(), patient(), Api, ApiError (+80 more)

### Community 8 - "t"
Cohesion: 0.07
Nodes (69): am(), b(), bm(), Bp(), br(), cm(), dh(), dm() (+61 more)

### Community 9 - "test_static_files.py"
Cohesion: 0.12
Nodes (28): get_static_dir(), _client(), _index_text(), test_built_text_files_use_lf(), test_content_security_policy_matches_the_inline_script(), test_delete_on_exact_api_path_still_gets_generic_405(), test_favicon_bytes_did_not_change(), test_favicon_ico_served_with_icon_content_type_and_bytes() (+20 more)

### Community 10 - "Real-vLLM Bench"
Cohesion: 0.08
Nodes (21): _bodies_for(), _build_report(), _fairness_table(), _load_results(), main(), measure_cell(), _median_over_rounds(), _median_table() (+13 more)

### Community 11 - "Whatlang Data Generator"
Cohesion: 0.10
Nodes (20): dump_case_tables(), emit(), _fmt_ranges(), _fmt_str_tuple(), locate_crate(), main(), parse_alphabets(), parse_case_tables() (+12 more)

### Community 12 - "conftest.py"
Cohesion: 0.08
Nodes (27): _arm_rows(), b1(), b2(), bench_c1(), bench_c32(), bench_c8(), _launch_mock(), main() (+19 more)

### Community 13 - "typing"
Cohesion: 0.02
Nodes (46): _consume(), _encode(), _fallback_chunk(), _heartbeat_stream(), respond_with_grace(), respond_with_stats(), run_while_connected(), _stats_response() (+38 more)

### Community 14 - "test_boundary.py"
Cohesion: 0.14
Nodes (17): _client(), _inner(), _proxy_health(), test_boundary_carries_no_metrics_of_its_own(), test_exact_api_path_is_delegated_to_the_inner_app(), test_extra_api_paths_is_exact_match_only(), test_extra_api_paths_lets_a_host_route_through(), test_extra_api_paths_widens_the_static_exclusion_too() (+9 more)

### Community 15 - "Task 13 — B1 wrapper-overhead / B2 e2e sanity benchmark report"
Cohesion: 0.15
Nodes (13): Amended gate (2026-08-12, review + human amendment, commit `e5abca1`), B1 — final verdict: **PASS**, B1 — fresh results (amended gate, current/authoritative), B1 — original investigation (pre-amendment; historical record), Baseline (brief's code, unmodified) — 3 full runs, Environment, Live sanity tests, Results under the old (retired) gate — historical, 5 post-optimization runs (+5 more)

### Community 16 - "API Endpoints & UI"
Cohesion: 0.24
Nodes (10): #char-count / #char-limit counter, #detected-lang indicator, #source-lang select (Auto Detect), #source-text textarea, #status-msg (aria-live polite), #swap-btn (swap languages), #target-lang select, #target-text readonly output (+2 more)

### Community 17 - "Concurrency Sweep Bench"
Cohesion: 0.22
Nodes (13): _build_report(), _derived_table(), _env_lines(), _load_results(), main(), _measure_arms(), _median_arm(), _median_table() (+5 more)

### Community 18 - "subprocess"
Cohesion: 0.10
Nodes (16): _run(), _checkout_and_pull(), _gitdir_pointer(), main(), resolve_head(), run(), _self_heal_worktree(), try_run() (+8 more)

### Community 19 - "i"
Cohesion: 0.08
Nodes (73): aa(), al(), ao(), ba(), ca(), ch(), cl(), da() (+65 more)

### Community 20 - "Real-vLLM benchmark — Rust-free tree (2026-08-15)"
Cohesion: 0.22
Nodes (9): Comparison vs. mock-sweep expectations, Environment, Median summary per C (median of round 1 + round 2 — the authoritative numbers), Per-cell results (both rounds), Real-vLLM benchmark — Rust-free tree (2026-08-15), Round 1 (rust-first per cell-pair), Round 2 (py-first per cell-pair), Surprises (+1 more)

### Community 21 - "page.ts"
Cohesion: 0.05
Nodes (104): dependencies, @base-ui/react@1.9.0, react@19.3.1, react-dom@19.3.1, canRetryPlan(), isAnswered(), keyMessageOf(), messageOf() (+96 more)

### Community 22 - "Segment"
Cohesion: 0.03
Nodes (28): Part, Prompt, PromptBuilder, _run_edges(), Segment, sent_text(), byte_count(), first_call_cap() (+20 more)

### Community 23 - "test_split_runner.py"
Cohesion: 0.06
Nodes (55): utf8_len(), make_info(), test_no_answer_gives_none(), Clock, config(), drop_last_paragraph_of(), reply(), long_text() (+47 more)

### Community 24 - "controller.ts"
Cohesion: 0.05
Nodes (89): Ask, bomOf(), Boot, Cleared, createController(), askPlan(), boot(), change() (+81 more)

### Community 25 - "run"
Cohesion: 0.06
Nodes (46): run(), _add_closers(), _and_or_reply(), assert_nothing_hidden(), assert_stopped(), letter_run(), long_text(), paragraph() (+38 more)

### Community 26 - "html_tree.py"
Cohesion: 0.06
Nodes (24): _bare_tag_name(), _attribute_text(), browser_name(), _Finder, has_markup(), _is_bad_tag(), is_mendable(), _malformed_token() (+16 more)

### Community 27 - "test_plan_route.py"
Cohesion: 0.06
Nodes (46): _app(), _config(), gate(), _Gate, _hold_one_plan(), _html_document(), _long(), _multipart() (+38 more)

### Community 28 - "text_cut.py"
Cohesion: 0.05
Nodes (37): _balanced_cuts(), _between_phrases(), _cover_row(), _cut_boundary(), cut_text(), covers(), _ends_sentence(), halve_text() (+29 more)

### Community 29 - "Mr"
Cohesion: 0.08
Nodes (59): Ae(), an(), Ar(), bl(), a(), e(), i(), n() (+51 more)

### Community 30 - "pytest"
Cohesion: 0.14
Nodes (21): LlmError, main(), _case_param(), test_run_segments_refuses_a_missing_cut_list(), _client(), _client_returning(), _RaisingClient, test_choice_without_message_is_bad_response() (+13 more)

### Community 31 - "fake.ts"
Cohesion: 0.07
Nodes (46): BYTES_PIECE_CHARS, CODES, copyMarkup(), createFake(), answer(), info(), placeOf(), plan() (+38 more)

### Community 32 - "test_optional.py"
Cohesion: 0.04
Nodes (53): plain_text(), answer_lines(), AttrSlot, batch_text(), batches(), ok(), defer(), _multiline() (+45 more)

### Community 34 - "Nd"
Cohesion: 0.09
Nodes (52): ac(), Ad(), bc(), Bd(), bo(), cc(), Ci(), dd() (+44 more)

### Community 35 - "post_translate"
Cohesion: 0.13
Nodes (27): post_translate(), _body(), _config(), _cutting_engine(), _drop_once(), _long_text(), _prompt_count(), stats() (+19 more)

### Community 36 - "test_html_cut.py"
Cohesion: 0.12
Nodes (42): cut_html(), halve_html(), html_text_runs(), repair_html(), _assert_letters_sent(), _assert_no_cut_inside_a_tag(), _check_properties(), _copies() (+34 more)

### Community 37 - "check_structure"
Cohesion: 0.07
Nodes (44): check_answer(), _para(), test_answer_adding_an_unclosed_attribute_and_closing_tag_fails_tags_once(), test_answer_adding_an_unclosed_script_fails_tags(), test_answer_cut_off_before_a_stray_lt_fails(), test_answer_keeping_or_dropping_the_units_own_stray_passes(), test_check_rules_html_defaults_to_false(), test_check_structure_subset() (+36 more)

### Community 38 - "s"
Cohesion: 0.10
Nodes (49): Au(), bu(), Cp(), Cu(), du(), eu(), ff(), fu() (+41 more)

### Community 39 - "html_cut.py"
Cohesion: 0.06
Nodes (42): _allowed(), _blocks(), fix(), group(), inner(), _cut_span(), _emit(), _flat_items() (+34 more)

### Community 40 - "test_prompt.py"
Cohesion: 0.12
Nodes (31): _explains(), walk(), _is_label_line(), _made_up_line(), _prompt(), test_auto_source_user_prompt(), test_clean_changes_nothing_without_a_target(), test_clean_drops_no_text_around_a_label() (+23 more)

### Community 41 - "CheckRules"
Cohesion: 0.06
Nodes (37): CheckRules, is_malformed(), _old_check_structure(), test_added_script_or_style_on_a_malformed_source_fails(), test_added_script_or_style_on_a_malformed_source_fails_check_answer(), test_added_script_or_style_on_a_well_formed_source_fails(), test_added_table_fails(), test_added_tag_in_a_source_with_select_or_datalist_fails() (+29 more)

### Community 42 - "U"
Cohesion: 0.09
Nodes (39): be(), Ce(), De(), dl(), dp(), ea(), ee(), fa() (+31 more)

### Community 43 - "main.tsx"
Cohesion: 0.09
Nodes (17): Box, createDraft(), flush(), give(), settle(), show(), setup(), TextOwner (+9 more)

### Community 44 - "tf"
Cohesion: 0.09
Nodes (36): af(), Ai(), ap(), at(), cf(), ct(), ef(), hp() (+28 more)

### Community 45 - "test_added_tags_runner.py"
Cohesion: 0.07
Nodes (31): _always(), _answers(), _is_html(), _messages(), _record(), _tagging_engine(), reply(), test_a_cleaned_answer_that_is_too_short_is_refused() (+23 more)

### Community 46 - "test_script_text.py"
Cohesion: 0.03
Nodes (59): fix_scripts(), merge_script(), _piece(), _script(), test_a_blank_short_or_control_answer_string_is_not_taken(), test_a_division_after_a_word_a_number_or_a_bracket_is_read(), test_a_division_after_the_property_default_keeps_the_code_of_the_source(), test_a_json_answer_whose_keys_are_translated_keeps_the_source_keys() (+51 more)

### Community 47 - "typing"
Cohesion: 0.11
Nodes (23): always(), answers(), _attribute_answer(), config(), _prompt(), test_a_fence_in_each_answer_gives_the_source_with_the_mark(), test_a_refused_fence_starts_the_repair(), test_a_source_with_its_own_fence_keeps_it() (+15 more)

### Community 48 - "test_split_runner_fixes.py"
Cohesion: 0.09
Nodes (36): config(), echo(), long_text(), paragraph(), test_count_is_bounded_by_the_deadline(), test_engine_failure_logs_type_and_status_once(), reply(), test_engine_transport_failure_logs_type_without_status() (+28 more)

### Community 49 - "release_version.py"
Cohesion: 0.17
Nodes (18): _line(), main(), render(), _check_semver(), Commit, _git(), last_tag(), _lock_versions() (+10 more)

### Community 50 - "test_piece_runner.py"
Cohesion: 0.06
Nodes (33): ends_open(), _config(), _echo(), _long_piece(), _replies(), _system(), test_copied_open_end_is_marked_with_the_source(), test_deadline_fills_the_piece() (+25 more)

### Community 51 - "fixtures.ts"
Cohesion: 0.11
Nodes (32): answerOf(), API_PATHS, boxOf(), Fixtures, groupSizeOf(), inText(), isPhone(), openPanel() (+24 more)

### Community 52 - "test_config_copy_style.py"
Cohesion: 0.11
Nodes (8): clean_ltbridge_env(), test_export_env_round_trips_through_from_env(), test_the_banner_shows_the_setting(), test_the_default_is_off_and_the_field_is_the_last_one(), test_the_flags_override_the_variable(), test_the_start_gives_the_flag_to_the_server(), __init__(), test_the_variable_follows_the_rules_of_the_html_switches()

### Community 53 - "test_html_tree.py"
Cohesion: 0.06
Nodes (19): _assert_covers(), _reference_raw_close(), _soup(), test_parse_returns_none_for_malformed(), test_quote_not_after_equals_is_ordinary_character(), test_quoted_value_after_equals_hides_gt(), test_raw_bounds_are_none_for_every_token_that_is_not_a_raw_element(), test_raw_bounds_pass_a_closer_whose_tag_meets_a_lt_before_its_gt() (+11 more)

### Community 54 - "test_malformed_source.py"
Cohesion: 0.08
Nodes (18): _attacks(), _marker_cases(), _mend(), _non_bare_cases(), _sample_answers(), _stray_before_start_cases(), test_answer_that_copies_the_malformed_source_passes(), test_gated_attack_v040_results_are_recorded() (+10 more)

### Community 55 - "test_engine_info.py"
Cohesion: 0.05
Nodes (43): HelperCallError, TokenCount, _is_pool_timeout(), Clock, make(), settle(), StubLLM, test_cancelled_waiter_does_not_cancel_shared_read() (+35 more)

### Community 56 - "Panel.tsx"
Cohesion: 0.06
Nodes (85): onPiece(), isFinishedInPieces(), isHalted(), cachedSum(), cacheOf(), CostFigure, costOf(), Figures (+77 more)

### Community 57 - "run_html"
Cohesion: 0.10
Nodes (15): test_a_script_piece_gets_an_answer_cap_of_one_and_a_half_times_its_count(), test_a_script_with_no_string_that_can_be_taken_is_not_sent(), test_scripts_are_not_sent_with_script_texts_off(), cfg(), run_html(), script_page(), script_reply(), reply() (+7 more)

### Community 58 - "wl"
Cohesion: 0.15
Nodes (25): g(), N(), q(), qu(), d(), t(), v(), wl() (+17 more)

### Community 59 - "test_added_tags.py"
Cohesion: 0.09
Nodes (20): drop_added_tags(), _without_marks(), _answer(), _Browser, test_a_block_tag_between_two_words_leaves_one_line_break(), test_a_bracket_outside_a_tag_is_refused_by_its_own_rule(), test_a_list_made_of_a_text_that_lost_its_brackets_becomes_lines(), test_a_long_run_of_white_space_in_a_tag_takes_linear_time() (+12 more)

### Community 60 - "package.json"
Cohesion: 0.06
Nodes (42): devDependencies, @axe-core/playwright@4.14.1, @biomejs/biome@2.6.10, @fontsource-variable/golos-text@5.3.1, @fontsource-variable/literata@5.3.1, @playwright/test@1.65.2, tailwindcss@4.3.5, @tailwindcss/vite@4.3.5 (+34 more)

### Community 61 - "c"
Cohesion: 0.15
Nodes (28): A(), c(), D(), Di(), E(), f(), In(), d() (+20 more)

### Community 62 - "runner.ts"
Cohesion: 0.11
Nodes (24): comparable(), isRepeated(), isSentence(), judge(), showsLetters(), visible(), boxPlace(), BREAKS (+16 more)

### Community 63 - "check_structure"
Cohesion: 0.07
Nodes (17): check_structure(), test_and_or_from_ascii_to_cyrillic_keeps_the_marker_count(), test_and_or_from_cyrillic_to_ascii_fails_the_stray_rule(), test_answer_adding_an_unclosed_comment_fails_tags(), test_back_to_top_entity_answered_with_a_less_than_the_stray_rule_decides(), test_stray_markup_is_not_checked_without_markup_rules(), test_swallow_markers_decide_where_nothing_else_fires(), test_title_end_tag_with_a_trailing_underscore_is_stopped_by_the_marker_rule() (+9 more)

### Community 64 - "real.spec.ts"
Cohesion: 0.17
Nodes (6): longText(), FILES, LONG, Mode, PARAGRAPHS, text40k()

### Community 65 - "test_html_texts_runner.py"
Cohesion: 0.15
Nodes (16): test_the_optional_phase_ends_at_its_own_limit_and_keeps_the_answers_it_has(), reply(), attr(), batch_indexes(), batch_of(), batch_values(), gallery_alts(), gallery_page() (+8 more)

### Community 66 - "test_cost_headers_core.py"
Cohesion: 0.12
Nodes (15): cost_headers(), _whole(), The worker's Gate, _document_block(), examples_digest(), test_builder_config_needs_a_date_of_a_valid_form(), test_builder_full_set_with_a_configured_price(), test_builder_full_set_with_the_price_of_the_engine() (+7 more)

### Community 68 - "test_llm_client_complete.py"
Cohesion: 0.16
Nodes (22): _CapturingClient, _GetOnlyClient, _llm(), _PostOnlyClient, test_complete_errors_match_translate(), test_complete_missing_finish_and_usage_are_none(), test_complete_reports_a_stripped_reasoning_block(), test_complete_returns_finish_reason_and_usage() (+14 more)

### Community 69 - "test_fence.py"
Cohesion: 0.13
Nodes (27): drop_fence(), has_fence(), test_a_closing_fence_alone_leaves_the_start_of_the_answer(), test_a_closing_fence_directly_after_the_text_goes(), test_a_closing_fence_on_the_last_line_goes(), test_a_digit_is_enough(), test_a_fence_joined_to_a_backtick_of_the_text_stays(), test_a_label_after_the_block_must_go_first() (+19 more)

### Community 70 - "script_text.py"
Cohesion: 0.06
Nodes (28): _answer_ok(), _comments(), frame(), _frame(), _is_key(), _next_token(), _pair(), frame_of() (+20 more)

### Community 71 - "test_piece_route.py"
Cohesion: 0.10
Nodes (15): _answers(), _config(), _long_text(), _post(), test_fallback_echo_of_a_piece_is_not_polished(), test_forms_cannot_ask(), send(), test_identity_piece_is_not_polished() (+7 more)

### Community 72 - "runner.py"
Cohesion: 0.04
Nodes (36): _visible(), has_tags(), strip_markup(), unescape(), _build_languages(), detect_language(), DetectionResult, get_language_by_code() (+28 more)

### Community 73 - "with"
Cohesion: 0.07
Nodes (34): runs-on, steps, timeout-minutes, jobs, build, page-browser, verify, name (+26 more)

### Community 75 - "re"
Cohesion: 0.13
Nodes (22): _char_class(), render_banner(), _free_port(), _make_config(), test_installed_versions_are_the_pyproject_versions(), test_missing_llm_model_pre_resolve_failure_exits_1(), test_render_banner_contains_ascii_art_and_subtitle(), test_render_banner_explicit_model_has_no_resolved_suffix() (+14 more)

### Community 76 - "whatlang.py"
Cohesion: 0.09
Nodes (19): _alphabet_raw_detect(), _alphabet_tables(), _as_i32(), _calc_alphabet_weight(), _calculate_confidence(), _calculate_distance(), _case_ignorable(), _cased() (+11 more)

### Community 77 - "check_graph.py"
Cohesion: 0.18
Nodes (22): accepted_commits(), _git(), main(), _path(), problems(), _commit(), _git(), _graph() (+14 more)

### Community 78 - "test_build_page.py"
Cohesion: 0.12
Nodes (16): _FakeDocker, _files(), static(), test_differences_names_old_hashed_files(), test_differences_of_equal_folders_is_empty(), test_differences_with_no_committed_folder(), test_main_builds_and_replaces_the_static_folder(), test_main_check_names_the_differences_and_changes_nothing() (+8 more)

### Community 79 - "test_join_runner.py"
Cohesion: 0.12
Nodes (22): answers(), chinese(), config(), cut_engine(), english(), test_a_copied_tag_with_a_text_attribute_gets_no_space(), test_a_filled_part_follows_the_rule_on_one_side_only(), test_a_line_break_between_two_units_stays_alone() (+14 more)

### Community 80 - "smoke_wheels.py"
Cohesion: 0.11
Nodes (17): _Answer, _clean_environment(), _free_port(), _get(), page_problems(), _run(), _server_program(), smoke() (+9 more)

### Community 81 - "test_split_routes.py"
Cohesion: 0.13
Nodes (18): _config(), _cutting_engine(), _long_text(), _slow(), _status_400(), test_create_app_registers_translate_metrics_only_when_on(), test_deadline_with_no_unit_passed_serves_q_marked_llm_timeout(), test_disconnect_after_commit_cancels_every_engine_call() (+10 more)

### Community 82 - "test_stats_headers_core.py"
Cohesion: 0.16
Nodes (13): stats_headers(), examples_digest(), _number(), test_builder_full_set(), test_builder_minimum(), test_builder_omits_a_bool_count(), test_builder_omits_a_cache_word_it_does_not_know(), test_builder_omits_a_negative_time() (+5 more)

### Community 83 - "test_observer.py"
Cohesion: 0.14
Nodes (16): RaisingObserver, RecordingObserver, _split_records(), _stats(), test_prometheus_observer_counts(), test_prometheus_observer_prefix(), test_publish_calls_observer_once(), test_publish_logs_dash_for_no_failed_checks() (+8 more)

### Community 84 - "lo"
Cohesion: 0.25
Nodes (24): co(), eo(), Fi(), ii(), ji(), ki(), Li(), lo() (+16 more)

### Community 85 - "test_split_limits.py"
Cohesion: 0.12
Nodes (27): config(), hang_unless(), reply(), long_text(), paragraph(), Recorder, run_with(), test_call_limit_stops_new_calls_and_64th_finishes() (+19 more)

### Community 86 - "Config"
Cohesion: 0.10
Nodes (17): Config, _build_rows(), _fmt_num(), _git(), _git_summary(), _model_row(), _pkg_version(), _render_section() (+9 more)

### Community 87 - "test_html_texts_fix_wave.py"
Cohesion: 0.12
Nodes (12): run_small(), test_a_batch_answer_cut_at_the_output_limit_keeps_its_source(), test_a_request_text_that_holds_the_think_end_tag_is_never_sent(), reply(), test_a_text_attribute_is_sent_as_a_browser_reads_it_and_written_back_the_same(), identity(), test_a_value_with_a_tab_is_not_sent_and_the_other_values_of_its_batch_are(), test_each_attribute_gets_its_own_translation_from_an_honest_numbered_answer() (+4 more)

### Community 88 - "join.test.ts"
Cohesion: 0.05
Nodes (38): result(), done(), openIdbBackend(), wait(), createHistory(), keep(), prune(), save() (+30 more)

### Community 89 - "test_streaming_cancel.py"
Cohesion: 0.10
Nodes (10): _config(), _post_translate(), _SlowFailingUpstream, test_fallback_reason_classifies_exc_and_its_cause(), test_slow_failure_logs_exactly_one_warning_without_request_text(), test_slow_remote_502_flag_on_marks_llm_error(), test_slow_timeout_flag_off_chunk_is_byte_identical_to_v014(), test_slow_timeout_flag_on_auto_source_keeps_key_order() (+2 more)

### Community 90 - "prices.py"
Cohesion: 0.08
Nodes (22): valid_currency(), Band, _band(), Cost, cost_arguments(), is_calendar_date(), _is_int(), is_rate() (+14 more)

### Community 91 - "test_text_scripts.py"
Cohesion: 0.12
Nodes (20): is_no_space(), text_amount(), text_size(), _codes(), test_combining_marks_count(), test_digits_and_numbers_count(), test_generated_file_names_its_version_and_has_only_ascii_text(), test_generated_ranges_agree_with_each_other_and_with_python() (+12 more)

### Community 92 - "test_plan.py"
Cohesion: 0.06
Nodes (44): build_plan(), cut(), too_long(), _kept_texts(), _pieces(), Sizing, utf16_len(), _whole() (+36 more)

### Community 93 - "Prompt"
Cohesion: 0.10
Nodes (11): _count(), _ends_with_colon(), _has_more_separators(), _is_full(), _is_label(), _is_translation(), _kind_of_end(), _last_line_stands_apart() (+3 more)

### Community 94 - "controller.test.ts"
Cohesion: 0.09
Nodes (33): AppState, Deps, App, bodies(), Drop, Fake, FILLER, finished() (+25 more)

### Community 95 - "publish"
Cohesion: 0.07
Nodes (29): uses, concurrency, cancel-in-progress, group, GH_REPO, GH_TOKEN, jobs, checks (+21 more)

### Community 96 - "test_publish_release.py"
Cohesion: 0.21
Nodes (17): _asset(), _bad_assets(), FakeGh, _files(), _release_dir(), test_a_rehearsal_stays_a_draft(), test_a_release_that_is_not_a_draft_after_create_is_not_edited(), test_a_release_that_is_still_a_draft_after_the_edit_is_an_error() (+9 more)

### Community 97 - "test_text_cut.py"
Cohesion: 0.05
Nodes (83): has_letters(), is_one_sentence(), repair_text(), _bad_boundary(), _best_ms(), _brute_best(), _brute_free_best(), _brute_heading_best() (+75 more)

### Community 98 - "argparse"
Cohesion: 0.18
Nodes (13): _folder_files(), main(), _metadata_version(), package_version(), page_in_wheel(), _page_problems(), _sha256(), _sum_targets() (+5 more)

### Community 99 - "MockBehavior"
Cohesion: 0.13
Nodes (10): MockControl, MockBehavior, _payload(), test_fast_path_stays_buffered(), test_late_but_fast_failure_stays_buffered(), test_slow_failure_auto_source_keeps_detected_language(), test_slow_failure_returns_200_original_text(), test_slow_resolution_inside_first_heartbeat() (+2 more)

### Community 100 - "LLMClient"
Cohesion: 0.04
Nodes (27): Price, PriceTable, _bounded_timeout(), cap(), Completion, _count(), _detail(), _is_valid_completion_shape() (+19 more)

### Community 101 - "test_join.py"
Cohesion: 0.10
Nodes (10): _last_char(), space_between(), _stands_without_space(), with_spaces(), test_each_shared_example(), test_only_the_characters_at_the_border_decide(), test_property_the_parts_change_only_by_one_space_at_their_end(), test_with_spaces_adds_nothing_beside_another_object_than_a_part() (+2 more)

### Community 102 - "_dump_script"
Cohesion: 0.25
Nodes (3): _dump_script(), test_the_dump_script_refuses_a_package_version_other_than_0_2_1(), test_the_dump_script_refuses_to_write_over_an_existing_file_without_force()

### Community 103 - "test_html_attrs.py"
Cohesion: 0.05
Nodes (35): Attr, attr_value(), _charref(), _keyword(), protected_attrs(), start_tags(), tag_attrs(), emit() (+27 more)

### Community 104 - "math"
Cohesion: 0.10
Nodes (15): budget(), fits_by_bytes(), length_retry_cap(), piece_chars(), prompt_share(), unit_cap(), output_cap(), size_plan() (+7 more)

### Community 105 - "ip"
Cohesion: 0.17
Nodes (20): cn(), constructor(), ep(), ip(), jn(), ln(), t(), mn() (+12 more)

### Community 106 - "source.spec.ts"
Cohesion: 0.09
Nodes (16): choose(), buttonOf(), choose(), choose(), caretOf(), choose(), clearOf(), copyOf() (+8 more)

### Community 107 - "notices.mjs"
Cohesion: 0.10
Nodes (21): folderOf(), head, LICENCE_FILES, licenceOf(), OUT, readJson(), ROOTS, RULE (+13 more)

### Community 108 - "CostTally"
Cohesion: 0.18
Nodes (9): CostTally, flat(), test_case_cached_needed(), test_case_free_price(), test_case_no_price(), test_case_one_answer_without_usage(), test_case_round_one_time(), test_case_two_currencies() (+1 more)

### Community 109 - "Cost headers (cost protocol version 1)"
Cohesion: 0.10
Nodes (21): A remote engine with a configured price, A vLLM engine with the price of the engine, Compatibility, Computation cases, Configuration, Cost headers (cost protocol version 1), Decisions and rulings, GET /bridge/info (+13 more)

### Community 110 - "test_formatting.py"
Cohesion: 0.20
Nodes (8): _answers(), _body(), _config(), test_the_answer_stays_as_the_engine_wrote_it(), test_the_echo_of_the_text_is_the_stripped_text(), test_the_join_check_reads_the_text_as_served(), test_the_route_reads_the_switch(), test_the_two_forms_agree_on_an_empty_side()

### Community 111 - "test_streaming_stats_granian.py"
Cohesion: 0.14
Nodes (9): _free_port(), _log_tail(), _read_all(), server(), _Server, _start(), _stop_process(), test_a_cancelled_receive_does_not_lose_the_disconnect() (+1 more)

### Community 112 - "test_an_exception_in_one_batch_task_keeps_only_that_batch_and_cancels_nothing"
Cohesion: 0.16
Nodes (10): _Boom, _raise(), test_an_exception_in_a_script_task_keeps_only_that_script_and_cancels_nothing(), breaks_the_script(), test_an_exception_in_one_batch_task_keeps_only_that_batch_and_cancels_nothing(), breaks_the_second_batch(), test_an_exception_in_the_attribute_path_keeps_the_source_and_serves_the_request(), test_an_exception_in_the_script_merge_keeps_the_source_body() (+2 more)

### Community 113 - "table"
Cohesion: 0.15
Nodes (11): _band(), table(), test_a_bad_band_refuses_the_table(), test_a_bad_price_field_refuses_the_table(), test_a_bad_top_level_refuses_the_table(), test_a_key_that_is_twice_in_an_object_refuses_the_table(), test_a_missing_price_field_refuses_the_table(), test_a_refused_value_logs_one_warning_with_the_place_and_no_value() (+3 more)

### Community 114 - "wrapper_page"
Cohesion: 0.12
Nodes (11): test_a_template_value_in_a_text_attribute_is_never_sent(), test_no_optional_request_when_the_join_of_the_visible_text_fails(), test_attribute_answer_with_markup_keeps_the_source_of_the_batch(), reply(), test_attribute_answer_with_quotes_is_escaped_and_the_result_is_valid(), reply(), test_deadline_in_the_optional_phase_gives_no_llm_timeout(), reply() (+3 more)

### Community 115 - "test_split_requests_golden.py"
Cohesion: 0.06
Nodes (9): Plan, PlanPlace, PlanQueue, _is_plain_text_request(), _load(), _output_limit(), test_the_fixture_holds_the_recorded_bytes_of_v0_2_1(), test_visible_text_requests_are_the_requests_of_v0_2_1() (+1 more)

### Community 116 - "engine_price"
Cohesion: 0.16
Nodes (8): engine_price(), _nano(), plain(), Rates, test_an_engine_object_without_currency_is_usd(), test_other_members_with_zero_are_usable(), test_plain_has_no_exponent_and_no_trailing_zeros(), test_the_engine_object_of_the_document()

### Community 117 - "os"
Cohesion: 0.14
Nodes (5): clean_ltbridge_env(), test_export_env_round_trips_through_from_env(), test_the_default_is_on(), test_the_flags_override_the_variable(), test_the_off_words_read_as_off()

### Community 118 - "test_main_passes_the_flag"
Cohesion: 0.13
Nodes (8): clean_ltbridge_env(), test_bad_env_value_gives_default_and_one_warning(), test_cli_flag(), test_default(), test_env_values(), test_export_round_trip(), test_main_passes_the_flag(), test_negative_gives_default_and_one_warning()

### Community 119 - "publish_release.py"
Cohesion: 0.20
Nodes (11): _asset_problems(), _json(), local_files(), main(), publish(), _read(), ReleaseError, run_gh() (+3 more)

### Community 120 - "test_cost_headers_routes.py"
Cohesion: 0.08
Nodes (35): FakeEngine, _ask(), _config(), family(), _info(), _long_text(), _PricingSeq, _run_cut() (+27 more)

### Community 121 - "sys"
Cohesion: 0.16
Nodes (6): split_number(), _export_env(), main(), _resolve_model_or_exit(), test_export_env_resolved_model_fills_empty_model(), test_export_env_round_trips_through_from_env()

### Community 122 - "test_html_texts_time.py"
Cohesion: 0.16
Nodes (10): _attr_tags(), _count_passes(), _document(), _request_passes(), _short_page(), test_a_text_of_twice_the_length_makes_the_same_number_of_tokenizer_passes(), test_fix_scripts_tokenizes_the_source_and_the_answer_one_time_each(), test_one_short_html_request_makes_a_fixed_number_of_tokenizer_passes() (+2 more)

### Community 123 - "changelog.py"
Cohesion: 0.21
Nodes (5): add(), _join(), _read(), show(), _split()

### Community 124 - "test_release_version.py"
Cohesion: 0.27
Nodes (9): _copy_tree(), _git(), test_last_tag_ignores_a_rehearsal_tag(), test_next_version(), test_parse_commit(), test_problems_names_each_difference(), test_set_version_changes_one_line_in_each_file(), test_this_repository_has_one_version() (+1 more)

### Community 125 - "origin.spec.ts"
Cohesion: 0.25
Nodes (7): bannerOf(), TEXT, FILE, WORDS, DOUBLE_CLICK_MS, JUST_ENDED_MS, SOURCE_CLICK_MS

### Community 126 - "split_request_corpus.py"
Cohesion: 0.20
Nodes (15): _gen_block(), _gen_inline(), _gen_markup(), _gen_sentence(), _generated(), _long_lone_images(), _long_malformed(), _long_script_js() (+7 more)

### Community 127 - "LTBridge"
Cohesion: 0.10
Nodes (20): API, Auto-detect Source Language, Backend compatibility, Benchmarks, CLI Options, Cost headers, Development, HTML texts (+12 more)

### Community 128 - "test_llm_client_cost.py"
Cohesion: 0.20
Nodes (8): _counts(), _Engine, _llm(), test_a_row_without_a_string_id_is_no_row_of_the_model(), test_no_prompt_count_gives_no_cached_count(), test_read_model_info_takes_the_pricing_of_the_own_row_only(), test_the_cached_count(), test_the_reasoning_count()

### Community 129 - "pathlib"
Cohesion: 0.05
Nodes (19): chat_answer(), Handler, main(), prompt_text(), Server, State, _build(), differences() (+11 more)

### Community 130 - "files.spec.ts"
Cohesion: 0.13
Nodes (10): cardOf(), CRLF, encodingOf(), HTML, PAGE, questionOf(), Saves, toastOf() (+2 more)

### Community 131 - "compilerOptions"
Cohesion: 0.11
Nodes (18): compilerOptions, jsx, lib, module, moduleDetection, moduleResolution, noEmit, noFallthroughCasesInSwitch (+10 more)

### Community 132 - "random"
Cohesion: 0.25
Nodes (6): _removed_only_the_wrapper(), test_property_a_wrapped_text_comes_back(), test_property_only_the_wrapper_is_removed_and_every_other_character_stays(), _slow_amount(), test_text_amount_equals_the_slow_rule_on_random_mixed_text(), test_the_ascii_path_equals_the_slow_rule()

### Community 133 - "test_workflows.py"
Cohesion: 0.23
Nodes (15): _load(), _steps(), test_build_release_script_and_package_manager(), test_checks_has_the_three_jobs(), test_each_action_is_pinned_by_commit(), test_no_cache_no_secrets_no_kept_credentials(), test_no_expression_in_a_shell_line(), test_node_is_the_version_of_the_container() (+7 more)

### Community 134 - "test_no_language_code.py"
Cohesion: 0.18
Nodes (10): _files(), _foreign_letters(), _language_literals(), _strings(), test_no_letter_outside_ascii(), test_no_list_of_languages(), test_the_letter_guard_allows_marks_and_escapes(), test_the_letter_guard_sees_each_place() (+2 more)

### Community 135 - "test_prices.py"
Cohesion: 0.21
Nodes (10): at(), one_cost(), price(), test_case_band_start_and_band_end(), test_case_half_up(), test_case_no_band_date(), test_case_weekend_has_the_base_rates(), test_the_band_reads_the_start_in_utc() (+2 more)

### Community 136 - "post_app"
Cohesion: 0.22
Nodes (4): post_app(), test_model_is_read_for_each_request(), test_not_asked_with_the_split_off_calls_translate_as_v0_3_0(), translate()

### Community 138 - "Changelog"
Cohesion: 0.08
Nodes (24): 0.4.1 - 2026-12-11, 0.5.0 - 2026-12-18, 0.5.1 - 2026-12-19, 0.6.0 - 2026-12-19, 0.6.1 - 2026-12-21, 0.6.2 - 2026-12-23, 0.6.3 - 2026-12-23, 0.7.0 - 2026-12-25 (+16 more)

### Community 139 - "test_config_prices.py"
Cohesion: 0.15
Nodes (6): clean_ltbridge_env(), test_cli_flag_wins_over_the_variable(), test_default_is_empty(), test_env_value(), test_export_round_trip(), test_main_passes_the_flag()

### Community 140 - "call_cost"
Cohesion: 0.18
Nodes (4): call_cost(), test_a_huge_count_is_not_exact_and_gives_no_cost(), test_case_cached_too_large_is_not_known(), test_no_float_reaches_the_cost()

### Community 141 - "app.py"
Cohesion: 0.03
Nodes (48): PrometheusTranslateObserver, publish(), _render_checks(), TranslateObserver, TranslateStats, run_translation(), RunResult, app_factory() (+40 more)

### Community 142 - "copy"
Cohesion: 0.14
Nodes (15): split_opaque(), copy(), edge_split(), render_answer(), unit(), _copy_letterless_lines(), test_split_opaque(), test_edge_split_core_without_letters_is_copied() (+7 more)

### Community 143 - "server/__init__.py"
Cohesion: 0.28
Nodes (4): _event(), route(), recording_receive(), work()

### Community 144 - "test_attribute_answer_that_breaks_the_join_is_taken_back"
Cohesion: 0.33
Nodes (3): test_attribute_answer_that_breaks_the_join_is_taken_back(), broken(), test_script_answer_that_breaks_the_join_is_taken_back()

### Community 145 - "test_llm_client_reasoning.py"
Cohesion: 0.18
Nodes (10): _CapturingClient, _client(), test_build_llm_client_forwards_reasoning_effort_from_config(), test_content_without_reasoning_is_returned_unchanged(), test_leading_think_block_is_stripped(), test_leading_whitespace_before_think_block_is_tolerated(), test_orphan_closing_tag_strips_everything_before_it(), test_reasoning_effort_omitted_by_default() (+2 more)

### Community 146 - "test_release_files.py"
Cohesion: 0.33
Nodes (12): _static(), test_a_wheel_of_another_version_is_a_problem(), test_a_wheel_with_an_older_page_is_a_problem(), test_a_wheel_without_the_page_is_a_problem(), test_command_line_check_and_sums(), test_good_wheels_have_no_problem(), test_page_in_wheel(), test_sums_problems_without_a_sums_file() (+4 more)

### Community 148 - "test_release_command.py"
Cohesion: 0.24
Nodes (11): _as_local(), _section(), _tag_only_lines(), test_changelog_show_comes_after_the_hand_edit(), test_each_kind_of_e2e_skip_is_named_in_the_command(), test_each_tag_only_check_runs_before_the_tag(), test_master_is_pushed_before_the_tag(), test_pnpm_e2e_does_not_run_e2e_real() (+3 more)

### Community 150 - "ci.yml"
Cohesion: 0.14
Nodes (13): uses, concurrency, cancel-in-progress, group, jobs, checks, name, on (+5 more)

### Community 151 - "pathlib"
Cohesion: 0.27
Nodes (6): _load(), _post(), stub(), test_a_body_that_is_not_an_object_gets_400(), test_a_delay_that_is_no_finite_number_gets_400(), test_a_good_change_of_mode_is_kept()

### Community 153 - "test_whatlang_port.py"
Cohesion: 0.15
Nodes (6): test_detect_language_keeps_the_libretranslate_shape(), test_detect_without_an_allowlist_sees_unsupported_languages(), test_every_sorted_slice_stays_within_the_stable_sort_bound(), test_latin_and_cyrillic_range_tables_overlap(), test_lowercase_follows_the_pinned_rust_table(), test_lowercase_implements_the_final_sigma_rule()

### Community 154 - "Request statistics in response headers (protocol version 1)"
Cohesion: 0.15
Nodes (9): Exact values, Headers added by a Medusa manager, Request, Request statistics in response headers (protocol version 1), Response, Rules, Speed, The 360-second limit (+1 more)

### Community 155 - "Per-round tables"
Cohesion: 0.15
Nodes (13): Analysis, C=16 — 5 rounds x 3000 requests/arm/round, C=1 — 3 rounds x 2000 requests/arm/round, C=2 — 3 rounds x 2000 requests/arm/round, C=32 — 5 rounds x 3000 requests/arm/round, C=4 — 3 rounds x 2000 requests/arm/round, C=64 — 5 rounds x 3000 requests/arm/round, C=8 — 5 rounds x 2000 requests/arm/round (+5 more)

### Community 156 - "fixtures.ts"
Cohesion: 0.13
Nodes (10): Fake, install(), platesIn(), test, watch(), SENTENCES, Slow, keyOf() (+2 more)

### Community 157 - "release.md"
Cohesion: 0.18
Nodes (10): 1. Guard, 2. Tests, 3. The page, 4. The version, 5. The graph, 6. The release commit and the tag, 7. The push, 8. The approval (+2 more)

### Community 158 - "Bridge API: plan, piece and info"
Cohesion: 0.18
Nodes (10): Bridge API: plan, piece and info, Errors, GET /bridge/info, How a client joins the pieces, Known differences from one request, Modes, Pieces, POST /translate_plan (+2 more)

### Community 159 - "mock_upstream.py"
Cohesion: 0.47
Nodes (5): create_mock_app(), app(), read_body(), send_json(), _main()

### Community 160 - "test_metrics_endpoint.py"
Cohesion: 0.33
Nodes (6): _client(), _counter_value(), test_metrics_endpoint_present(), test_translate_is_counted_exactly_once(), test_unknown_path_404_is_counted_with_bounded_sentinel_label(), test_wrong_method_405_is_counted_with_bounded_sentinel_label()

### Community 162 - "test_static_cache.py"
Cohesion: 0.20
Nodes (7): test_404_and_405_have_no_cache_control(), test_alias_form_gets_the_same_header(), test_index_is_no_cache(), test_other_files_have_no_cache_control(), test_real_package_index(), test_ui_files_are_immutable(), test_woff2_type()

### Community 163 - "biome.json"
Cohesion: 0.20
Nodes (9): css, parser, files, includes, formatter, indentStyle, lineWidth, tailwindDirectives (+1 more)

### Community 164 - "states.spec.ts"
Cohesion: 0.14
Nodes (16): runFile(), goOf(), open(), openPage(), paste(), run(), clickGo(), runLong() (+8 more)

### Community 165 - "frame.spec.ts"
Cohesion: 0.22
Nodes (5): TEST_ERROR, expectOneLine(), paneOf(), resultLinesOf(), toolsOf()

### Community 166 - "Real-vLLM benchmark — dedicated engine box (2026-08-15, authoritative)"
Cohesion: 0.25
Nodes (8): Comparison against the local-3090 (contended) run — the headline question, Median summary per C (authoritative numbers), Per-cell results (both rounds), Real-vLLM benchmark — dedicated engine box (2026-08-15, authoritative), Round 1 (rust-first per cell-pair), Round 2 (py-first per cell-pair; C=16 is the post-re-run value — see above), Token-volume fairness, What changed vs. the local-3090 run — and what didn't

### Community 167 - "@playwright/test"
Cohesion: 0.29
Nodes (5): desktop, looks, phone, PORT, @playwright/test

### Community 169 - "test_errors_split.py"
Cohesion: 0.32
Nodes (3): test_is_request_fault_by_upstream_status(), test_is_request_fault_false_for_engine_failures(), test_other_errors_carry_no_upstream_status()

### Community 171 - "valid_pair"
Cohesion: 0.33
Nodes (4): valid_pair(), test_each_fail_example_is_not_valid(), test_each_pass_example_is_valid(), test_valid_pair_is_total_for_a_value_that_is_not_a_str()

### Community 172 - "notices.test.ts"
Cohesion: 0.32
Nodes (6): all, LOCK, NOTICES, runtimePackages(), unquote(), withoutPeers()

### Community 173 - "tsconfig.node.json"
Cohesion: 0.29
Nodes (6): compilerOptions, types, exclude, extends, include, ./tsconfig.json

### Community 175 - "Response"
Cohesion: 0.50
Nodes (4): Exact values, Response, Rules, The builder

### Community 176 - "stats_headers.py"
Cohesion: 0.15
Nodes (7): asked(), model_value(), _number(), whole_ms(), test_asked_only_for_the_exact_one(), test_model_value_replaces_cuts_and_omits(), test_whole_ms_floors_and_never_goes_negative()

### Community 178 - "test_builder_omits_a_bad_token_count"
Cohesion: 0.14
Nodes (8): valid_date(), valid_pair(), test_builder_omits_a_bad_token_count(), test_builder_omits_the_whole_group_for_one_bad_value(), test_each_fail_example_is_not_valid(), test_each_pass_example_is_valid(), test_each_set_kept_part_has_only_valid_family_pairs(), test_valid_pair_refuses_values_that_are_not_strings()

### Community 180 - "Reply"
Cohesion: 0.03
Nodes (91): count_lines(), fake_translate(), Reply, test_a_dropped_last_line_after_two_paragraphs_is_copied(), reply(), reply(), reply(), reply() (+83 more)

### Community 182 - "LTBridge"
Cohesion: 0.40
Nodes (4): Ask the graph first, LTBridge, Rules of the owner, Tests

### Community 185 - "checks.py"
Cohesion: 0.12
Nodes (10): count_paragraphs(), _has_alnum(), hidden_at_join(), _mended_attrs_fail(), _mended_tags_fail(), _new_attributes_fail(), _normalise(), holds_no_added_tag_container() (+2 more)

### Community 189 - "round_cost"
Cohesion: 0.40
Nodes (3): round_cost(), test_case_too_large(), test_half_up_two_point_five()

## Knowledge Gaps
- **9 isolated node(s):** `ltbridge`, `ltbridge-frontend`, `./tsconfig.json`, `#char-count / #char-limit counter`, `#detected-lang indicator` (+4 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 2053 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **23 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `FakeEngine` connect `test_cost_headers_routes.py` to `json`, `post_app`, `typing`, `app.py`, `Segment`, `test_split_runner.py`, `run`, `test_plan_route.py`, `post_translate`, `test_added_tags_runner.py`, `typing`, `test_split_runner_fixes.py`, `test_piece_runner.py`, `Reply`, `test_malformed_source.py`, `run_html`, `test_html_texts_runner.py`, `._chat`, `test_piece_route.py`, `runner.py`, `test_join_runner.py`, `test_split_routes.py`, `test_split_limits.py`, `test_html_texts_fix_wave.py`, `test_plan.py`, `test_formatting.py`, `test_html_texts_time.py`, `split_request_corpus.py`?**
  _High betweenness centrality (0.026) - this node is a cross-community bridge._
- **Are the 21 inferred relationships involving `Reply` (e.g. with `test_a_line_that_a_tagged_answer_dropped_is_not_lost()` and `test_a_numbered_list_with_refused_tags_costs_no_more_calls()`) actually correct?**
  _`Reply` has 21 INFERRED edges - model-reasoned connections that need verification._
- **What connects `ltbridge`, `ltbridge-frontend`, `./tsconfig.json` to the rest of the system?**
  _9 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `fire_both` be split into smaller, more focused modules?**
  _Cohesion score 0.08907103825136611 - nodes in this community are weakly interconnected._
- **Why does `Config` connect `Config` to `routes.py`, `json`, `.from_env`, `test_static_files.py`, `Changelog`, `test_config_prices.py`, `Real-vLLM Bench`, `typing`, `app.py`, `test_llm_client_reasoning.py`, `Segment`, `test_split_runner.py`, `run`, `test_plan_route.py`, `test_metrics_endpoint.py`, `test_static_cache.py`, `post_translate`, `typing`, `test_split_runner_fixes.py`, `test_piece_runner.py`, `test_config_copy_style.py`, `Reply`, `test_engine_info.py`, `run_html`, `test_piece_route.py`, `runner.py`, `re`, `test_join_runner.py`, `test_split_routes.py`, `test_split_limits.py`, `test_html_texts_fix_wave.py`, `test_streaming_cancel.py`, `test_plan.py`, `math`, `test_formatting.py`, `os`, `test_main_passes_the_flag`, `test_cost_headers_routes.py`, `sys`, `test_html_texts_time.py`?**
  _High betweenness centrality (0.022) - this node is a cross-community bridge._
- **Are the 51 inferred relationships involving `FakeEngine` (e.g. with `test_a_line_that_a_tagged_answer_dropped_is_not_lost()` and `test_a_numbered_list_with_refused_tags_costs_no_more_calls()`) actually correct?**
  _`FakeEngine` has 51 INFERRED edges - model-reasoned connections that need verification._
- **Should `routes.py` be split into smaller, more focused modules?**
  _Cohesion score 0.04528804528804529 - nodes in this community are weakly interconnected._