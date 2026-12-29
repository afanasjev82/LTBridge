# Graph Report - LTBridge  (2026-12-29)

## Corpus Check
- 274 files · ~381,786 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 23 file(s) not represented in the graph (top: .woff2 11, (none) 3, .ico 2)

## Summary
- 6386 nodes · 17602 edges · 213 communities (183 shown, 30 thin omitted)
- Extraction: 92% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 1438 edges (avg confidence: 0.89)
- Token cost: 367,399 input · 0 output

## Graph Freshness
- Built from commit: `5f9c1a9f`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- fire_both
- _parse_translate_payload
- json
- Mock Bench & Prompt
- app.py
- .from_env
- .tokenize
- api.ts
- index-kznKcgTc.js
- test_static_files.py
- Real-vLLM Bench
- Whatlang Data Generator
- conftest.py
- respond_with_stats
- test_boundary.py
- Task 13 — B1 wrapper-overhead / B2 e2e sanity benchmark report
- API Endpoints & UI
- Concurrency Sweep Bench
- subprocess
- i
- Real-vLLM benchmark — Rust-free tree (2026-08-15)
- page.ts
- Segment
- runner.py
- controller.ts
- fallback_reason
- html_tree.py
- _app
- text_cut.py
- t
- pytest
- Mr
- test_optional.py
- Package Metadata
- s
- FakeEngine
- test_html_cut.py
- check_structure
- U
- html_cut.py
- test_prompt.py
- CheckRules
- rl
- main.tsx
- hl
- test_added_tags_runner.py
- test_script_text.py
- typing
- test_split_runner_fixes.py
- release_version.py
- test_piece_runner.py
- fixtures.ts
- sys
- test_html_tree.py
- test_malformed_source.py
- test_engine_info.py
- Panel.tsx
- test_html_texts_runner.py
- first_call_cap
- test_added_tags.py
- package.json
- .complete
- runner.ts
- respond_with_grace
- real.spec.ts
- lo
- test_cost_headers_core.py
- test_split_requests_golden.py
- test_llm_client_complete.py
- test_fence.py
- script_text.py
- test_piece_route.py
- test_html_detection.py
- with
- read_price_setting
- re
- whatlang.py
- check_graph.py
- test_build_page.py
- test_join_runner.py
- smoke_wheels.py
- test_split_routes.py
- test_stats_headers_core.py
- test_observer.py
- CheckRules
- test_split_limits.py
- Config
- test_split_lossless_property.py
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
- ip
- engine.py
- test_join.py
- _dump_script
- test_html_attrs.py
- PromptBuilder
- Price
- source.spec.ts
- notices.mjs
- CostTally
- Cost headers (cost protocol version 1)
- test_formatting.py
- test_streaming_stats_granian.py
- _plan
- test_plan_route.py
- gf
- Plan
- engine_price
- raw_bounds
- test_main_passes_the_flag
- publish_release.py
- test_cost_headers_routes.py
- respond_with_stats
- test_html_texts_time.py
- create_app
- map_llm_failure
- test_response_key_order.py
- split_request_corpus.py
- LTBridge
- test_llm_client_cost.py
- Handler
- files.spec.ts
- compilerOptions
- sweep_detection_parity.py
- test_workflows.py
- test_no_language_code.py
- one_cost
- cost_headers.py
- vitest
- Changelog
- test_config_prices.py
- call_cost
- app.py
- Segment
- server/__init__.py
- ._repair
- test_llm_client_reasoning.py
- test_release_files.py
- build_page.py
- test_release_command.py
- test_first_cut_shared.py
- ci.yml
- pathlib
- dump_split_requests.py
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
- scripts
- test_errors_split.py
- valid_pair
- notices.test.ts
- tsconfig.node.json
- detect_html
- Response
- whole_ms
- _heartbeat_stream
- test_builder_omits_a_bad_token_count
- theme.ts
- Reply
- test_validation_parity.py
- LTBridge
- test_no_text_in_the_log
- _unit_engine
- ._join_failed
- test_a_builder_that_raises_does_not_lose_the_answer
- test_the_markup_goes_before_the_cut
- bad_response
- round_cost
- backend/README.md
- _EmptyOkResponse
- Pr
- test_a_cancel_after_the_result_does_not_lose_the_response
- route
- test_a_receive_that_never_blocks_does_not_stop_the_loop
- _mended_attrs_fail
- join_segments

## God Nodes (most connected - your core abstractions)
1. `Reply` - 290 edges
2. `FakeEngine` - 288 edges
3. `run()` - 228 edges
4. `fake_translate()` - 157 edges
5. `t()` - 148 edges
6. `i()` - 123 edges
7. `Config` - 122 edges
8. `r()` - 114 edges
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

## Communities (213 total, 30 thin omitted)

### Community 0 - "fire_both"
Cohesion: 0.08
Nodes (42): ServerPair, assert_parity(), _fire(), fire_both(), last_payload(), _snap(), Snapshot, with_text_label() (+34 more)

### Community 1 - "_parse_translate_payload"
Cohesion: 0.12
Nodes (14): _check_form_alternatives(), _check_params(), _check_typed_fields(), _classify_u32_failure(), detect(), translate_plan(), _detection_json(), _field_type_mismatch() (+6 more)

### Community 2 - "json"
Cohesion: 0.07
Nodes (25): _byte_offset(), byte_position(), _closed_string_end(), empty_choices(), _enclosing_container(), field_spans(), _first_invalid_utf8(), invalid_utf8_error() (+17 more)

### Community 3 - "Mock Bench & Prompt"
Cohesion: 0.10
Nodes (20): _arm_rows(), b1(), b2(), bench_c1(), bench_c32(), bench_c8(), _launch_mock(), main() (+12 more)

### Community 4 - "app.py"
Cohesion: 0.12
Nodes (10): boundary_app(), _cache_control(), _guess_mime(), _method_not_allowed_asgi_response(), _not_found_asgi_response(), _resolve_static_path(), _static_asgi_response(), test_exact_match_only_excludes_bare_api_path() (+2 more)

### Community 5 - ".from_env"
Cohesion: 0.08
Nodes (24): env_flag(), html_flag(), split_flag(), split_number(), _build_parser(), clean_ltbridge_env(), test_an_unknown_html_switch_value_gives_off_with_one_warning(), test_an_unset_html_texts_variable_gives_on() (+16 more)

### Community 6 - ".tokenize"
Cohesion: 0.09
Nodes (4): _count(), _detail(), _positive(), _is_pool_timeout()

### Community 7 - "api.ts"
Cohesion: 0.03
Nodes (109): BYTES_PIECE_CHARS, CODES, copyMarkup(), createFake(), answer(), info(), placeOf(), plan() (+101 more)

### Community 8 - "index-kznKcgTc.js"
Cohesion: 0.03
Nodes (101): af(), at(), Bd(), bo(), bt(), _c(), cancel(), Cd() (+93 more)

### Community 9 - "test_static_files.py"
Cohesion: 0.11
Nodes (28): get_static_dir(), _client(), _index_text(), test_built_text_files_use_lf(), test_content_security_policy_matches_the_inline_script(), test_delete_on_exact_api_path_still_gets_generic_405(), test_favicon_bytes_did_not_change(), test_favicon_ico_served_with_icon_content_type_and_bytes() (+20 more)

### Community 10 - "Real-vLLM Bench"
Cohesion: 0.08
Nodes (21): _bodies_for(), _build_report(), _fairness_table(), _load_results(), main(), measure_cell(), _median_over_rounds(), _median_table() (+13 more)

### Community 11 - "Whatlang Data Generator"
Cohesion: 0.10
Nodes (20): dump_case_tables(), emit(), _fmt_ranges(), _fmt_str_tuple(), locate_crate(), main(), parse_alphabets(), parse_case_tables() (+12 more)

### Community 12 - "conftest.py"
Cohesion: 0.09
Nodes (17): run_cell_pair(), main(), Server, free_port(), _launch_py(), _launch_rust(), make_pair(), _make() (+9 more)

### Community 13 - "respond_with_stats"
Cohesion: 0.08
Nodes (13): Builder, FakeReceive, _short_periods(), test_a_message_that_is_not_a_disconnect_does_not_cancel(), test_after_the_limit_the_stream_of_today_starts(), test_cancel_of_the_handler_cancels_work_and_watcher(), test_disconnect_cancels_the_work(), test_failure_after_the_first_grace_is_the_fallback_body() (+5 more)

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
Cohesion: 0.23
Nodes (13): _build_report(), _derived_table(), _env_lines(), _load_results(), main(), _measure_arms(), _median_arm(), _median_table() (+5 more)

### Community 18 - "subprocess"
Cohesion: 0.11
Nodes (15): _checkout_and_pull(), _gitdir_pointer(), main(), resolve_head(), run(), _self_heal_worktree(), try_run(), _worktree_usable() (+7 more)

### Community 19 - "i"
Cohesion: 0.07
Nodes (89): aa(), Ae(), al(), an(), ba(), bc(), ca(), cl() (+81 more)

### Community 20 - "Real-vLLM benchmark — Rust-free tree (2026-08-15)"
Cohesion: 0.22
Nodes (9): Comparison vs. mock-sweep expectations, Environment, Median summary per C (median of round 1 + round 2 — the authoritative numbers), Per-cell results (both rounds), Real-vLLM benchmark — Rust-free tree (2026-08-15), Round 1 (rust-first per cell-pair), Round 2 (py-first per cell-pair), Surprises (+1 more)

### Community 21 - "page.ts"
Cohesion: 0.05
Nodes (102): dependencies, @base-ui/react@1.9.0, react@19.3.1, react-dom@19.3.1, canRetryPlan(), isAnswered(), keyMessageOf(), messageOf() (+94 more)

### Community 22 - "Segment"
Cohesion: 0.07
Nodes (8): Part, as_source(), Deferred, rendered(), _output(), _Run, send(), send_script()

### Community 23 - "runner.py"
Cohesion: 0.03
Nodes (70): finish(), improve_formatting(), _build_languages(), DetectionResult, get_language_by_code(), Language, budget(), length_retry_cap() (+62 more)

### Community 24 - "controller.ts"
Cohesion: 0.04
Nodes (99): Ask, bomOf(), Boot, Cleared, copiedCharsOf(), createController(), askPlan(), boot() (+91 more)

### Community 25 - "fallback_reason"
Cohesion: 0.18
Nodes (4): fallback_reason(), is_request_fault(), _first_error(), _is_engine_failure()

### Community 26 - "html_tree.py"
Cohesion: 0.05
Nodes (28): _mended_tags_fail(), _new_attributes_fail(), _attribute_text(), browser_name(), _Finder, has_markup(), has_tags(), holds_no_added_tag_container() (+20 more)

### Community 27 - "_app"
Cohesion: 0.13
Nodes (18): _app(), _config(), _html_document(), run_pieces(), _slice16(), test_a_piece_that_is_too_long_has_the_mark(), test_answer_shape(), test_client_that_left_during_the_count_gives_its_place_back() (+10 more)

### Community 28 - "text_cut.py"
Cohesion: 0.04
Nodes (44): group(), _cut_span(), halves(), whole(), run_cut(), _run_cuts(), _run_segments(), _span_gaps() (+36 more)

### Community 29 - "t"
Cohesion: 0.08
Nodes (72): ah(), ai(), am(), b(), bm(), Bp(), cm(), f() (+64 more)

### Community 30 - "pytest"
Cohesion: 0.10
Nodes (21): LlmError, main(), test_show(), test_show_empty_section_is_missing(), _client(), _client_returning(), _RaisingClient, _RespondingClient (+13 more)

### Community 31 - "Mr"
Cohesion: 0.08
Nodes (54): Ar(), Br(), cn(), dn(), Fr(), Ir(), kn(), kr() (+46 more)

### Community 32 - "test_optional.py"
Cohesion: 0.04
Nodes (49): answer_lines(), AttrSlot, batch_text(), batches(), ok(), defer(), _multiline(), _numbered_lines() (+41 more)

### Community 34 - "s"
Cohesion: 0.10
Nodes (50): h(), Au(), bl(), bu(), c(), a(), constructor(), Cp() (+42 more)

### Community 35 - "FakeEngine"
Cohesion: 0.06
Nodes (52): FakeEngine, post_app(), post_translate(), translate_app(), _answer(), _client(), _config(), test_info_body() (+44 more)

### Community 36 - "test_html_cut.py"
Cohesion: 0.12
Nodes (42): cut_html(), halve_html(), html_text_runs(), repair_html(), _assert_letters_sent(), _assert_no_cut_inside_a_tag(), _check_properties(), _copies() (+34 more)

### Community 37 - "check_structure"
Cohesion: 0.06
Nodes (54): check_answer(), check_structure(), _has_alnum(), _para(), test_and_or_from_ascii_to_cyrillic_keeps_the_marker_count(), test_and_or_from_cyrillic_to_ascii_fails_the_stray_rule(), test_answer_adding_an_unclosed_attribute_and_closing_tag_fails_tags_once(), test_answer_adding_an_unclosed_comment_fails_tags() (+46 more)

### Community 38 - "U"
Cohesion: 0.09
Nodes (46): ac(), ap(), be(), bh(), cc(), Do(), ec(), Ed() (+38 more)

### Community 39 - "html_cut.py"
Cohesion: 0.09
Nodes (26): _allowed(), _blocks(), fix(), inner(), _emit(), _flat_items(), close(), from_items() (+18 more)

### Community 40 - "test_prompt.py"
Cohesion: 0.12
Nodes (30): _explains(), walk(), _is_label_line(), _made_up_line(), _prompt(), test_auto_source_user_prompt(), test_clean_drops_no_text_around_a_label(), test_clean_keeps_a_colon_that_stands_for_a_dash_under_a_copy() (+22 more)

### Community 41 - "CheckRules"
Cohesion: 0.05
Nodes (27): is_malformed(), test_added_script_or_style_on_a_malformed_source_fails_check_answer(), test_added_table_fails(), test_added_tag_in_a_source_with_select_or_datalist_fails(), test_added_tag_in_a_source_with_svg_or_math_fails(), test_added_tag_that_closes_a_stray_passes(), test_added_tag_that_closes_no_stray_fails(), test_added_tag_with_an_attribute_fails() (+19 more)

### Community 42 - "rl"
Cohesion: 0.09
Nodes (38): Ad(), as(), bs(), cs(), ds(), f(), g(), gs() (+30 more)

### Community 43 - "main.tsx"
Cohesion: 0.10
Nodes (16): Box, createDraft(), flush(), give(), settle(), show(), setup(), TextOwner (+8 more)

### Community 44 - "hl"
Cohesion: 0.13
Nodes (32): A(), gl(), hl(), ae(), c(), ce(), d(), ee() (+24 more)

### Community 45 - "test_added_tags_runner.py"
Cohesion: 0.05
Nodes (46): run(), _always(), _answers(), _is_html(), _messages(), _record(), _tagging_engine(), reply() (+38 more)

### Community 46 - "test_script_text.py"
Cohesion: 0.03
Nodes (58): fix_scripts(), merge_script(), _piece(), _script(), test_a_blank_short_or_control_answer_string_is_not_taken(), test_a_division_after_a_word_a_number_or_a_bracket_is_read(), test_a_division_after_the_property_default_keeps_the_code_of_the_source(), test_a_json_answer_whose_keys_are_translated_keeps_the_source_keys() (+50 more)

### Community 47 - "typing"
Cohesion: 0.14
Nodes (19): always(), answers(), _attribute_answer(), config(), _prompt(), test_a_fence_in_each_answer_gives_the_source_with_the_mark(), test_an_attribute_keeps_its_source_when_the_answer_has_a_fence(), test_clean_and_a_label_in_another_language_after_the_block() (+11 more)

### Community 48 - "test_split_runner_fixes.py"
Cohesion: 0.09
Nodes (32): config(), echo(), long_text(), paragraph(), test_count_is_bounded_by_the_deadline(), test_engine_failure_logs_type_and_status_once(), reply(), test_engine_transport_failure_logs_type_without_status() (+24 more)

### Community 49 - "release_version.py"
Cohesion: 0.08
Nodes (32): add(), _join(), _line(), main(), _read(), render(), show(), _split() (+24 more)

### Community 50 - "test_piece_runner.py"
Cohesion: 0.07
Nodes (30): ends_open(), _config(), _echo(), _long_piece(), _system(), test_copied_open_end_is_marked_with_the_source(), test_deadline_fills_the_piece(), test_ends_open_table() (+22 more)

### Community 51 - "fixtures.ts"
Cohesion: 0.14
Nodes (21): answerOf(), inText(), isPhone(), openPanel(), panelButtonOf(), panelOf(), PIECES, rowOf() (+13 more)

### Community 52 - "sys"
Cohesion: 0.06
Nodes (17): _export_env(), main(), _resolve_model_or_exit(), clean_ltbridge_env(), test_export_env_round_trips_through_from_env(), test_the_banner_shows_the_setting(), test_the_default_is_off_and_the_field_is_the_last_one(), test_the_flags_override_the_variable() (+9 more)

### Community 53 - "test_html_tree.py"
Cohesion: 0.06
Nodes (19): _assert_covers(), _reference_raw_close(), _soup(), test_parse_returns_none_for_malformed(), test_quote_not_after_equals_is_ordinary_character(), test_quoted_value_after_equals_hides_gt(), test_raw_bounds_are_none_for_every_token_that_is_not_a_raw_element(), test_raw_bounds_pass_a_closer_whose_tag_meets_a_lt_before_its_gt() (+11 more)

### Community 54 - "test_malformed_source.py"
Cohesion: 0.07
Nodes (20): _attacks(), _marker_cases(), _mend(), _non_bare_cases(), _sample_answers(), _stray_before_start_cases(), test_answer_that_copies_the_malformed_source_passes(), test_gated_attack_v040_results_are_recorded() (+12 more)

### Community 55 - "test_engine_info.py"
Cohesion: 0.12
Nodes (28): TokenCount, Clock, make(), settle(), StubLLM, test_cancelled_waiter_does_not_cancel_shared_read(), test_client_without_helper_methods_never_raises(), test_concurrent_counts_without_failure_all_call() (+20 more)

### Community 56 - "Panel.tsx"
Cohesion: 0.06
Nodes (85): isFinishedInPieces(), having24(), cachedSum(), cacheOf(), CostFigure, costOf(), Figures, figures() (+77 more)

### Community 57 - "test_html_texts_runner.py"
Cohesion: 0.04
Nodes (67): _Boom, _raise(), run_small(), test_a_request_text_that_holds_the_think_end_tag_is_never_sent(), test_a_script_piece_gets_an_answer_cap_of_one_and_a_half_times_its_count(), test_a_script_with_no_string_that_can_be_taken_is_not_sent(), test_a_template_value_in_a_text_attribute_is_never_sent(), test_a_text_attribute_is_sent_as_a_browser_reads_it_and_written_back_the_same() (+59 more)

### Community 59 - "test_added_tags.py"
Cohesion: 0.08
Nodes (22): _bare_tag_name(), drop_added_tags(), _visible(), _without_marks(), _answer(), _Browser, test_a_block_tag_between_two_words_leaves_one_line_break(), test_a_bracket_outside_a_tag_is_refused_by_its_own_rule() (+14 more)

### Community 60 - "package.json"
Cohesion: 0.07
Nodes (34): devDependencies, @axe-core/playwright@4.14.1, @biomejs/biome@2.6.10, @fontsource-variable/golos-text@5.3.1, @fontsource-variable/literata@5.3.1, @playwright/test@1.65.2, tailwindcss@4.3.5, @tailwindcss/vite@4.3.5 (+26 more)

### Community 61 - ".complete"
Cohesion: 0.07
Nodes (6): Completion, _is_valid_completion_shape(), _not_above(), _holds_think_close(), _NoCall, _RunCounts

### Community 62 - "runner.ts"
Cohesion: 0.11
Nodes (36): CLEAN, comparable(), createRunner(), clear(), forget(), halt(), report(), run() (+28 more)

### Community 63 - "respond_with_grace"
Cohesion: 0.07
Nodes (11): respond_with_grace(), test_cancel_during_grace_period_cancels_work(), test_disconnect_after_work_already_failed_no_unretrieved_exception_warning(), test_disconnect_cancels_work(), test_fallback_hook_body_is_served_with_exception_and_elapsed(), hook(), test_fast_failure_never_calls_the_fallback_hook(), test_fast_failure_propagates() (+3 more)

### Community 64 - "real.spec.ts"
Cohesion: 0.15
Nodes (7): groupSizeOf(), longText(), FILES, LONG, Mode, PARAGRAPHS, text40k()

### Community 65 - "lo"
Cohesion: 0.18
Nodes (31): Bi(), co(), Ii(), Li(), lo(), a(), c(), d() (+23 more)

### Community 66 - "test_cost_headers_core.py"
Cohesion: 0.13
Nodes (14): cost_headers(), The worker's Gate, _document_block(), examples_digest(), test_builder_config_needs_a_date_of_a_valid_form(), test_builder_full_set_with_a_configured_price(), test_builder_full_set_with_the_price_of_the_engine(), test_builder_hit_headers_of_the_gate() (+6 more)

### Community 67 - "test_split_requests_golden.py"
Cohesion: 0.07
Nodes (15): chat_answer(), prompt_text(), _prompt_text(), token_count(), unit_text(), recorded_chats(), test_html_texts_off_sends_the_requests_of_today(), test_optional_phase_calls_are_counted() (+7 more)

### Community 68 - "test_llm_client_complete.py"
Cohesion: 0.14
Nodes (23): HelperCallError, _CapturingClient, _GetOnlyClient, _llm(), _PostOnlyClient, test_complete_errors_match_translate(), test_complete_missing_finish_and_usage_are_none(), test_complete_reports_a_stripped_reasoning_block() (+15 more)

### Community 69 - "test_fence.py"
Cohesion: 0.12
Nodes (29): drop_fence(), has_fence(), _removed_only_the_wrapper(), test_a_closing_fence_alone_leaves_the_start_of_the_answer(), test_a_closing_fence_directly_after_the_text_goes(), test_a_closing_fence_on_the_last_line_goes(), test_a_digit_is_enough(), test_a_fence_joined_to_a_backtick_of_the_text_stays() (+21 more)

### Community 70 - "script_text.py"
Cohesion: 0.06
Nodes (27): _answer_ok(), _comments(), frame(), _frame(), _is_key(), _next_token(), _pair(), frame_of() (+19 more)

### Community 71 - "test_piece_route.py"
Cohesion: 0.09
Nodes (17): _answers(), _config(), _long_text(), _post(), test_fallback_echo_of_a_piece_is_not_polished(), test_forms_cannot_ask(), send(), test_identity_piece_is_not_polished() (+9 more)

### Community 72 - "test_html_detection.py"
Cohesion: 0.19
Nodes (9): detect_language(), _config(), _detected(), _Stripped, test_a_reference_that_cannot_be_decoded_does_not_fail_the_request(), test_a_request_strips_one_time_and_not_on_the_event_loop(), test_other_requests_do_not_strip(), test_the_detect_route_reads_the_raw_text() (+1 more)

### Community 73 - "with"
Cohesion: 0.07
Nodes (34): runs-on, steps, timeout-minutes, jobs, build, page-browser, verify, name (+26 more)

### Community 74 - "read_price_setting"
Cohesion: 0.22
Nodes (5): PriceTable, read_price_setting(), test_an_at_file_that_cannot_be_read_refuses(), test_an_at_value_reads_a_file(), test_an_empty_table_and_an_empty_setting()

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
Cohesion: 0.14
Nodes (17): _config(), _cutting_engine(), _long_text(), _slow(), _status_400(), test_create_app_registers_translate_metrics_only_when_on(), test_deadline_with_no_unit_passed_serves_q_marked_llm_timeout(), test_disconnect_after_commit_cancels_every_engine_call() (+9 more)

### Community 82 - "test_stats_headers_core.py"
Cohesion: 0.10
Nodes (18): asked(), model_value(), _number(), stats_headers(), examples_digest(), _number(), test_asked_only_for_the_exact_one(), test_builder_full_set() (+10 more)

### Community 83 - "test_observer.py"
Cohesion: 0.10
Nodes (17): PrometheusTranslateObserver, RaisingObserver, RecordingObserver, _split_records(), _stats(), test_prometheus_observer_counts(), test_prometheus_observer_prefix(), test_publish_calls_observer_once() (+9 more)

### Community 84 - "CheckRules"
Cohesion: 0.09
Nodes (17): CheckRules, _old_check_structure(), test_added_script_or_style_on_a_malformed_source_fails(), test_added_script_or_style_on_a_well_formed_source_fails(), test_dropped_closer_on_a_malformed_source_fails(), test_gated_attack_gives_the_v040_result(), test_malformed_source_with_a_special_marker_gives_the_v040_result(), test_marker_cases_cover_pass_and_fail() (+9 more)

### Community 85 - "test_split_limits.py"
Cohesion: 0.08
Nodes (32): publish(), _render_checks(), TranslateObserver, TranslateStats, Embedding LTBridge in another Litestar app, _Keep, config(), hang_unless() (+24 more)

### Community 86 - "Config"
Cohesion: 0.10
Nodes (17): Config, _build_rows(), _fmt_num(), _git(), _git_summary(), _model_row(), _pkg_version(), _render_section() (+9 more)

### Community 87 - "test_split_lossless_property.py"
Cohesion: 0.18
Nodes (13): _block(), _EchoEngine, _has_opaque(), _inline(), _markup(), _one(), _plain(), _sentence() (+5 more)

### Community 88 - "join.test.ts"
Cohesion: 0.08
Nodes (32): result(), done(), openIdbBackend(), wait(), HistoryBackend, HistoryEntry, SaveResult, entry() (+24 more)

### Community 89 - "test_streaming_cancel.py"
Cohesion: 0.11
Nodes (10): _config(), _post_translate(), _SlowFailingUpstream, test_fallback_reason_classifies_exc_and_its_cause(), test_slow_failure_logs_exactly_one_warning_without_request_text(), test_slow_remote_502_flag_on_marks_llm_error(), test_slow_timeout_flag_off_chunk_is_byte_identical_to_v014(), test_slow_timeout_flag_on_auto_source_keeps_key_order() (+2 more)

### Community 90 - "prices.py"
Cohesion: 0.13
Nodes (16): Band, _band(), is_calendar_date(), _is_int(), is_rate(), _is_zero_member(), _members(), _nano() (+8 more)

### Community 91 - "test_text_scripts.py"
Cohesion: 0.11
Nodes (24): is_no_space(), text_amount(), text_size(), test_property_a_wrapped_text_comes_back(), _codes(), _slow_amount(), test_combining_marks_count(), test_digits_and_numbers_count() (+16 more)

### Community 92 - "test_plan.py"
Cohesion: 0.06
Nodes (44): build_plan(), too_long(), _kept_texts(), _pieces(), Sizing, utf16_len(), make_plan(), test_the_plan_of_a_text_with_a_huge_reference() (+36 more)

### Community 93 - "Prompt"
Cohesion: 0.10
Nodes (13): _count(), _ends_with_colon(), _has_more_separators(), _is_full(), _is_label(), _is_translation(), _kind_of_end(), _last_line_stands_apart() (+5 more)

### Community 94 - "controller.test.ts"
Cohesion: 0.09
Nodes (31): AppState, Deps, App, bodies(), changed(), Drop, Fake, FILLER (+23 more)

### Community 95 - "publish"
Cohesion: 0.07
Nodes (29): uses, concurrency, cancel-in-progress, group, GH_REPO, GH_TOKEN, jobs, checks (+21 more)

### Community 96 - "test_publish_release.py"
Cohesion: 0.21
Nodes (17): _asset(), _bad_assets(), FakeGh, _files(), _release_dir(), test_a_rehearsal_stays_a_draft(), test_a_release_that_is_not_a_draft_after_create_is_not_edited(), test_a_release_that_is_still_a_draft_after_the_edit_is_an_error() (+9 more)

### Community 97 - "test_text_cut.py"
Cohesion: 0.05
Nodes (94): cut_text(), halve_text(), is_one_sentence(), repair_text(), _bad_boundary(), _best_ms(), _boundaries(), _brute_best() (+86 more)

### Community 98 - "argparse"
Cohesion: 0.17
Nodes (13): _folder_files(), main(), _metadata_version(), package_version(), page_in_wheel(), _page_problems(), _sha256(), _sum_targets() (+5 more)

### Community 99 - "ip"
Cohesion: 0.12
Nodes (28): E(), ep(), hn(), ie(), In(), d(), f(), g() (+20 more)

### Community 100 - "engine.py"
Cohesion: 0.15
Nodes (12): ModelInfo, Clock, make(), settle(), StubLLM, test_a_client_without_read_model_info_gives_no_price(), test_a_failed_read_keeps_the_last_price_and_holds(), test_a_fresh_price_is_not_read_again() (+4 more)

### Community 101 - "test_join.py"
Cohesion: 0.10
Nodes (10): _last_char(), space_between(), _stands_without_space(), with_spaces(), test_each_shared_example(), test_only_the_characters_at_the_border_decide(), test_property_the_parts_change_only_by_one_space_at_their_end(), test_with_spaces_adds_nothing_beside_another_object_than_a_part() (+2 more)

### Community 102 - "_dump_script"
Cohesion: 0.25
Nodes (3): _dump_script(), test_the_dump_script_refuses_a_package_version_other_than_0_2_1(), test_the_dump_script_refuses_to_write_over_an_existing_file_without_force()

### Community 103 - "test_html_attrs.py"
Cohesion: 0.05
Nodes (36): Attr, attr_value(), _charref(), _keyword(), plain_text(), protected_attrs(), start_tags(), tag_attrs() (+28 more)

### Community 104 - "PromptBuilder"
Cohesion: 0.19
Nodes (8): PromptBuilder, byte_count(), fits_by_bytes(), count(), fits(), translate(), _on_fallback(), _result_body()

### Community 106 - "source.spec.ts"
Cohesion: 0.10
Nodes (16): choose(), buttonOf(), plateOf(), choose(), choose(), choose(), clearOf(), copyOf() (+8 more)

### Community 107 - "notices.mjs"
Cohesion: 0.10
Nodes (21): folderOf(), head, LICENCE_FILES, licenceOf(), OUT, readJson(), ROOTS, RULE (+13 more)

### Community 108 - "CostTally"
Cohesion: 0.14
Nodes (10): Cost, cost_arguments(), CostTally, test_case_free_price(), test_case_no_price(), test_case_one_answer_without_usage(), test_case_round_one_time(), test_case_two_currencies() (+2 more)

### Community 109 - "Cost headers (cost protocol version 1)"
Cohesion: 0.10
Nodes (21): A remote engine with a configured price, A vLLM engine with the price of the engine, Compatibility, Computation cases, Configuration, Cost headers (cost protocol version 1), Decisions and rulings, GET /bridge/info (+13 more)

### Community 110 - "test_formatting.py"
Cohesion: 0.20
Nodes (8): _answers(), _body(), _config(), test_the_answer_stays_as_the_engine_wrote_it(), test_the_echo_of_the_text_is_the_stripped_text(), test_the_join_check_reads_the_text_as_served(), test_the_route_reads_the_switch(), test_the_two_forms_agree_on_an_empty_side()

### Community 111 - "test_streaming_stats_granian.py"
Cohesion: 0.14
Nodes (9): _free_port(), _log_tail(), _read_all(), server(), _Server, _start(), _stop_process(), test_a_cancelled_receive_does_not_lose_the_disconnect() (+1 more)

### Community 112 - "_plan"
Cohesion: 0.14
Nodes (12): _Gate, _hold_one_plan(), _multipart(), _plan(), _post(), test_key(), test_limit_is_plan_char_limit(), test_plan_of_a_client_that_left_is_not_made() (+4 more)

### Community 113 - "test_plan_route.py"
Cohesion: 0.12
Nodes (9): gate(), _long(), _spy(), spy(), test_check_params_defaults_keep_char_limit(), test_plan_runs_in_the_plan_thread(), test_plan_that_raises_gives_the_thread_back(), test_translate_is_not_delayed_by_a_running_plan() (+1 more)

### Community 114 - "gf"
Cohesion: 0.15
Nodes (21): acquire(), ao(), Bf(), d(), l(), u(), dt(), ei() (+13 more)

### Community 115 - "Plan"
Cohesion: 0.15
Nodes (3): Plan, PlanPlace, PlanQueue

### Community 116 - "engine_price"
Cohesion: 0.12
Nodes (9): engine_price(), price_info(), Rates, _usable_limit(), bridge_info(), test_an_engine_object_without_currency_is_usd(), test_other_members_with_zero_are_usable(), test_the_engine_object_of_the_document() (+1 more)

### Community 117 - "raw_bounds"
Cohesion: 0.20
Nodes (5): raw_bounds(), script_kind(), _script_slot(), ScriptSlot, test_script_kind_names_javascript_and_json_and_nothing_else()

### Community 118 - "test_main_passes_the_flag"
Cohesion: 0.13
Nodes (8): clean_ltbridge_env(), test_bad_env_value_gives_default_and_one_warning(), test_cli_flag(), test_default(), test_env_values(), test_export_round_trip(), test_main_passes_the_flag(), test_negative_gives_default_and_one_warning()

### Community 119 - "publish_release.py"
Cohesion: 0.20
Nodes (11): _asset_problems(), _json(), local_files(), main(), publish(), _read(), ReleaseError, run_gh() (+3 more)

### Community 120 - "test_cost_headers_routes.py"
Cohesion: 0.07
Nodes (33): _ask(), _config(), family(), _info(), _long_text(), _PricingSeq, _run_cut(), _saturday() (+25 more)

### Community 121 - "respond_with_stats"
Cohesion: 0.18
Nodes (6): _consume(), respond_with_stats(), run_while_connected(), _stats_response(), _stop(), _watch_disconnect()

### Community 122 - "test_html_texts_time.py"
Cohesion: 0.16
Nodes (10): _attr_tags(), _count_passes(), _document(), _request_passes(), _short_page(), test_a_text_of_twice_the_length_makes_the_same_number_of_tokenizer_passes(), test_fix_scripts_tokenizes_the_source_and_the_answer_one_time_each(), test_one_short_html_request_makes_a_fixed_number_of_tokenizer_passes() (+2 more)

### Community 123 - "create_app"
Cohesion: 0.12
Nodes (14): app_factory(), create_app(), __call__(), send_with_metrics(), __init__(), lifespan(), _routed(), boundary() (+6 more)

### Community 124 - "map_llm_failure"
Cohesion: 0.14
Nodes (9): map_llm_failure(), remote_status(), timeout(), unreachable(), test_map_llm_failure_tuple_delegates_to_remote_status(), test_remote_status_other_maps_to_500(), test_remote_status_transient_maps_to_503(), test_timeout_has_fixed_message_no_interpolation() (+1 more)

### Community 125 - "test_response_key_order.py"
Cohesion: 0.14
Nodes (13): _translate_response_body(), _client(), test_detect_response_item_keys_are_alphabetical(), test_detection_json_keys_are_alphabetical(), test_frontend_settings_nested_language_keys_are_alphabetical(), test_frontend_settings_top_level_keys_are_alphabetical(), test_languages_list_item_keys_are_alphabetical(), test_translate_response_body_fallback_sits_between_detected_language_and_text() (+5 more)

### Community 126 - "split_request_corpus.py"
Cohesion: 0.20
Nodes (15): _gen_block(), _gen_inline(), _gen_markup(), _gen_sentence(), _generated(), _long_lone_images(), _long_malformed(), _long_script_js() (+7 more)

### Community 127 - "LTBridge"
Cohesion: 0.10
Nodes (20): API, Auto-detect Source Language, Backend compatibility, Benchmarks, CLI Options, Cost headers, Development, HTML texts (+12 more)

### Community 128 - "test_llm_client_cost.py"
Cohesion: 0.20
Nodes (8): _counts(), _Engine, _llm(), test_a_row_without_a_string_id_is_no_row_of_the_model(), test_no_prompt_count_gives_no_cached_count(), test_read_model_info_takes_the_pricing_of_the_own_row_only(), test_the_cached_count(), test_the_reasoning_count()

### Community 130 - "files.spec.ts"
Cohesion: 0.11
Nodes (12): cardOf(), CRLF, encodingOf(), HTML, PAGE, questionOf(), runFile(), Saves (+4 more)

### Community 131 - "compilerOptions"
Cohesion: 0.11
Nodes (18): compilerOptions, jsx, lib, module, moduleDetection, moduleResolution, noEmit, noFallthroughCasesInSwitch (+10 more)

### Community 132 - "sweep_detection_parity.py"
Cohesion: 0.27
Nodes (4): build_corpus(), harvest_crate_samples(), main(), script_chars()

### Community 133 - "test_workflows.py"
Cohesion: 0.23
Nodes (15): _load(), _steps(), test_build_release_script_and_package_manager(), test_checks_has_the_three_jobs(), test_each_action_is_pinned_by_commit(), test_no_cache_no_secrets_no_kept_credentials(), test_no_expression_in_a_shell_line(), test_node_is_the_version_of_the_container() (+7 more)

### Community 134 - "test_no_language_code.py"
Cohesion: 0.18
Nodes (10): _files(), _foreign_letters(), _language_literals(), _strings(), test_no_letter_outside_ascii(), test_no_list_of_languages(), test_the_letter_guard_allows_marks_and_escapes(), test_the_letter_guard_sees_each_place() (+2 more)

### Community 135 - "one_cost"
Cohesion: 0.10
Nodes (24): at(), _band(), flat(), one_cost(), price(), table(), test_a_bad_band_refuses_the_table(), test_a_bad_price_field_refuses_the_table() (+16 more)

### Community 136 - "cost_headers.py"
Cohesion: 0.18
Nodes (6): valid_currency(), valid_date(), valid_pair(), _whole(), test_each_set_kept_part_has_only_valid_family_pairs(), test_valid_pair_refuses_values_that_are_not_strings()

### Community 137 - "vitest"
Cohesion: 0.16
Nodes (7): CaretLine, caretLineOf(), scrollForCaret(), showCaretLine(), SRC, css, vitest

### Community 138 - "Changelog"
Cohesion: 0.09
Nodes (21): 0.4.1 - 2026-12-11, 0.5.0 - 2026-12-18, 0.5.1 - 2026-12-19, 0.6.0 - 2026-12-19, 0.6.1 - 2026-12-21, 0.6.2 - 2026-12-23, 0.6.3 - 2026-12-23, 0.7.0 - 2026-12-25 (+13 more)

### Community 139 - "test_config_prices.py"
Cohesion: 0.15
Nodes (6): clean_ltbridge_env(), test_cli_flag_wins_over_the_variable(), test_default_is_empty(), test_env_value(), test_export_round_trip(), test_main_passes_the_flag()

### Community 140 - "call_cost"
Cohesion: 0.13
Nodes (6): call_cost(), utc_now(), _bounded_timeout(), cap(), work(), test_case_cached_too_large_is_not_known()

### Community 141 - "app.py"
Cohesion: 0.11
Nodes (8): build_llm_client(), exception_handlers(), _llm_error_handler(), _method_not_allowed_handler(), _not_found_handler(), _NotFoundResponse, test_exception_handlers_mapping_has_the_three_types(), test_router_embeds_into_a_foreign_app_with_parity_error_bodies()

### Community 142 - "Segment"
Cohesion: 0.10
Nodes (24): split_opaque(), copy(), edge_split(), render_answer(), _run_edges(), Segment, sent_text(), unit() (+16 more)

### Community 143 - "server/__init__.py"
Cohesion: 0.18
Nodes (4): _event(), route(), recording_receive(), work()

### Community 144 - "._repair"
Cohesion: 0.17
Nodes (3): _repair_lines(), _shrinks(), replace()

### Community 145 - "test_llm_client_reasoning.py"
Cohesion: 0.18
Nodes (10): _CapturingClient, _client(), test_build_llm_client_forwards_reasoning_effort_from_config(), test_content_without_reasoning_is_returned_unchanged(), test_leading_think_block_is_stripped(), test_leading_whitespace_before_think_block_is_tolerated(), test_orphan_closing_tag_strips_everything_before_it(), test_reasoning_effort_omitted_by_default() (+2 more)

### Community 146 - "test_release_files.py"
Cohesion: 0.33
Nodes (12): _static(), test_a_wheel_of_another_version_is_a_problem(), test_a_wheel_with_an_older_page_is_a_problem(), test_a_wheel_without_the_page_is_a_problem(), test_command_line_check_and_sums(), test_good_wheels_have_no_problem(), test_page_in_wheel(), test_sums_problems_without_a_sums_file() (+4 more)

### Community 147 - "build_page.py"
Cohesion: 0.21
Nodes (7): _build(), differences(), docker_command(), main(), _names(), page_problems(), _run()

### Community 148 - "test_release_command.py"
Cohesion: 0.24
Nodes (11): _as_local(), _section(), _tag_only_lines(), test_changelog_show_comes_after_the_hand_edit(), test_each_kind_of_e2e_skip_is_named_in_the_command(), test_each_tag_only_check_runs_before_the_tag(), test_master_is_pushed_before_the_tag(), test_pnpm_e2e_does_not_run_e2e_real() (+3 more)

### Community 149 - "test_first_cut_shared.py"
Cohesion: 0.18
Nodes (4): test_first_cut_covers_q(), test_kinds(), test_runner_calls_the_shared_function(), test_structure_applies()

### Community 150 - "ci.yml"
Cohesion: 0.14
Nodes (13): uses, concurrency, cancel-in-progress, group, jobs, checks, name, on (+5 more)

### Community 151 - "pathlib"
Cohesion: 0.25
Nodes (6): _load(), _post(), stub(), test_a_body_that_is_not_an_object_gets_400(), test_a_delay_that_is_no_finite_number_gets_400(), test_a_good_change_of_mode_is_kept()

### Community 152 - "dump_split_requests.py"
Cohesion: 0.15
Nodes (5): installed_version(), main(), record(), recorded(), test_fixture_matches_the_generated_tables()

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
Cohesion: 0.11
Nodes (20): API_PATHS, bannerOf(), Fake, Fixtures, install(), open(), openPage(), platesIn() (+12 more)

### Community 157 - "release.md"
Cohesion: 0.18
Nodes (10): 1. Guard, 2. Tests, 3. The page, 4. The version, 5. The graph, 6. The release commit and the tag, 7. The push, 8. The approval (+2 more)

### Community 158 - "Bridge API: plan, piece and info"
Cohesion: 0.18
Nodes (10): Bridge API: plan, piece and info, Errors, GET /bridge/info, How a client joins the pieces, Known differences from one request, Modes, Pieces, POST /translate_plan (+2 more)

### Community 159 - "mock_upstream.py"
Cohesion: 0.33
Nodes (7): create_mock_app(), app(), read_body(), send_json(), _main(), MockState, _ok_body()

### Community 160 - "test_metrics_endpoint.py"
Cohesion: 0.39
Nodes (5): _client(), _counter_value(), test_translate_is_counted_exactly_once(), test_unknown_path_404_is_counted_with_bounded_sentinel_label(), test_wrong_method_405_is_counted_with_bounded_sentinel_label()

### Community 162 - "test_static_cache.py"
Cohesion: 0.27
Nodes (6): test_404_and_405_have_no_cache_control(), test_alias_form_gets_the_same_header(), test_index_is_no_cache(), test_other_files_have_no_cache_control(), test_ui_files_are_immutable(), test_woff2_type()

### Community 163 - "biome.json"
Cohesion: 0.20
Nodes (9): css, parser, files, includes, formatter, indentStyle, lineWidth, tailwindDirectives (+1 more)

### Community 164 - "states.spec.ts"
Cohesion: 0.18
Nodes (9): boxOf(), type(), stackOf(), caretOf(), expectTabReachesAll(), FakeOf, Reach, STATES (+1 more)

### Community 165 - "frame.spec.ts"
Cohesion: 0.13
Nodes (13): goOf(), paste(), QUIET_MS, run(), TEST_ERROR, expectOneLine(), toolsOf(), clickGo() (+5 more)

### Community 166 - "Real-vLLM benchmark — dedicated engine box (2026-08-15, authoritative)"
Cohesion: 0.25
Nodes (8): Comparison against the local-3090 (contended) run — the headline question, Median summary per C (authoritative numbers), Per-cell results (both rounds), Real-vLLM benchmark — dedicated engine box (2026-08-15, authoritative), Round 1 (rust-first per cell-pair), Round 2 (py-first per cell-pair; C=16 is the post-re-run value — see above), Token-volume fairness, What changed vs. the local-3090 run — and what didn't

### Community 167 - "@playwright/test"
Cohesion: 0.29
Nodes (5): desktop, looks, phone, PORT, @playwright/test

### Community 168 - "scripts"
Cohesion: 0.25
Nodes (8): scripts, build, build:release, dev, e2e, e2e:real, lint, test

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

### Community 174 - "detect_html"
Cohesion: 0.25
Nodes (4): strip_markup(), detect_html(), test_at_most_the_first_characters_of_the_visible_text_are_read(), test_the_markup_does_not_count()

### Community 175 - "Response"
Cohesion: 0.50
Nodes (4): Exact values, Response, Rules, The builder

### Community 176 - "whole_ms"
Cohesion: 0.25
Nodes (6): whole_ms(), _elapsed_ms(), headers_for(), _with_cost(), Implementation map, test_whole_ms_floors_and_never_goes_negative()

### Community 177 - "_heartbeat_stream"
Cohesion: 0.33
Nodes (3): _encode(), _fallback_chunk(), _heartbeat_stream()

### Community 178 - "test_builder_omits_a_bad_token_count"
Cohesion: 0.25
Nodes (4): test_builder_omits_a_bad_token_count(), test_builder_omits_the_whole_group_for_one_bad_value(), test_each_fail_example_is_not_valid(), test_each_pass_example_is_valid()

### Community 179 - "theme.ts"
Cohesion: 0.46
Nodes (7): ThemeButton(), chooseTheme(), followSystem(), isChosen(), show(), Theme, themeNow()

### Community 180 - "Reply"
Cohesion: 0.03
Nodes (148): count_lines(), count_paragraphs(), _normalise(), fake_translate(), Reply, reply(), reply(), test_each_cut_unit_loses_its_wrapper() (+140 more)

### Community 181 - "test_validation_parity.py"
Cohesion: 0.32
Nodes (4): _case_param(), test_api_key_parity(), test_invalid_utf8_body_parity(), test_validation_parity()

### Community 182 - "LTBridge"
Cohesion: 0.40
Nodes (4): Ask the graph first, LTBridge, Rules of the owner, Tests

### Community 183 - "test_no_text_in_the_log"
Cohesion: 0.25
Nodes (3): test_log_counts_only_the_pieces_that_a_client_sends(), test_no_text_in_the_log(), test_receive_that_raises_counts_as_a_client_that_left()

### Community 184 - "_unit_engine"
Cohesion: 0.25
Nodes (4): shifty(), test_html_text_node_longer_than_one_piece(), test_round_trip_engine_that_changes_edges(), _unit_engine()

### Community 187 - "test_the_markup_goes_before_the_cut"
Cohesion: 0.29
Nodes (3): _style_first(), test_the_markup_goes_before_the_cut(), test_without_a_visible_letter_the_raw_text_is_read()

### Community 188 - "bad_response"
Cohesion: 0.33
Nodes (4): bad_response(), _parse_error(), _strip_reasoning(), test_bad_response_message_shape()

### Community 189 - "round_cost"
Cohesion: 0.33
Nodes (3): plain(), round_cost(), test_plain_has_no_exponent_and_no_trailing_zeros()

### Community 204 - "Pr"
Cohesion: 0.70
Nodes (5): Pr(), a(), i(), o(), s()

## Knowledge Gaps
- **9 isolated node(s):** `ltbridge`, `ltbridge-frontend`, `./tsconfig.json`, `#char-count / #char-limit counter`, `#detected-lang indicator` (+4 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 2048 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **30 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `FakeEngine` connect `FakeEngine` to `test_first_cut_shared.py`, `runner.py`, `_app`, `test_added_tags_runner.py`, `typing`, `test_split_runner_fixes.py`, `test_piece_runner.py`, `Reply`, `test_malformed_source.py`, `test_no_text_in_the_log`, `_unit_engine`, `test_html_texts_runner.py`, `test_split_requests_golden.py`, `test_piece_route.py`, `test_html_detection.py`, `test_join_runner.py`, `test_split_routes.py`, `test_split_limits.py`, `test_plan.py`, `test_formatting.py`, `test_plan_route.py`, `test_cost_headers_routes.py`, `test_html_texts_time.py`, `split_request_corpus.py`?**
  _High betweenness centrality (0.027) - this node is a cross-community bridge._
- **Are the 21 inferred relationships involving `Reply` (e.g. with `test_a_line_that_a_tagged_answer_dropped_is_not_lost()` and `test_a_numbered_list_with_refused_tags_costs_no_more_calls()`) actually correct?**
  _`Reply` has 21 INFERRED edges - model-reasoned connections that need verification._
- **What connects `ltbridge`, `ltbridge-frontend`, `./tsconfig.json` to the rest of the system?**
  _9 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `fire_both` be split into smaller, more focused modules?**
  _Cohesion score 0.08048289738430583 - nodes in this community are weakly interconnected._
- **Why does `Reply` connect `Reply` to `test_split_requests_golden.py`, `FakeEngine`, `test_piece_route.py`, `test_added_tags_runner.py`, `test_formatting.py`, `typing`, `test_join_runner.py`, `test_plan_route.py`, `test_piece_runner.py`, `test_split_routes.py`, `test_split_runner_fixes.py`, `test_split_limits.py`, `test_malformed_source.py`, `runner.py`, `test_cost_headers_routes.py`, `test_html_texts_runner.py`, `_unit_engine`?**
  _High betweenness centrality (0.024) - this node is a cross-community bridge._
- **Are the 51 inferred relationships involving `FakeEngine` (e.g. with `test_a_line_that_a_tagged_answer_dropped_is_not_lost()` and `test_a_numbered_list_with_refused_tags_costs_no_more_calls()`) actually correct?**
  _`FakeEngine` has 51 INFERRED edges - model-reasoned connections that need verification._
- **Should `_parse_translate_payload` be split into smaller, more focused modules?**
  _Cohesion score 0.11822660098522167 - nodes in this community are weakly interconnected._