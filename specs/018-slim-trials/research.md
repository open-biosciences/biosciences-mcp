# Research: Slim Trials

## R1. Size today and without the summary

Measured on 2026-12-31 with slim mode of the deployed gateway, 50 trials per search. "Without" is the same response with the summary removed. Characters are compact JSON; tokens are characters divided by 4, an estimate.

| Search | Today | Without | Smaller by | Average per trial | Longest trial |
|---|---|---|---|---|---|
| asthma | 53,482 | 12,581 | 76% | 251 (~63 tokens) | 505 |
| influenza vaccine | 54,471 | 14,098 | 74% | 281 (~70) | 428 |
| breast cancer immunotherapy | 69,572 | 20,463 | 71% | 408 (~102) | 1,668 |
| solid tumor basket | 55,756 | 20,348 | 64% | 406 (~102) | 1,706 |

#36 measured the same for "asthma" in phase 3: 46,525 to 17,060 characters, 341 per trial.

Full mode, "influenza vaccine": 57,491 characters for 50 trials, 1,149 per trial (~287 tokens).

**Decision**: a limit of 500 characters per trial on average, about 20% above the highest average. **Rejected**: a limit for every trial. The two longest list 39 conditions, and 21 conditions with 27 treatments; meeting it would mean cutting lists without telling the caller.

## R2. How to leave the summary out

**Decision**: do not request it, and make the field optional. **Rejected**:

- Returning `""`: it looks like a trial without a summary, and `CLAUDE.md` says never to fill in a missing value.
- A second model for slim: the output schema does not name the item type, so callers would see no difference.
- A shortened summary: a cut text can mislead, and the owner chose to drop it.

## R3. Who reads the summary from slim results

Searched on 2026-12-31 on the main branches of `biosciences-deepagents` (0947ba9), `biosciences-temporal` (8afd2df), `biosciences-research` (95bce63), `biosciences-memory` (3fc1161) and `open-biosciences-plugins` (7ee8699).

- `brief_summary` appears in none of them.
- No example call to `clinicaltrials_search_trials` sets `slim`.
- `biosciences-temporal` keeps ID, title, phase, status, conditions and interventions of a trial: exactly the slim fields.
- The plugin's guidance says every slim record costs about 20 tokens. Trials will cost about 60 to 100. That text belongs to the plugin repository and is not changed here.

## R4. Tests that hold the current behaviour

- `test_slim_mode_field_selection` requires `BriefSummary` in the slim request. It is replaced.
- No test checks what slim returns, or its size.
- The tool-surface guard checks that the old description text is still there. Added text passes.
