# Contract: affected tool

Name, parameters, output schema, paging and errors are unchanged.

## `clinicaltrials_search_trials`

| Call | Today | After |
|---|---|---|
| `slim=true` | Seven fields, with the whole summary | Six fields, no `brief_summary` |
| `slim=false` (default) | Seven fields | Same |

```json
{
  "id": "NCT:02103023",
  "title": "Intradermal Influenza Vaccine in the Young",
  "phase": "PHASE3",
  "status": "COMPLETED",
  "conditions": ["Influenza Viral Infections"],
  "interventions": ["Imiquimod ointment", "Aqueous cream", "Intradermal influenza vaccine", "Intramuscular influenza vaccine"]
}
```
