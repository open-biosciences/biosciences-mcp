# Data Model: Slim Trials

`TrialSearchCandidate`, returned by `search_trials`:

| Field | Full | Slim |
|---|---|---|
| `id` | Always | Always |
| `title` | Official title; `""` if there is none, because the brief one is not requested (as today) | Brief title |
| `brief_summary` | Always; `""` if the source has none | **Absent** (today: present) |
| `phase` | First listed phase; absent if none | Same |
| `status` | Always | Same |
| `conditions` | Always, whole list | Same |
| `interventions` | Always, whole list | Same |

Only the slim `brief_summary` cell changes. In the model, `brief_summary` goes from required to optional. `Trial` keeps it required.

## Replaced rules

In spec 013: the single field list under "Token Optimization" in `data-model.md`, and the required `brief_summary` of `TrialSearchCandidate`.
