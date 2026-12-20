# S0 rules-obligation audit map

> Baseline: `bahamut-2018.3-16`. This is a review-readiness map, not a coverage ledger and not formal admission.

## Formal gate

- Status `blocked`; required `130`; formally covered `0`; frozen obligations `0`.
- Gate issue codes: MISSING_COVERAGE, RULESET_NOT_FROZEN.
- Per-obligation readiness is an audit state only. The existing gate still requires the complete catalog to be frozen and covered; no ready_for_freeze entry changes formal coverage or admits formal experiments.

## Readiness by obligation

- Total `130`; source status `{'ambiguous': 2, 'confirmed': 4, 'not_reviewed': 108, 'partial': 16}`; production status `{'complete': 4, 'missing': 65, 'not_audited': 43, 'partial': 18}`.
- Spec complete `4`; production complete `4`; full-duty evidence entries `4`.
- Readiness counts: `blocked_source=126`, `ready_for_freeze=4`.
- Ready-for-freeze IDs: `mode:eight-player:identity-visibility, mode:eight-player:lord-health, mode:eight-player:role-roster, mode:eight-player:terminal-victory`.
- Candidate review map: `62` reviews `deviation_open=2`, `evidence_insufficient=3`, `fixed_deviation=36`, `implementation_missing=1`, `pass_narrow=20`; candidate reviews never promote a partially audited obligation by themselves.
- Cross-obligation blockers: `evidence:no_full_duty_tests=126`, `evidence:no_independent_oracle=126`, `production:missing=65`, `production:not_audited=43`, `production:partial=18`, `source:ambiguous=2`, `source:not_reviewed=108`, `source:partial=16`, `spec_incomplete=126`.

## Groups

| Group | Total | Readiness | Ready IDs | Candidate reviews |
| --- | ---: | --- | --- | ---: |
| `identity-mode` | 6 | blocked_source=2, ready_for_freeze=4 | mode:eight-player:identity-visibility, mode:eight-player:lord-health, mode:eight-player:role-roster, mode:eight-player:terminal-victory | 3 |
| `cards-basic-and-tricks` | 21 | blocked_source=21 | — | 6 |
| `cards-equipment` | 22 | blocked_source=22 | — | 5 |
| `reference-generals` | 25 | blocked_source=25 | — | 0 |
| `reference-skills` | 40 | blocked_source=40 | — | 1 |
| `shared-turn-trigger` | 7 | blocked_source=7 | — | 18 |
| `shared-damage-dying-death` | 5 | blocked_source=5 | — | 17 |
| `shared-modifiers-counters` | 4 | blocked_source=4 | — | 10 |

## Ready-for-freeze obligations

| Obligation | Source locator | Production paths | Full-duty tests |
| --- | --- | --- | --- |
| `mode:eight-player:role-roster` | bahamut-2018.3-16 sn=115 A.2（八人身份牌数量表、随机发放身份与座次） | `sgs.rules.identity:validate_role_assignment`<br>`sgs.rules.standard_military.identity:assign_identity_roles`<br>`sgs.rules.standard_military.identity:setup_identity_game` | `tests/test_s0_identity_freeze_evidence.py::test_role_roster_and_lord_health_follow_confirmed_identity_source`<br>`tests/test_s0_identity_mode_evidence.py::test_production_identity_setup_matches_independent_source_constraints`<br>`tests/test_s0_identity_mode_evidence.py::test_identity_setup_counterfactual_mutations_are_rejected_by_same_oracle`<br>`tests/test_identity.py::test_role_assignment_requires_exact_multiset_and_finds_unique_lord` |
| `mode:eight-player:lord-health` | bahamut-2018.3-16 sn=115 A.4（玩家数大于4时主公体力牌为武将体力+1） | `sgs.rules.identity:lord_max_health`<br>`sgs.rules.standard_military.identity:assign_identity_roles`<br>`sgs.rules.standard_military.identity:setup_identity_game` | `tests/test_s0_identity_freeze_evidence.py::test_role_roster_and_lord_health_follow_confirmed_identity_source`<br>`tests/test_s0_identity_mode_evidence.py::test_production_identity_setup_matches_independent_source_constraints`<br>`tests/test_identity.py::test_eight_player_lord_adds_one_maximum_health` |
| `mode:eight-player:identity-visibility` | bahamut-2018.3-16 sn=115 A.2（主公明置、其余身份扣置）；sn=118 O(1)（确认身份前翻明身份牌） | `sgs.rules.identity:revealed_roles`<br>`sgs.rules.standard_military.identity:setup_identity_game`<br>`sgs.rules.standard_military.identity:confirm_identity_death`<br>`sgs.rules.standard_military.observation:build_production_observation` | `tests/test_s0_identity_freeze_evidence.py::test_identity_visibility_projection_follows_confirmed_identity_source`<br>`tests/test_s0_identity_mode_evidence.py::test_production_identity_setup_matches_independent_source_constraints`<br>`tests/test_standard_military_identity_rules.py::test_production_observation_hides_living_roles_and_reveals_lord_and_dead`<br>`tests/test_identity.py::test_only_lord_and_dead_players_are_in_the_public_identity_projection` |
| `mode:eight-player:terminal-victory` | bahamut-2018.3-16 sn=115 A.1（身份模式游戏结束条件与获胜角色）；sn=118 O(1)（确认身份后若满足结束条件立即终止一切结算与流程） | `sgs.rules.identity:victory`<br>`sgs.rules.standard_military.identity:confirm_identity_death`<br>`sgs.rules.standard_military.loop:run_game` | `tests/test_s0_identity_freeze_evidence.py::test_terminal_victory_truth_table_matches_confirmed_source_all_subsets`<br>`tests/test_s0_identity_mode_evidence.py::test_production_identity_death_cases_match_independent_source_constraints`<br>`tests/test_standard_military_identity_rules.py::test_lord_killing_last_threat_ends_before_reward_or_leave_cleanup`<br>`tests/test_identity.py::test_all_256_alive_subsets_obey_the_terminal_partition` |

## Blockers and next audit batches

| Group | Blocked counts | Blockers or scope notes |
| --- | --- | --- |
| `identity-mode` | blocked_source=2 | evidence:no_full_duty_tests=2, evidence:no_independent_oracle=2, production:partial=2, source:ambiguous=1, source:partial=1, spec_incomplete=2 |
| `cards-basic-and-tricks` | blocked_source=21 | evidence:no_full_duty_tests=21, evidence:no_independent_oracle=21, production:not_audited=21, source:not_reviewed=21, spec_incomplete=21 |
| `cards-equipment` | blocked_source=22 | evidence:no_full_duty_tests=22, evidence:no_independent_oracle=22, production:not_audited=22, source:not_reviewed=22, spec_incomplete=22 |
| `reference-generals` | blocked_source=25 | evidence:no_full_duty_tests=25, evidence:no_independent_oracle=25, production:missing=25, source:not_reviewed=25, spec_incomplete=25 |
| `reference-skills` | blocked_source=40 | evidence:no_full_duty_tests=40, evidence:no_independent_oracle=40, production:missing=40, source:not_reviewed=40, spec_incomplete=40 |
| `shared-turn-trigger` | blocked_source=7 | evidence:no_full_duty_tests=7, evidence:no_independent_oracle=7, production:partial=7, source:ambiguous=1, source:partial=6, spec_incomplete=7 |
| `shared-damage-dying-death` | blocked_source=5 | evidence:no_full_duty_tests=5, evidence:no_independent_oracle=5, production:partial=5, source:partial=5, spec_incomplete=5 |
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
- Audit policy digest `ed2b0f0218c5755164a6866f1c933a36593dc20ff17cd87bbd3e53ebf2c8dfc6`.
- Review-map digest `dc925ddf90de9300e4588275015edaeb0f2c134217a418e86da0b3d881f7c691`.
- `sgs-rules-audit --check` verifies every catalog obligation expands once, group dependencies are acyclic, overrides are known, production symbols and test nodes exist, full-duty evidence includes an independent oracle, and all referenced review-map links resolve.
- Each entry records SHA-256 digests of its referenced production and full-duty test source files. A semantic code or test change therefore makes the checked-in report stale until it is explicitly regenerated and reviewed.
