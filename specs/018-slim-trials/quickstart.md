# Quickstart: validate Slim Trials

No API key is needed. Sizes are compact JSON of `items`; new trials change them slightly.

| # | Call | Before (2026-12-31) | After |
|---|---|---|---|
| 1 | `clinicaltrials_search_trials {"query": "asthma", "slim": true}` | `brief_summary` in every trial; 53,482 characters | No `brief_summary`; about 12,600 |
| 2 | Same with `"query": "breast cancer immunotherapy"` | 69,572 characters | About 20,500, average at most 500 per trial |
| 3 | `clinicaltrials_search_trials {"query": "influenza vaccine"}` | Seven fields | Same |
| 4 | Row 1, then `clinicaltrials_get_trial` with one returned `id` | Summary present | Same |
