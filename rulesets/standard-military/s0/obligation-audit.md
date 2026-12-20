# S0 rules-obligation audit map

> Baseline: `bahamut-2018.3-16`. This is a review-readiness map, not a coverage ledger and not formal admission.

## Formal gate

- Status `blocked`; required `130`; formally covered `0`; frozen obligations `0`.
- Gate issue codes: MISSING_COVERAGE, RULESET_NOT_FROZEN.
- Per-obligation readiness is an audit state only. The existing gate still requires the complete catalog to be frozen and covered; no ready_for_freeze entry changes formal coverage or admits formal experiments.

## Readiness by obligation

- Total `130`; source status `{'ambiguous': 2, 'confirmed': 7, 'not_reviewed': 108, 'partial': 13}`; production status `{'complete': 7, 'missing': 65, 'not_audited': 43, 'partial': 15}`.
- Spec complete `7`; production complete `7`; full-duty evidence entries `7`.
- Readiness counts: `blocked_source=123`, `ready_for_freeze=7`.
- Ready-for-freeze IDs: `mode:eight-player:identity-visibility, mode:eight-player:initial-setup, mode:eight-player:lord-health, mode:eight-player:role-roster, mode:eight-player:terminal-victory, timing:attribute-and-linked-chain, timing:draw-and-deck-recycle`.
- Candidate review map: `62` reviews `deviation_open=1`, `evidence_insufficient=3`, `fixed_deviation=38`, `implementation_missing=1`, `pass_narrow=19`; candidate reviews never promote a partially audited obligation by themselves.
- Cross-obligation blockers: `evidence:no_full_duty_tests=123`, `evidence:no_independent_oracle=123`, `production:missing=65`, `production:not_audited=43`, `production:partial=15`, `source:ambiguous=2`, `source:not_reviewed=108`, `source:partial=13`, `spec_incomplete=123`.

## Groups

| Group | Total | Readiness | Ready IDs | Candidate reviews |
| --- | ---: | --- | --- | ---: |
| `identity-mode` | 6 | blocked_source=1, ready_for_freeze=5 | mode:eight-player:identity-visibility, mode:eight-player:initial-setup, mode:eight-player:lord-health, mode:eight-player:role-roster, mode:eight-player:terminal-victory | 3 |
| `cards-basic-and-tricks` | 21 | blocked_source=21 | — | 6 |
| `cards-equipment` | 22 | blocked_source=22 | — | 5 |
| `reference-generals` | 25 | blocked_source=25 | — | 0 |
| `reference-skills` | 40 | blocked_source=40 | — | 1 |
| `shared-turn-trigger` | 7 | blocked_source=6, ready_for_freeze=1 | timing:draw-and-deck-recycle | 18 |
| `shared-damage-dying-death` | 5 | blocked_source=4, ready_for_freeze=1 | timing:attribute-and-linked-chain | 17 |
| `shared-modifiers-counters` | 4 | blocked_source=4 | — | 10 |

## Ready-for-freeze obligations

| Obligation | Source locator | Production paths | Full-duty tests |
| --- | --- | --- | --- |
| `mode:eight-player:role-roster` | bahamut-2018.3-16 sn=115 A.2（八人身份牌数量表、随机发放身份与座次） | `sgs.rules.identity:validate_role_assignment`<br>`sgs.rules.standard_military.identity:assign_identity_roles`<br>`sgs.rules.standard_military.identity:setup_identity_game` | `tests/test_s0_identity_freeze_evidence.py::test_role_roster_and_lord_health_follow_confirmed_identity_source`<br>`tests/test_s0_identity_mode_evidence.py::test_production_identity_setup_matches_independent_source_constraints`<br>`tests/test_s0_identity_mode_evidence.py::test_identity_setup_counterfactual_mutations_are_rejected_by_same_oracle`<br>`tests/test_identity.py::test_role_assignment_requires_exact_multiset_and_finds_unique_lord` |
| `mode:eight-player:initial-setup` | bahamut-2018.3-16 sn=115 A.2（随机身份与一号位主公）、A.5（四张起始手牌）、A.6（主公先行动） | `sgs.rules.standard_military.identity:setup_identity_game`<br>`sgs.rules.standard_military.identity:_draw_identity_roles`<br>`sgs.rules.identity:validate_role_assignment` | `tests/test_s0_identity_freeze_evidence.py::test_role_assignment_uniform_over_all_40320_choice_sequences_and_rejects_bias`<br>`tests/test_s0_identity_mode_evidence.py::test_production_identity_setup_matches_independent_source_constraints`<br>`tests/test_s0_identity_mode_evidence.py::test_identity_setup_counterfactual_mutations_are_rejected_by_same_oracle`<br>`tests/test_standard_military_identity_setup.py::test_setup_identity_game_deals_roles_shuffles_and_deals_four_cards`<br>`tests/test_standard_military_identity_setup.py::test_setup_identity_random_roles_and_hands_are_seed_deterministic`<br>`tests/test_standard_military_identity_setup.py::test_setup_identity_runs_game_starting_with_lord` |
| `mode:eight-player:lord-health` | bahamut-2018.3-16 sn=115 A.4（玩家数大于4时主公体力牌为武将体力+1） | `sgs.rules.identity:lord_max_health`<br>`sgs.rules.standard_military.identity:assign_identity_roles`<br>`sgs.rules.standard_military.identity:setup_identity_game` | `tests/test_s0_identity_freeze_evidence.py::test_role_roster_and_lord_health_follow_confirmed_identity_source`<br>`tests/test_s0_identity_mode_evidence.py::test_production_identity_setup_matches_independent_source_constraints`<br>`tests/test_identity.py::test_eight_player_lord_adds_one_maximum_health` |
| `mode:eight-player:identity-visibility` | bahamut-2018.3-16 sn=115 A.2（主公明置、其余身份扣置）；sn=118 O(1)（确认身份前翻明身份牌） | `sgs.rules.identity:revealed_roles`<br>`sgs.rules.standard_military.identity:setup_identity_game`<br>`sgs.rules.standard_military.identity:confirm_identity_death`<br>`sgs.rules.standard_military.observation:build_production_observation` | `tests/test_s0_identity_freeze_evidence.py::test_identity_visibility_projection_follows_confirmed_identity_source`<br>`tests/test_s0_identity_mode_evidence.py::test_production_identity_setup_matches_independent_source_constraints`<br>`tests/test_standard_military_identity_rules.py::test_production_observation_hides_living_roles_and_reveals_lord_and_dead`<br>`tests/test_identity.py::test_only_lord_and_dead_players_are_in_the_public_identity_projection` |
| `mode:eight-player:terminal-victory` | bahamut-2018.3-16 sn=115 A.1（身份模式游戏结束条件与获胜角色）；sn=118 O(1)（确认身份后若满足结束条件立即终止一切结算与流程） | `sgs.rules.identity:victory`<br>`sgs.rules.standard_military.identity:confirm_identity_death`<br>`sgs.rules.standard_military.loop:run_game` | `tests/test_s0_identity_freeze_evidence.py::test_terminal_victory_truth_table_matches_confirmed_source_all_subsets`<br>`tests/test_s0_identity_mode_evidence.py::test_production_identity_death_cases_match_independent_source_constraints`<br>`tests/test_standard_military_identity_rules.py::test_lord_killing_last_threat_ends_before_reward_or_leave_cleanup`<br>`tests/test_identity.py::test_all_256_alive_subsets_obey_the_terminal_partition` |
| `timing:draw-and-deck-recycle` | bahamut-2018.3-16 sn=112 第二章专题二（操作牌堆不足时置底/洗牌/平局）；sn=110「額定摸牌數」；sn=115 A.6 摸牌阶段；sn=110「牌堆」「棄牌堆」「角色的區域」 | `sgs.rules.outcome:GameDraw`<br>`sgs.rules.domain.deck:declare_match_draw`<br>`sgs.rules.domain.deck:ensure_draw_pile`<br>`sgs.rules.domain.deck:ensure_deck_has_card`<br>`sgs.rules.domain.deck:draw_with_recycle`<br>`sgs.rules.domain.actions:DrawCards`<br>`sgs.rules.domain.judgment:perform_judgment_result`<br>`sgs.rules.standard_military.play:StandardMilitaryQueryProvider.draw_count`<br>`sgs.rules.standard_military.phases:TurnPhaseRules.resolve_draw_phase`<br>`sgs.rules.standard_military.tricks:InsightUsePlan`<br>`sgs.rules.standard_military.tricks:HarvestUsePlan`<br>`sgs.rules.standard_military.tricks:IronChainRecastPlan`<br>`sgs.rules.standard_military.identity:settle_identity_death`<br>`sgs.rules.standard_military.capabilities:BaguaResponseOffer.available`<br>`sgs.simulation.production:run_development_game`<br>`sgs.simulation.trace_report:analyze_traces` | `tests/test_s0_draw_refill_evidence.py::test_draw_refill_production_matches_independent_constraints`<br>`tests/test_s0_draw_refill_evidence.py::test_repeated_refills_have_no_hidden_cap_and_zero_request_does_not_refill`<br>`tests/test_s0_draw_refill_evidence.py::test_production_draw_phase_uses_shared_refill_when_deck_is_empty`<br>`tests/test_s0_draw_refill_evidence.py::test_shortage_ends_game_in_draw_and_counterfactual_partial_move_is_rejected`<br>`tests/test_s0_draw_refill_evidence.py::test_counterfactual_refill_mutations_are_rejected_by_the_same_oracle`<br>`tests/test_s0_draw_refill_evidence.py::test_rated_draw_count_obeys_confirmed_source_set_zero_and_additive_floor`<br>`tests/test_s0_draw_refill_evidence.py::test_production_draw_phase_uses_rated_formula_and_rejects_nonzero_set`<br>`tests/test_s0_draw_refill_evidence.py::test_draw_count_counterfactual_mutations_are_rejected_by_the_same_oracle`<br>`tests/test_draw_pile_refill.py::test_refill_keeps_existing_top_and_places_only_shuffled_discard_below`<br>`tests/test_draw_pile_refill.py::test_empty_deck_shuffles_discard_and_replays_with_same_seed`<br>`tests/test_draw_pile_refill.py::test_dead_player_cannot_draw_or_obtain_draw_action`<br>`tests/test_game_draw_terminal.py::test_production_game_ends_in_shared_draw_and_replays_identically`<br>`tests/test_standard_military_armor_rules.py::test_bagua_recycles_nonempty_discard_when_draw_pile_is_empty`<br>`tests/test_standard_military_identity_rules.py::test_rebel_reward_uses_shared_refill_and_preserves_existing_top_cards`<br>`tests/test_standard_military_identity_rules.py::test_exhausted_draw_and_discard_piles_end_rebel_reward_in_draw_and_close_table`<br>`tests/test_standard_military_iron_chain.py::test_recast_iron_chain_refills_empty_draw_pile_from_discard` |
| `timing:attribute-and-linked-chain` | bahamut-2018.3-16 sn=118 H/J（伤害六要素、连环传导伤害、扣减体力前重置与伤害流程结束后触发连环）；sn=120 脚注31（实际扣减体力）；sn=112 一.2(2)（多角色结算自当前回合角色起按座序） | `sgs.rules.domain.context:RuleContext.resolve_damage`<br>`sgs.rules.domain.damage:deal_damage`<br>`sgs.rules.domain.damage:DamageProposal`<br>`sgs.rules.standard_military.play:resolve_standard_military_damage`<br>`sgs.rules.standard_military.play:_chained_follow_up_order`<br>`sgs.rules.standard_military.play:_leave_chain_before_elemental_deduction` | `tests/test_s0_chain_evidence.py::test_production_chain_semantics_match_independent_source_constraints`<br>`tests/test_s0_chain_evidence.py::test_counterfactual_chain_mutations_are_rejected_by_same_oracles`<br>`tests/test_rule_chain_semantics.py::test_chain_uses_turn_order_and_resets_before_dying_or_after_windows`<br>`tests/test_rule_chain_semantics.py::test_chain_does_not_clear_a_player_chained_by_a_later_triggered_effect`<br>`tests/test_rule_chain_semantics.py::test_chain_uses_target_state_changed_to_chained_during_before_window`<br>`tests/test_rule_chain_semantics.py::test_chain_does_not_trigger_if_target_is_unchained_during_before_window` |

## Blockers and next audit batches

| Group | Blocked counts | Blockers or scope notes |
| --- | --- | --- |
| `identity-mode` | blocked_source=1 | evidence:no_full_duty_tests=1, evidence:no_independent_oracle=1, production:partial=1, source:ambiguous=1, spec_incomplete=1 |
| `cards-basic-and-tricks` | blocked_source=21 | evidence:no_full_duty_tests=21, evidence:no_independent_oracle=21, production:not_audited=21, source:not_reviewed=21, spec_incomplete=21 |
| `cards-equipment` | blocked_source=22 | evidence:no_full_duty_tests=22, evidence:no_independent_oracle=22, production:not_audited=22, source:not_reviewed=22, spec_incomplete=22 |
| `reference-generals` | blocked_source=25 | evidence:no_full_duty_tests=25, evidence:no_independent_oracle=25, production:missing=25, source:not_reviewed=25, spec_incomplete=25 |
| `reference-skills` | blocked_source=40 | evidence:no_full_duty_tests=40, evidence:no_independent_oracle=40, production:missing=40, source:not_reviewed=40, spec_incomplete=40 |
| `shared-turn-trigger` | blocked_source=6 | evidence:no_full_duty_tests=6, evidence:no_independent_oracle=6, production:partial=6, source:ambiguous=1, source:partial=5, spec_incomplete=6 |
| `shared-damage-dying-death` | blocked_source=4 | evidence:no_full_duty_tests=4, evidence:no_independent_oracle=4, production:partial=4, source:partial=4, spec_incomplete=4 |
| `shared-modifiers-counters` | blocked_source=4 | evidence:no_full_duty_tests=4, evidence:no_independent_oracle=4, production:partial=4, source:partial=4, spec_incomplete=4 |

## Declared catalog scope gaps

- The selected baseline is a cross-version historical compilation; each obligation must name its applicable label or record ambiguity before freeze.
- The candidate card catalog still derives 43 card-name obligations from the 2025 160-card candidate list, while the selected-baseline structural target deck contains 161 physical cards including 木牛流马; formal card scope is therefore not frozen.
- The candidate general roster comes from a community summary; faction, health, lord-skill applicability and full per-skill texts still require baseline alignment.
- General selection and lord-skill selection are not represented as standalone obligation IDs in the 130-item candidate catalog; mode completeness remains blocked even where individual identity obligations are ready.

## Cross-cutting candidate reviews

- `review.selection-public-private` → timing:card-use-windows, modifier:official-keys-and-scope: Shared action selection/completion mechanics support several obligations but are not a standalone 130-item catalog entry.
- `review.settlement-closed-profile` → timing:death-and-terminal, timing:draw-and-deck-recycle: The interpreter/profile guard is a cross-cutting architecture proof; it does not supply the missing rule semantics for a specific obligation.

## Machine-checked bindings

- Catalog digest `fb86c5516c49808448494c81395f809d6f370ba279b2f0b89884fd7167cb5733`.
- Audit policy digest `e9a9b25105339fc69102b2957e9c30cc0ca0be429637b0ad48c532df1529b3a1`.
- Review-map digest `48adf4b2a01a6e0e0babbabe654a84d2bc00d01f3acf64196b5338929dcb1bac`.
- `sgs-rules-audit --check` verifies every catalog obligation expands once, group dependencies are acyclic, overrides are known, production symbols and test nodes exist, full-duty evidence includes an independent oracle, and all referenced review-map links resolve.
- Each entry records SHA-256 digests of its referenced production and full-duty test source files. A semantic code or test change therefore makes the checked-in report stale until it is explicitly regenerated and reviewed.
