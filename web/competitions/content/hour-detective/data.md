One row per project. `test.csv` has no `is_padded` column.

| Column | Meaning |
|---|---|
| `project_id` | Row id |
| `hours_logged` | Hours in the activity log |
| `active_days` | Days with any activity |
| `span_days` | First to last active day |
| `sessions` | Work sessions |
| `longest_session_h` | Longest session, hours |
| `night_share` | Share of time from midnight to 5 AM |
| `commits` | Commits in the repo |
| `lines_changed` | Lines added plus deleted |
| `is_padded` | 1 if padded. Train only. |

### First rows of train.csv

| project_id | hours_logged | active_days | span_days | sessions | longest_session_h | night_share | commits | lines_changed | is_padded |
|---|---|---|---|---|---|---|---|---|---|
| 10001 | 23.5 | 9 | 14 | 21 | 3.1 | 0.04 | 61 | 2,140 | 0 |
| 10002 | 41.0 | 4 | 6 | 5 | 9.8 | 0.47 | 3 | 96 | 1 |
| 10003 | 12.2 | 7 | 22 | 11 | 2.4 | 0.00 | 38 | 1,318 | 0 |
| 10004 | 8.7 | 3 | 3 | 6 | 2.9 | 0.12 | 19 | 702 | 0 |
| 10005 | 55.3 | 16 | 31 | 40 | 4.4 | 0.09 | 127 | 6,905 | 0 |
