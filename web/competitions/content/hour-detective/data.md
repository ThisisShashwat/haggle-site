Each row is one project. `train.csv` has the label, `test.csv` doesn't. Train ids run from 10,001 to 50,000, test ids from 1 to 10,000.

| Column | Meaning |
|---|---|
| `project_id` | Row id |
| `hours_logged` | Total hours in the activity log |
| `active_days` | Days with any activity |
| `span_days` | Days from first to last activity |
| `sessions` | Separate work sessions |
| `longest_session_h` | Longest single session, in hours |
| `night_share` | Share of logged time between midnight and 5 AM, local time |
| `commits` | Commits in the project's repository |
| `lines_changed` | Lines added plus lines deleted, across all commits |
| `is_padded` | 1 if the hours were padded, 0 if not. Train only. |

About 30 percent of the test set feeds the public leaderboard you see during the week. The other 70 percent decides the final ranking, and nobody sees it until the end.

### First rows of train.csv

| project_id | hours_logged | active_days | span_days | sessions | longest_session_h | night_share | commits | lines_changed | is_padded |
|---|---|---|---|---|---|---|---|---|---|
| 10001 | 23.5 | 9 | 14 | 21 | 3.1 | 0.04 | 61 | 2,140 | 0 |
| 10002 | 41.0 | 4 | 6 | 5 | 9.8 | 0.47 | 3 | 96 | 1 |
| 10003 | 12.2 | 7 | 22 | 11 | 2.4 | 0.00 | 38 | 1,318 | 0 |
| 10004 | 8.7 | 3 | 3 | 6 | 2.9 | 0.12 | 19 | 702 | 0 |
| 10005 | 55.3 | 16 | 31 | 40 | 4.4 | 0.09 | 127 | 6,905 | 0 |
