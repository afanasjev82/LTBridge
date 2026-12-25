# Graph Report - LTBridge  (2026-12-25)

## Corpus Check
- 273 files · ~378,126 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 23 file(s) not represented in the graph (top: .woff2 11, (none) 3, .ico 2)

## Summary
- 6364 nodes · 17502 edges · 196 communities (178 shown, 18 thin omitted)
- Extraction: 92% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 1431 edges (avg confidence: 0.89)
- Token cost: 367,399 input · 0 output

## Graph Freshness
- Built from commit: `bcca3ad0`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- fire_both
- routes.py
- json
- Mock Bench & Prompt
- app.py
- .from_env
- LLMClient
- api.ts
- index-D4c35PxK.js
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
- Reply
- Real-vLLM benchmark — Rust-free tree (2026-08-15)
- page.ts
- Segment
- run
- createController
- runner.py
- html_tree.py
- test_plan_route.py
- text_cut.py
- s
- pytest
- i
- test_optional.py
- Package Metadata
- t
- FakeEngine
- test_html_cut.py
- check_structure
- sl
- html_cut.py
- test_prompt.py
- CheckRules
- Nd
- main.tsx
- tr
- test_added_tags_runner.py
- test_script_text.py
- typing
- test_split_runner_fixes.py
- release_version.py
- test_piece_runner.py
- fixtures.ts
- config.py
- test_html_tree.py
- test_malformed_source.py
- test_engine_info.py
- Panel.tsx
- test_html_texts_runner.py
- PromptBuilder
- test_added_tags.py
- package.json
- test_html_texts_fix_wave.py
- runner.ts
- respond_with_grace
- real.spec.ts
- controller.ts
- test_cost_headers_core.py
- stub_engine.py
- test_llm_client_complete.py
- test_fence.py
- script_text.py
- test_piece_route.py
- test_html_detection.py
- with
- test_prices.py
- re
- whatlang.py
- check_graph.py
- test_build_page.py
- test_join_runner.py
- smoke_wheels.py
- test_split_routes.py
- test_stats_headers_core.py
- test_observer.py
- run_html
- test_split_limits.py
- Config
- test_split_lossless_property.py
- join.test.ts
- test_streaming_cancel.py
- prices.py
- test_text_scripts.py
- test_plan.py
- pl
- controller.test.ts
- publish
- test_publish_release.py
- test_text_cut.py
- argparse
- fix_scripts
- engine.py
- co
- test_split_requests_golden.py
- test_html_attrs.py
- PromptBuilder
- EngineInfo
- source.spec.ts
- notices.mjs
- CostTally
- Cost headers (cost protocol version 1)
- test_formatting.py
- files.ts
- frame
- TranslateStats
- changelog.py
- wrapper_page
- test_bridge_info.py
- parametrize
- test_main_passes_the_flag
- publish_release.py
- test_cost_headers_routes.py
- batches
- test_html_texts_time.py
- create_app
- map_llm_failure
- test_response_key_order.py
- split_request_corpus.py
- LTBridge
- test_llm_client_cost.py
- answer_lines
- files.spec.ts
- compilerOptions
- sweep_detection_parity.py
- test_workflows.py
- test_no_language_code.py
- one_cost
- cost_headers.py
- value_ok
- Changelog
- test_config_prices.py
- call_cost
- exception_handlers
- unit
- stats_headers.py
- test_the_start_gives_the_flag_to_the_server
- test_llm_client_reasoning.py
- test_release_files.py
- build_page.py
- test_release_command.py
- Price
- ci.yml
- pathlib
- dump_split_requests.py
- test_whatlang_port.py
- Request statistics in response headers (protocol version 1)
- Per-round tables
- long.spec.ts
- release.md
- Bridge API: plan, piece and info
- test_the_off_words_read_as_off
- test_metrics_endpoint.py
- test_static_cache.py
- biome.json
- states.spec.ts
- frame.spec.ts
- Real-vLLM benchmark — dedicated engine box (2026-08-15, authoritative)
- @playwright/test
- scripts
- test_errors_split.py
- split_lines
- valid_pair
- notices.test.ts
- tsconfig.node.json
- test_attribute_answer_that_breaks_the_join_is_taken_back
- Response
- whole_ms
- paragraphs
- test_html_texts_off_sends_the_requests_of_today
- Reply
- _pair
- LTBridge
- check_structure
- backend/README.md

## God Nodes (most connected - your core abstractions)
1. `Reply` - 290 edges
2. `FakeEngine` - 288 edges
3. `run()` - 228 edges
4. `fake_translate()` - 157 edges
5. `t()` - 144 edges
6. `i()` - 126 edges
7. `r()` - 123 edges
8. `Config` - 121 edges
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

## Communities (196 total, 18 thin omitted)

### Community 0 - "fire_both"
Cohesion: 0.07
Nodes (47): ServerPair, assert_parity(), _fire(), fire_both(), last_payload(), _snap(), Snapshot, with_text_label() (+39 more)

### Community 1 - "routes.py"
Cohesion: 0.04
Nodes (27): DetectionResult, _kept_texts(), Piece, Plan, Sizing, _whole(), PlanPlace, PlanQueue (+19 more)

### Community 2 - "json"
Cohesion: 0.08
Nodes (24): _byte_offset(), byte_position(), _closed_string_end(), empty_choices(), _enclosing_container(), field_spans(), _first_invalid_utf8(), invalid_utf8_error() (+16 more)

### Community 3 - "Mock Bench & Prompt"
Cohesion: 0.09
Nodes (21): _arm_rows(), b1(), b2(), bench_c1(), bench_c32(), bench_c8(), _launch_mock(), main() (+13 more)

### Community 4 - "app.py"
Cohesion: 0.07
Nodes (13): build_llm_client(), boundary_app(), _cache_control(), _guess_mime(), _method_not_allowed_asgi_response(), _not_found_asgi_response(), _NotFoundResponse, _resolve_static_path() (+5 more)

### Community 5 - ".from_env"
Cohesion: 0.09
Nodes (23): env_flag(), split_flag(), _build_parser(), clean_ltbridge_env(), test_an_unknown_html_switch_value_gives_off_with_one_warning(), test_an_unset_html_texts_variable_gives_on(), test_bad_split_numbers_are_normalised(), test_blank_or_bad_split_number_gives_the_default() (+15 more)

### Community 6 - "LLMClient"
Cohesion: 0.06
Nodes (12): bad_response(), _bounded_timeout(), cap(), _count(), _detail(), _is_valid_completion_shape(), LLMClient, _parse_error() (+4 more)

### Community 7 - "api.ts"
Cohesion: 0.05
Nodes (67): createFake(), answer(), info(), placeOf(), plan(), translate(), FakeOptions, fakeTranslate() (+59 more)

### Community 8 - "index-D4c35PxK.js"
Cohesion: 0.03
Nodes (92): acquire(), Ae(), ah(), ap(), Ar(), at(), bh(), bn() (+84 more)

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
Nodes (21): free_port(), _launch_py(), _launch_rust(), make_pair(), _make(), MockControl, pair(), _py_env() (+13 more)

### Community 13 - "respond_with_stats"
Cohesion: 0.05
Nodes (20): Builder, FakeReceive, _short_periods(), test_a_builder_that_raises_does_not_lose_the_answer(), test_a_cancel_after_the_result_does_not_lose_the_response(), __call__(), test_a_message_that_is_not_a_disconnect_does_not_cancel(), test_a_receive_that_never_blocks_does_not_stop_the_loop() (+12 more)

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
Cohesion: 0.16
Nodes (15): _build_report(), _derived_table(), _env_lines(), _load_results(), main(), _measure_arms(), _median_arm(), _median_table() (+7 more)

### Community 18 - "subprocess"
Cohesion: 0.11
Nodes (15): _checkout_and_pull(), _gitdir_pointer(), main(), resolve_head(), run(), _self_heal_worktree(), try_run(), _worktree_usable() (+7 more)

### Community 19 - "Reply"
Cohesion: 0.05
Nodes (52): RunResult, run(), _add_closers(), _and_or_reply(), assert_nothing_hidden(), assert_stopped(), letter_run(), long_text() (+44 more)

### Community 20 - "Real-vLLM benchmark — Rust-free tree (2026-08-15)"
Cohesion: 0.22
Nodes (9): Comparison vs. mock-sweep expectations, Environment, Median summary per C (median of round 1 + round 2 — the authoritative numbers), Per-cell results (both rounds), Real-vLLM benchmark — Rust-free tree (2026-08-15), Round 1 (rust-first per cell-pair), Round 2 (py-first per cell-pair), Surprises (+1 more)

### Community 21 - "page.ts"
Cohesion: 0.04
Nodes (110): dependencies, @base-ui/react@1.9.0, react@19.3.1, react-dom@19.3.1, canRetryPlan(), isAnswered(), keyMessageOf(), messageOf() (+102 more)

### Community 22 - "Segment"
Cohesion: 0.04
Nodes (21): Part, render_answer(), _run_edges(), Segment, sent_text(), as_source(), Deferred, rendered() (+13 more)

### Community 23 - "run"
Cohesion: 0.06
Nodes (53): count_paragraphs(), make_job(), make_info(), test_no_answer_gives_none(), Clock, config(), drop_last_paragraph_of(), first_time() (+45 more)

### Community 24 - "createController"
Cohesion: 0.11
Nodes (44): bomOf(), causeOf(), createController(), askPlan(), boot(), change(), droppedNow(), endUndoClear() (+36 more)

### Community 25 - "runner.py"
Cohesion: 0.05
Nodes (24): is_request_fault(), _build_languages(), get_language_by_code(), Language, output_cap(), by_stretch(), first_cut(), structure_applies() (+16 more)

### Community 26 - "html_tree.py"
Cohesion: 0.03
Nodes (48): _mended_tags_fail(), _new_attributes_fail(), Attr, attr_value(), _charref(), _keyword(), plain_text(), start_tags() (+40 more)

### Community 27 - "test_plan_route.py"
Cohesion: 0.06
Nodes (45): _app(), _config(), gate(), _Gate, _hold_one_plan(), _html_document(), _long(), _multipart() (+37 more)

### Community 28 - "text_cut.py"
Cohesion: 0.07
Nodes (20): _span_units(), atoms(), cut(), _between_phrases(), _char_cuts(), _copy_letterless_lines(), _cut_boundary(), _ends_sentence() (+12 more)

### Community 29 - "s"
Cohesion: 0.06
Nodes (86): af(), Au(), bl(), l(), bu(), c(), _c(), cf() (+78 more)

### Community 30 - "pytest"
Cohesion: 0.09
Nodes (22): LlmError, main(), test_show(), test_show_empty_section_is_missing(), test_run_segments_refuses_a_missing_cut_list(), _client(), _client_returning(), _RaisingClient (+14 more)

### Community 31 - "i"
Cohesion: 0.06
Nodes (75): am(), b(), Bf(), bm(), D(), dm(), ei(), en() (+67 more)

### Community 32 - "test_optional.py"
Cohesion: 0.11
Nodes (22): AttrSlot, defer(), test_a_deferred_without_values_renders_as_its_source(), test_as_source_gives_every_deferred_part_as_its_source(), test_defer_gives_a_json_slot_for_a_json_ld_script_and_reads_its_type_decoded(), test_defer_gives_no_script_slot_unless_script_texts_are_on(), test_defer_gives_no_slot_for_a_script_body_without_a_letter(), test_defer_gives_no_slot_for_a_script_of_another_type() (+14 more)

### Community 34 - "t"
Cohesion: 0.06
Nodes (74): ac(), as(), bc(), bs(), bt(), cm(), Cp(), cs() (+66 more)

### Community 35 - "FakeEngine"
Cohesion: 0.05
Nodes (41): post_app(), post_translate(), test_runner_calls_the_shared_function(), _latin_sentences(), test_on_with_passing_answer_equals_off(), test_short_html_with_a_script_sends_the_request_of_the_split_off_path(), _body(), _config() (+33 more)

### Community 36 - "test_html_cut.py"
Cohesion: 0.10
Nodes (49): cut_html(), _flat_items(), halve_html(), html_text_runs(), repair_html(), split_opaque(), _tree(), Node (+41 more)

### Community 37 - "check_structure"
Cohesion: 0.06
Nodes (46): check_answer(), _has_alnum(), _para(), test_and_or_from_ascii_to_cyrillic_keeps_the_marker_count(), test_and_or_from_cyrillic_to_ascii_fails_the_stray_rule(), test_answer_adding_an_unclosed_comment_fails_tags(), test_answer_adding_an_unclosed_script_fails_tags(), test_answer_cut_off_before_a_stray_lt_fails() (+38 more)

### Community 38 - "sl"
Cohesion: 0.08
Nodes (65): A(), aa(), al(), a(), e(), i(), n(), t() (+57 more)

### Community 39 - "html_cut.py"
Cohesion: 0.06
Nodes (40): _allowed(), _blocks(), fix(), group(), inner(), _cut_span(), _emit(), close() (+32 more)

### Community 40 - "test_prompt.py"
Cohesion: 0.07
Nodes (40): _explains(), walk(), _is_label_line(), _made_up_line(), _prompt(), test_auto_source_user_prompt(), test_clean_changes_nothing_without_a_target(), test_clean_drops_no_text_around_a_label() (+32 more)

### Community 41 - "CheckRules"
Cohesion: 0.07
Nodes (28): CheckRules, is_malformed(), test_added_script_or_style_on_a_malformed_source_fails(), test_added_script_or_style_on_a_malformed_source_fails_check_answer(), test_added_table_fails(), test_added_tag_in_a_source_with_select_or_datalist_fails(), test_added_tag_in_a_source_with_svg_or_math_fails(), test_added_tag_that_closes_a_stray_passes() (+20 more)

### Community 42 - "Nd"
Cohesion: 0.08
Nodes (54): Ad(), g(), Bd(), Bp(), cc(), cd(), Ci(), ct() (+46 more)

### Community 43 - "main.tsx"
Cohesion: 0.11
Nodes (16): Box, createDraft(), flush(), give(), settle(), show(), setup(), TextOwner (+8 more)

### Community 44 - "tr"
Cohesion: 0.09
Nodes (56): an(), be(), Bi(), Ce(), cn(), De(), dp(), ee() (+48 more)

### Community 45 - "test_added_tags_runner.py"
Cohesion: 0.09
Nodes (24): _always(), _answers(), _is_html(), _messages(), _record(), test_a_cleaned_answer_that_is_too_short_is_refused(), test_a_cleaned_answer_that_lost_a_line_goes_to_the_repair(), test_a_dropped_line_without_letters_is_copied() (+16 more)

### Community 46 - "test_script_text.py"
Cohesion: 0.06
Nodes (25): merge_script(), _piece(), _script(), test_a_division_after_the_property_default_keeps_the_code_of_the_source(), test_a_json_answer_whose_keys_are_translated_keeps_the_source_keys(), test_a_json_answer_with_a_different_frame_gives_the_source(), test_a_json_ld_value_is_taken_only_under_a_listed_key(), test_a_json_result_that_does_not_parse_gives_the_source() (+17 more)

### Community 47 - "typing"
Cohesion: 0.12
Nodes (22): always(), answers(), _attribute_answer(), config(), _prompt(), test_a_fence_in_each_answer_gives_the_source_with_the_mark(), test_a_refused_fence_starts_the_repair(), test_a_source_with_its_own_fence_keeps_it() (+14 more)

### Community 48 - "test_split_runner_fixes.py"
Cohesion: 0.08
Nodes (43): FakeEngine, recorded_chats(), config(), echo(), long_text(), paragraph(), test_count_is_bounded_by_the_deadline(), test_engine_failure_logs_type_and_status_once() (+35 more)

### Community 49 - "release_version.py"
Cohesion: 0.15
Nodes (22): _check_semver(), _git(), last_tag(), _lock_versions(), main(), messages_since(), next_version(), problems() (+14 more)

### Community 50 - "test_piece_runner.py"
Cohesion: 0.07
Nodes (29): ends_open(), _config(), _echo(), _long_piece(), _system(), test_copied_open_end_is_marked_with_the_source(), test_deadline_fills_the_piece(), test_ends_open_table() (+21 more)

### Community 51 - "fixtures.ts"
Cohesion: 0.12
Nodes (28): answerOf(), API_PATHS, Fixtures, groupSizeOf(), inText(), isPhone(), openPanel(), panelButtonOf() (+20 more)

### Community 52 - "config.py"
Cohesion: 0.08
Nodes (12): html_flag(), split_number(), _export_env(), main(), _resolve_model_or_exit(), test_the_default_is_off_and_the_field_is_the_last_one(), test_default(), test_export_round_trip() (+4 more)

### Community 53 - "test_html_tree.py"
Cohesion: 0.06
Nodes (19): _assert_covers(), _reference_raw_close(), _soup(), test_parse_returns_none_for_malformed(), test_quote_not_after_equals_is_ordinary_character(), test_quoted_value_after_equals_hides_gt(), test_raw_bounds_are_none_for_every_token_that_is_not_a_raw_element(), test_raw_bounds_pass_a_closer_whose_tag_meets_a_lt_before_its_gt() (+11 more)

### Community 54 - "test_malformed_source.py"
Cohesion: 0.06
Nodes (26): _attacks(), _marker_cases(), _mend(), _non_bare_cases(), _old_check_structure(), _sample_answers(), _stray_before_start_cases(), test_added_script_or_style_on_a_well_formed_source_fails() (+18 more)

### Community 55 - "test_engine_info.py"
Cohesion: 0.12
Nodes (27): TokenCount, Clock, make(), settle(), StubLLM, test_cancelled_waiter_does_not_cancel_shared_read(), test_concurrent_counts_without_failure_all_call(), test_concurrent_first_requests_share_one_read() (+19 more)

### Community 56 - "Panel.tsx"
Cohesion: 0.06
Nodes (85): isFinishedInPieces(), cacheOf(), CostFigure, costOf(), estimateMs(), Figures, figures(), FINISHED (+77 more)

### Community 57 - "test_html_texts_runner.py"
Cohesion: 0.12
Nodes (19): test_the_optional_phase_ends_at_its_own_limit_and_keeps_the_answers_it_has(), reply(), batch_indexes(), batch_of(), batch_values(), gallery_alts(), gallery_page(), test_attribute_answer_with_quotes_is_escaped_and_the_result_is_valid() (+11 more)

### Community 58 - "PromptBuilder"
Cohesion: 0.11
Nodes (13): budget(), byte_count(), first_call_cap(), fits_by_bytes(), length_retry_cap(), piece_chars(), prompt_share(), unit_cap() (+5 more)

### Community 59 - "test_added_tags.py"
Cohesion: 0.08
Nodes (22): _bare_tag_name(), drop_added_tags(), _visible(), _without_marks(), _answer(), _Browser, test_a_block_tag_between_two_words_leaves_one_line_break(), test_a_bracket_outside_a_tag_is_refused_by_its_own_rule() (+14 more)

### Community 60 - "package.json"
Cohesion: 0.07
Nodes (34): devDependencies, @axe-core/playwright@4.14.1, @biomejs/biome@2.6.10, @fontsource-variable/golos-text@5.3.1, @fontsource-variable/literata@5.3.1, @playwright/test@1.65.2, tailwindcss@4.3.5, @tailwindcss/vite@4.3.5 (+26 more)

### Community 61 - "test_html_texts_fix_wave.py"
Cohesion: 0.17
Nodes (10): _Boom, _raise(), test_an_exception_in_a_script_task_keeps_only_that_script_and_cancels_nothing(), breaks_the_script(), test_an_exception_in_one_batch_task_keeps_only_that_batch_and_cancels_nothing(), breaks_the_second_batch(), test_an_exception_in_the_attribute_path_keeps_the_source_and_serves_the_request(), test_an_exception_in_the_script_merge_keeps_the_source_body() (+2 more)

### Community 62 - "runner.ts"
Cohesion: 0.10
Nodes (38): GONE_STEPS_MS, CLEAN, comparable(), createRunner(), clear(), forget(), halt(), report() (+30 more)

### Community 63 - "respond_with_grace"
Cohesion: 0.07
Nodes (16): _consume(), _encode(), _fallback_chunk(), _heartbeat_stream(), respond_with_grace(), respond_with_stats(), run_while_connected(), _stats_response() (+8 more)

### Community 64 - "real.spec.ts"
Cohesion: 0.13
Nodes (10): runFile(), goOf(), longText(), clickGo(), FILES, LONG, Mode, PARAGRAPHS (+2 more)

### Community 65 - "controller.ts"
Cohesion: 0.05
Nodes (65): BYTES_PIECE_CHARS, CODES, copyMarkup(), DETECTED, fakePlan(), FakeRequest, FakeResponse, LANGUAGES (+57 more)

### Community 66 - "test_cost_headers_core.py"
Cohesion: 0.10
Nodes (17): cost_headers(), _document_block(), examples_digest(), test_builder_config_needs_a_date_of_a_valid_form(), test_builder_full_set_with_a_configured_price(), test_builder_full_set_with_the_price_of_the_engine(), test_builder_hit_headers_of_the_gate(), test_builder_largest_cost_is_sent() (+9 more)

### Community 67 - "stub_engine.py"
Cohesion: 0.10
Nodes (8): chat_answer(), Handler, prompt_text(), State, _prompt_text(), token_count(), unit_text(), test_unit_text_reads_the_text_of_an_auto_and_a_named_source()

### Community 68 - "test_llm_client_complete.py"
Cohesion: 0.10
Nodes (23): HelperCallError, _CapturingClient, _GetOnlyClient, _llm(), _PostOnlyClient, test_complete_errors_match_translate(), test_complete_missing_finish_and_usage_are_none(), test_complete_reports_a_stripped_reasoning_block() (+15 more)

### Community 69 - "test_fence.py"
Cohesion: 0.06
Nodes (41): drop_fence(), has_fence(), _count(), _ends_with_colon(), _has_more_separators(), _is_full(), _is_label(), _is_translation() (+33 more)

### Community 70 - "script_text.py"
Cohesion: 0.09
Nodes (18): _answer_ok(), _comments(), _frame(), _is_key(), _next_token(), _read(), _regex_end(), sentence_like() (+10 more)

### Community 71 - "test_piece_route.py"
Cohesion: 0.10
Nodes (15): _answers(), _config(), _long_text(), _post(), test_fallback_echo_of_a_piece_is_not_polished(), test_forms_cannot_ask(), send(), test_identity_piece_is_not_polished() (+7 more)

### Community 72 - "test_html_detection.py"
Cohesion: 0.11
Nodes (16): strip_markup(), detect_language(), detect_html(), _config(), _detected(), _Stripped, _style_first(), test_a_reference_that_cannot_be_decoded_does_not_fail_the_request() (+8 more)

### Community 73 - "with"
Cohesion: 0.07
Nodes (34): runs-on, steps, timeout-minutes, jobs, build, page-browser, verify, name (+26 more)

### Community 74 - "test_prices.py"
Cohesion: 0.11
Nodes (17): parse_price_table(), PriceTableError, read_price_setting(), _band(), table(), test_a_bad_band_refuses_the_table(), test_a_bad_price_field_refuses_the_table(), test_a_bad_top_level_refuses_the_table() (+9 more)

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
Cohesion: 0.10
Nodes (19): package_version(), _Answer, _clean_environment(), _free_port(), _get(), main(), page_problems(), _run() (+11 more)

### Community 81 - "test_split_routes.py"
Cohesion: 0.13
Nodes (18): _config(), _cutting_engine(), _long_text(), _slow(), _status_400(), test_create_app_registers_translate_metrics_only_when_on(), test_deadline_with_no_unit_passed_serves_q_marked_llm_timeout(), test_disconnect_after_commit_cancels_every_engine_call() (+10 more)

### Community 82 - "test_stats_headers_core.py"
Cohesion: 0.15
Nodes (14): stats_headers(), The worker's Gate, examples_digest(), _number(), test_builder_full_set(), test_builder_minimum(), test_builder_omits_a_bool_count(), test_builder_omits_a_cache_word_it_does_not_know() (+6 more)

### Community 83 - "test_observer.py"
Cohesion: 0.12
Nodes (17): PrometheusTranslateObserver, RaisingObserver, RecordingObserver, _split_records(), _stats(), test_prometheus_observer_counts(), test_prometheus_observer_prefix(), test_publish_calls_observer_once() (+9 more)

### Community 84 - "run_html"
Cohesion: 0.10
Nodes (15): test_a_script_piece_gets_an_answer_cap_of_one_and_a_half_times_its_count(), test_a_script_with_no_string_that_can_be_taken_is_not_sent(), test_scripts_are_not_sent_with_script_texts_off(), cfg(), run_html(), script_page(), script_reply(), reply() (+7 more)

### Community 85 - "test_split_limits.py"
Cohesion: 0.14
Nodes (25): config(), hang_unless(), reply(), long_text(), paragraph(), Recorder, run_with(), test_call_limit_stops_new_calls_and_64th_finishes() (+17 more)

### Community 86 - "Config"
Cohesion: 0.10
Nodes (17): Config, _build_rows(), _fmt_num(), _git(), _git_summary(), _model_row(), _pkg_version(), _render_section() (+9 more)

### Community 87 - "test_split_lossless_property.py"
Cohesion: 0.16
Nodes (14): run_translation(), _block(), _EchoEngine, _has_opaque(), _inline(), _markup(), _one(), _plain() (+6 more)

### Community 88 - "join.test.ts"
Cohesion: 0.07
Nodes (33): result(), done(), openIdbBackend(), wait(), createHistory(), keep(), prune(), save() (+25 more)

### Community 89 - "test_streaming_cancel.py"
Cohesion: 0.05
Nodes (18): _event(), route(), recording_receive(), work(), _config(), _post_translate(), _SlowFailingUpstream, test_fallback_hook_body_is_served_with_exception_and_elapsed() (+10 more)

### Community 90 - "prices.py"
Cohesion: 0.09
Nodes (22): Band, _band(), cost_arguments(), engine_price(), is_calendar_date(), _is_int(), is_rate(), _is_zero_member() (+14 more)

### Community 91 - "test_text_scripts.py"
Cohesion: 0.05
Nodes (35): _last_char(), space_between(), _stands_without_space(), with_spaces(), _char_amount(), _in_ranges(), is_no_space(), text_amount() (+27 more)

### Community 92 - "test_plan.py"
Cohesion: 0.06
Nodes (42): build_plan(), too_long(), _pieces(), utf16_len(), test_the_plan_of_a_text_with_a_huge_reference(), _config(), _counted(), _joined_copies() (+34 more)

### Community 93 - "pl"
Cohesion: 0.14
Nodes (27): cl(), em(), M(), Me(), i(), n(), r(), N() (+19 more)

### Community 94 - "controller.test.ts"
Cohesion: 0.10
Nodes (28): AppState, Deps, App, bodies(), changed(), Drop, Fake, FILLER (+20 more)

### Community 95 - "publish"
Cohesion: 0.07
Nodes (29): uses, concurrency, cancel-in-progress, group, GH_REPO, GH_TOKEN, jobs, checks (+21 more)

### Community 96 - "test_publish_release.py"
Cohesion: 0.21
Nodes (17): _asset(), _bad_assets(), FakeGh, _files(), _release_dir(), test_a_rehearsal_stays_a_draft(), test_a_release_that_is_not_a_draft_after_create_is_not_edited(), test_a_release_that_is_still_a_draft_after_the_edit_is_an_error() (+9 more)

### Community 97 - "test_text_cut.py"
Cohesion: 0.05
Nodes (97): has_letters(), cut_text(), halve_text(), is_one_sentence(), repair_text(), _bad_boundary(), _best_ms(), _boundaries() (+89 more)

### Community 98 - "argparse"
Cohesion: 0.19
Nodes (12): local_files(), _folder_files(), main(), _metadata_version(), page_in_wheel(), _page_problems(), _sha256(), _sum_targets() (+4 more)

### Community 99 - "fix_scripts"
Cohesion: 0.07
Nodes (14): fix_scripts(), test_fix_scripts_gives_none_when_a_key_group_leaves_two_scripts_without_a_pair(), test_fix_scripts_gives_none_when_a_translation_equals_the_body_of_another_script(), test_fix_scripts_gives_none_when_the_answer_adds_a_script_of_a_new_start_tag(), test_fix_scripts_gives_none_when_the_numbers_of_scripts_differ(), test_fix_scripts_gives_none_when_the_start_tag_of_a_script_changed(), test_fix_scripts_merges_the_javascript_body_and_keeps_the_template_body(), test_fix_scripts_never_merges_a_script_of_no_known_kind() (+6 more)

### Community 100 - "engine.py"
Cohesion: 0.17
Nodes (11): ModelInfo, Clock, make(), settle(), StubLLM, test_a_failed_read_keeps_the_last_price_and_holds(), test_a_fresh_price_is_not_read_again(), test_a_limit_from_tokenize_does_not_make_the_price_younger() (+3 more)

### Community 101 - "co"
Cohesion: 0.21
Nodes (27): Ai(), ao(), co(), a(), c(), d(), f(), g() (+19 more)

### Community 102 - "test_split_requests_golden.py"
Cohesion: 0.09
Nodes (9): _dump_script(), _is_plain_text_request(), _load(), _output_limit(), test_the_dump_script_refuses_a_package_version_other_than_0_2_1(), test_the_dump_script_refuses_to_write_over_an_existing_file_without_force(), test_the_fixture_holds_the_recorded_bytes_of_v0_2_1(), test_visible_text_requests_are_the_requests_of_v0_2_1() (+1 more)

### Community 103 - "test_html_attrs.py"
Cohesion: 0.07
Nodes (23): _mended_attrs_fail(), protected_attrs(), _entry(), _read(), test_a_script_or_style_start_tag_with_no_attribute_gives_an_entry_by_its_browser_name(), test_a_text_attribute_with_only_whitespace_gives_no_name(), test_a_value_counts_decoded(), test_an_attribute_with_no_value_counts_with_an_empty_value_and_repeats_count() (+15 more)

### Community 104 - "PromptBuilder"
Cohesion: 0.10
Nodes (11): fallback_reason(), utc_now(), Prompt, PromptBuilder, Completion, count(), translate(), _on_fallback() (+3 more)

### Community 105 - "EngineInfo"
Cohesion: 0.11
Nodes (5): EngineInfo, _is_pool_timeout(), _usable_limit(), test_client_without_helper_methods_never_raises(), test_a_client_without_read_model_info_gives_no_price()

### Community 106 - "source.spec.ts"
Cohesion: 0.09
Nodes (20): choose(), boxOf(), buttonOf(), paste(), run(), type(), choose(), choose() (+12 more)

### Community 107 - "notices.mjs"
Cohesion: 0.08
Nodes (23): folderOf(), head, LICENCE_FILES, licenceOf(), OUT, readJson(), ROOTS, RULE (+15 more)

### Community 108 - "CostTally"
Cohesion: 0.15
Nodes (9): Cost, CostTally, test_case_free_price(), test_case_no_price(), test_case_one_answer_without_usage(), test_case_round_one_time(), test_case_two_currencies(), test_cost_arguments_rule_6_and_the_token_pair() (+1 more)

### Community 109 - "Cost headers (cost protocol version 1)"
Cohesion: 0.10
Nodes (21): A remote engine with a configured price, A vLLM engine with the price of the engine, Compatibility, Computation cases, Configuration, Cost headers (cost protocol version 1), Decisions and rulings, GET /bridge/info (+13 more)

### Community 110 - "test_formatting.py"
Cohesion: 0.15
Nodes (10): finish(), improve_formatting(), _answers(), _body(), _config(), test_the_answer_stays_as_the_engine_wrote_it(), test_the_echo_of_the_text_is_the_stripped_text(), test_the_join_check_reads_the_text_as_served() (+2 more)

### Community 111 - "files.ts"
Cohesion: 0.11
Nodes (26): declaredBy(), lookOf(), askFor(), attributesOf(), badCharacters(), declaredEncoding(), decodeAs(), downloadBom() (+18 more)

### Community 112 - "frame"
Cohesion: 0.08
Nodes (12): frame(), test_a_body_that_holds_the_html_close_comment_is_not_read(), test_a_division_after_a_word_a_number_or_a_bracket_is_read(), test_a_line_comment_and_a_regular_expression_end_at_u2028_and_u2029(), test_a_slash_after_a_word_of_the_list_that_follows_a_dot_is_a_division(), test_a_slash_after_a_word_of_the_list_with_no_dot_still_starts_a_regular_expression(), test_a_slash_after_the_word_default_starts_a_regular_expression(), test_an_unterminated_string_or_comment_gives_the_source() (+4 more)

### Community 113 - "TranslateStats"
Cohesion: 0.13
Nodes (7): publish(), _render_checks(), TranslateObserver, TranslateStats, Embedding LTBridge in another Litestar app, _Keep, Recorder

### Community 114 - "changelog.py"
Cohesion: 0.15
Nodes (10): add(), _join(), _line(), main(), _read(), render(), show(), _split() (+2 more)

### Community 115 - "wrapper_page"
Cohesion: 0.12
Nodes (11): test_a_request_text_that_holds_the_think_end_tag_is_never_sent(), test_a_template_value_in_a_text_attribute_is_never_sent(), test_a_value_with_a_tab_is_not_sent_and_the_other_values_of_its_batch_are(), test_each_attribute_gets_its_own_translation_from_an_honest_numbered_answer(), test_no_optional_request_when_the_join_of_the_visible_text_fails(), attr(), test_attribute_answer_with_markup_keeps_the_source_of_the_batch(), reply() (+3 more)

### Community 116 - "test_bridge_info.py"
Cohesion: 0.16
Nodes (11): translate_app(), _answer(), _client(), _config(), test_info_body(), test_info_engine_down(), test_info_model_id_is_always_a_string(), test_info_needs_no_key() (+3 more)

### Community 117 - "parametrize"
Cohesion: 0.09
Nodes (11): test_a_blank_short_or_control_answer_string_is_not_taken(), test_a_message_string_is_still_taken(), test_a_string_that_page_code_reads_is_never_taken(), test_an_answer_string_with_a_backslash_not_before_its_quote_is_not_taken(), test_fix_scripts_gives_none_when_a_shared_frame_is_left_after_the_unique_frames(), test_fix_scripts_pairs_by_unique_frame_only_when_the_answer_side_is_unique_too(), test_fix_scripts_pairs_moved_scripts_by_proof_and_not_by_position(), test_fix_scripts_pairs_three_equal_untouched_scripts_of_one_start_tag() (+3 more)

### Community 118 - "test_main_passes_the_flag"
Cohesion: 0.14
Nodes (6): clean_ltbridge_env(), test_bad_env_value_gives_default_and_one_warning(), test_cli_flag(), test_env_values(), test_main_passes_the_flag(), test_negative_gives_default_and_one_warning()

### Community 119 - "publish_release.py"
Cohesion: 0.22
Nodes (10): _asset_problems(), _json(), main(), publish(), _read(), ReleaseError, run_gh(), _sha256() (+2 more)

### Community 120 - "test_cost_headers_routes.py"
Cohesion: 0.07
Nodes (33): _ask(), _config(), family(), _info(), _long_text(), _PricingSeq, _run_cut(), _saturday() (+25 more)

### Community 121 - "batches"
Cohesion: 0.14
Nodes (10): batch_text(), batches(), ok(), test_a_batch_ends_before_it_passes_the_character_limit(), test_a_batch_ends_before_it_passes_the_value_limit(), test_batch_text_numbers_two_or_more_values_and_sends_one_value_alone(), test_batches_count_the_numbers_and_the_bytes_and_never_drop_a_value_that_fits_alone(), test_batches_keep_the_limit_of_twenty_values_with_a_byte_test() (+2 more)

### Community 122 - "test_html_texts_time.py"
Cohesion: 0.16
Nodes (10): _attr_tags(), _count_passes(), _document(), _request_passes(), _short_page(), test_a_text_of_twice_the_length_makes_the_same_number_of_tokenizer_passes(), test_fix_scripts_tokenizes_the_source_and_the_answer_one_time_each(), test_one_short_html_request_makes_a_fixed_number_of_tokenizer_passes() (+2 more)

### Community 123 - "create_app"
Cohesion: 0.13
Nodes (12): app_factory(), create_app(), __call__(), send_with_metrics(), __init__(), lifespan(), _routed(), boundary() (+4 more)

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

### Community 129 - "answer_lines"
Cohesion: 0.14
Nodes (8): answer_lines(), _multiline(), _numbered_lines(), _same_text(), test_answer_lines_apply_the_value_rules_to_a_lone_value(), test_answer_lines_needs_one_line_for_each_value_of_any_other_batch(), test_answer_lines_take_each_numbered_line_in_order(), test_answer_lines_takes_the_whole_answer_of_a_lone_value_with_a_line_break()

### Community 130 - "files.spec.ts"
Cohesion: 0.13
Nodes (10): cardOf(), CRLF, encodingOf(), HTML, PAGE, questionOf(), Saves, toastOf() (+2 more)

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
Cohesion: 0.14
Nodes (17): at(), flat(), one_cost(), price(), test_a_huge_count_is_not_exact_and_gives_no_cost(), test_case_band_start_and_band_end(), test_case_cached_needed(), test_case_cached_too_large_is_not_known() (+9 more)

### Community 136 - "cost_headers.py"
Cohesion: 0.18
Nodes (6): valid_currency(), valid_date(), valid_pair(), _whole(), test_each_set_kept_part_has_only_valid_family_pairs(), test_valid_pair_refuses_values_that_are_not_strings()

### Community 137 - "value_ok"
Cohesion: 0.15
Nodes (6): value_ok(), test_answer_lines_refuse_a_batch_whose_lines_do_not_keep_their_numbers_or_rules(), test_answer_lines_refuse_a_numbered_batch_that_gives_two_values_the_same_text(), test_defer_does_not_send_a_value_that_is_not_plain_text(), test_defer_gives_no_slot_for_a_script_with_no_string_that_can_be_taken(), test_value_ok_takes_an_answer_only_by_the_value_rules()

### Community 138 - "Changelog"
Cohesion: 0.11
Nodes (17): 0.4.1 - 2026-12-11, 0.5.0 - 2026-12-18, 0.5.1 - 2026-12-19, 0.6.0 - 2026-12-19, 0.6.1 - 2026-12-21, 0.6.2 - 2026-12-23, 0.6.3 - 2026-12-23, Added (+9 more)

### Community 139 - "test_config_prices.py"
Cohesion: 0.18
Nodes (4): clean_ltbridge_env(), test_cli_flag_wins_over_the_variable(), test_env_value(), test_main_passes_the_flag()

### Community 141 - "exception_handlers"
Cohesion: 0.26
Nodes (5): exception_handlers(), _llm_error_handler(), _method_not_allowed_handler(), _not_found_handler(), test_exception_handlers_mapping_has_the_three_types()

### Community 142 - "unit"
Cohesion: 0.25
Nodes (8): edge_split(), unit(), test_edge_split_core_without_letters_is_copied(), test_edge_split_covers_text(), test_edge_split_parts_join_to_source(), test_edge_split_whitespace_only_and_empty(), test_render_answer_strips_edges(), test_unit_without_letters_is_copied()

### Community 143 - "stats_headers.py"
Cohesion: 0.20
Nodes (5): asked(), model_value(), _number(), test_asked_only_for_the_exact_one(), test_model_value_replaces_cuts_and_omits()

### Community 144 - "test_the_start_gives_the_flag_to_the_server"
Cohesion: 0.13
Nodes (6): clean_ltbridge_env(), test_export_env_round_trips_through_from_env(), test_the_flags_override_the_variable(), test_the_start_gives_the_flag_to_the_server(), __init__(), test_the_variable_follows_the_rules_of_the_html_switches()

### Community 145 - "test_llm_client_reasoning.py"
Cohesion: 0.18
Nodes (10): _CapturingClient, _client(), test_build_llm_client_forwards_reasoning_effort_from_config(), test_content_without_reasoning_is_returned_unchanged(), test_leading_think_block_is_stripped(), test_leading_whitespace_before_think_block_is_tolerated(), test_orphan_closing_tag_strips_everything_before_it(), test_reasoning_effort_omitted_by_default() (+2 more)

### Community 146 - "test_release_files.py"
Cohesion: 0.33
Nodes (12): _static(), test_a_wheel_of_another_version_is_a_problem(), test_a_wheel_with_an_older_page_is_a_problem(), test_a_wheel_without_the_page_is_a_problem(), test_command_line_check_and_sums(), test_good_wheels_have_no_problem(), test_page_in_wheel(), test_sums_problems_without_a_sums_file() (+4 more)

### Community 147 - "build_page.py"
Cohesion: 0.23
Nodes (7): _build(), differences(), docker_command(), main(), _names(), page_problems(), _run()

### Community 148 - "test_release_command.py"
Cohesion: 0.24
Nodes (11): _as_local(), _section(), _tag_only_lines(), test_changelog_show_comes_after_the_hand_edit(), test_each_kind_of_e2e_skip_is_named_in_the_command(), test_each_tag_only_check_runs_before_the_tag(), test_master_is_pushed_before_the_tag(), test_pnpm_e2e_does_not_run_e2e_real() (+3 more)

### Community 149 - "Price"
Cohesion: 0.23
Nodes (3): Price, PriceTable, Pricing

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

### Community 156 - "long.spec.ts"
Cohesion: 0.12
Nodes (13): bannerOf(), install(), PIECES, platesIn(), test, watch(), FILE, WORDS (+5 more)

### Community 157 - "release.md"
Cohesion: 0.18
Nodes (10): 1. Guard, 2. Tests, 3. The page, 4. The version, 5. The graph, 6. The release commit and the tag, 7. The push, 8. The approval (+2 more)

### Community 158 - "Bridge API: plan, piece and info"
Cohesion: 0.18
Nodes (10): Bridge API: plan, piece and info, Errors, GET /bridge/info, How a client joins the pieces, Known differences from one request, Modes, Pieces, POST /translate_plan (+2 more)

### Community 159 - "test_the_off_words_read_as_off"
Cohesion: 0.20
Nodes (4): clean_ltbridge_env(), test_the_flags_override_the_variable(), test_the_off_words_read_as_off(), test_unset_empty_and_unknown_values_read_as_on()

### Community 160 - "test_metrics_endpoint.py"
Cohesion: 0.33
Nodes (6): _client(), _counter_value(), test_metrics_endpoint_present(), test_translate_is_counted_exactly_once(), test_unknown_path_404_is_counted_with_bounded_sentinel_label(), test_wrong_method_405_is_counted_with_bounded_sentinel_label()

### Community 162 - "test_static_cache.py"
Cohesion: 0.24
Nodes (7): test_404_and_405_have_no_cache_control(), test_alias_form_gets_the_same_header(), test_index_is_no_cache(), test_other_files_have_no_cache_control(), test_real_package_index(), test_ui_files_are_immutable(), test_woff2_type()

### Community 163 - "biome.json"
Cohesion: 0.20
Nodes (9): css, parser, files, includes, formatter, indentStyle, lineWidth, tailwindDirectives (+1 more)

### Community 164 - "states.spec.ts"
Cohesion: 0.12
Nodes (13): Fake, open(), openPage(), TEXT, keyOf(), useKey(), windowOf(), expectTabReachesAll() (+5 more)

### Community 165 - "frame.spec.ts"
Cohesion: 0.25
Nodes (4): QUIET_MS, TEST_ERROR, expectOneLine(), toolsOf()

### Community 166 - "Real-vLLM benchmark — dedicated engine box (2026-08-15, authoritative)"
Cohesion: 0.25
Nodes (8): Comparison against the local-3090 (contended) run — the headline question, Median summary per C (authoritative numbers), Per-cell results (both rounds), Real-vLLM benchmark — dedicated engine box (2026-08-15, authoritative), Round 1 (rust-first per cell-pair), Round 2 (py-first per cell-pair; C=16 is the post-re-run value — see above), Token-volume fairness, What changed vs. the local-3090 run — and what didn't

### Community 167 - "@playwright/test"
Cohesion: 0.33
Nodes (4): desktop, looks, phone, @playwright/test

### Community 168 - "scripts"
Cohesion: 0.25
Nodes (8): scripts, build, build:release, dev, e2e, e2e:real, lint, test

### Community 169 - "test_errors_split.py"
Cohesion: 0.32
Nodes (3): test_is_request_fault_by_upstream_status(), test_is_request_fault_false_for_engine_failures(), test_other_errors_carry_no_upstream_status()

### Community 170 - "split_lines"
Cohesion: 0.50
Nodes (3): split_lines(), test_split_lines_gives_none_for_a_lost_or_an_empty_line(), test_split_lines_gives_the_stripped_lines_of_an_answer()

### Community 171 - "valid_pair"
Cohesion: 0.33
Nodes (4): valid_pair(), test_each_fail_example_is_not_valid(), test_each_pass_example_is_valid(), test_valid_pair_is_total_for_a_value_that_is_not_a_str()

### Community 172 - "notices.test.ts"
Cohesion: 0.38
Nodes (6): all, LOCK, NOTICES, runtimePackages(), unquote(), withoutPeers()

### Community 173 - "tsconfig.node.json"
Cohesion: 0.29
Nodes (6): compilerOptions, types, exclude, extends, include, ./tsconfig.json

### Community 174 - "test_attribute_answer_that_breaks_the_join_is_taken_back"
Cohesion: 0.33
Nodes (3): test_attribute_answer_that_breaks_the_join_is_taken_back(), broken(), test_script_answer_that_breaks_the_join_is_taken_back()

### Community 175 - "Response"
Cohesion: 0.50
Nodes (4): Exact values, Response, Rules, The builder

### Community 176 - "whole_ms"
Cohesion: 0.33
Nodes (5): whole_ms(), _elapsed_ms(), headers_for(), Implementation map, test_whole_ms_floors_and_never_goes_negative()

### Community 180 - "Reply"
Cohesion: 0.03
Nodes (105): count_lines(), _normalise(), fake_translate(), Reply, _tagging_engine(), reply(), test_a_dropped_last_line_after_two_paragraphs_is_copied(), test_a_line_that_a_tagged_answer_dropped_is_not_lost() (+97 more)

### Community 181 - "_pair"
Cohesion: 0.40
Nodes (3): _pair(), frame_of(), _Script

### Community 182 - "LTBridge"
Cohesion: 0.40
Nodes (4): Ask the graph first, LTBridge, Rules of the owner, Tests

### Community 185 - "check_structure"
Cohesion: 0.07
Nodes (19): check_structure(), hidden_at_join(), test_answer_adding_an_unclosed_attribute_and_closing_tag_fails_tags_once(), test_check_structure_subset(), test_hidden_at_join(), test_html_empty_and_short_count_visible_text_only(), test_joined_marker_rule_fails_an_added_marker(), test_joined_marker_rule_passes_a_marker_a_text_run_repair_escaped() (+11 more)

## Knowledge Gaps
- **9 isolated node(s):** `ltbridge`, `ltbridge-frontend`, `./tsconfig.json`, `#char-count / #char-limit counter`, `#detected-lang indicator` (+4 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 2049 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **18 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Reply` connect `Reply` to `Reply`, `run`, `test_plan_route.py`, `FakeEngine`, `test_added_tags_runner.py`, `typing`, `test_split_runner_fixes.py`, `test_piece_runner.py`, `test_malformed_source.py`, `test_html_texts_runner.py`, `test_html_texts_fix_wave.py`, `stub_engine.py`, `test_piece_route.py`, `test_join_runner.py`, `test_split_routes.py`, `run_html`, `test_split_limits.py`, `test_formatting.py`, `wrapper_page`, `test_cost_headers_routes.py`?**
  _High betweenness centrality (0.028) - this node is a cross-community bridge._
- **Are the 21 inferred relationships involving `Reply` (e.g. with `test_a_line_that_a_tagged_answer_dropped_is_not_lost()` and `test_a_numbered_list_with_refused_tags_costs_no_more_calls()`) actually correct?**
  _`Reply` has 21 INFERRED edges - model-reasoned connections that need verification._
- **What connects `ltbridge`, `ltbridge-frontend`, `./tsconfig.json` to the rest of the system?**
  _9 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `fire_both` be split into smaller, more focused modules?**
  _Cohesion score 0.06851851851851852 - nodes in this community are weakly interconnected._
- **Why does `FakeEngine` connect `test_split_runner_fixes.py` to `Reply`, `run`, `test_plan_route.py`, `FakeEngine`, `test_added_tags_runner.py`, `typing`, `test_piece_runner.py`, `Reply`, `test_malformed_source.py`, `test_html_texts_runner.py`, `test_html_texts_fix_wave.py`, `stub_engine.py`, `test_piece_route.py`, `test_html_detection.py`, `test_join_runner.py`, `test_split_routes.py`, `run_html`, `test_split_limits.py`, `test_plan.py`, `test_formatting.py`, `wrapper_page`, `test_bridge_info.py`, `test_cost_headers_routes.py`, `test_html_texts_time.py`, `split_request_corpus.py`?**
  _High betweenness centrality (0.021) - this node is a cross-community bridge._
- **Are the 51 inferred relationships involving `FakeEngine` (e.g. with `test_a_line_that_a_tagged_answer_dropped_is_not_lost()` and `test_a_numbered_list_with_refused_tags_costs_no_more_calls()`) actually correct?**
  _`FakeEngine` has 51 INFERRED edges - model-reasoned connections that need verification._
- **Should `routes.py` be split into smaller, more focused modules?**
  _Cohesion score 0.04159495123350545 - nodes in this community are weakly interconnected._