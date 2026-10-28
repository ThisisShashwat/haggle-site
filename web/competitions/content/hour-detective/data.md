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
