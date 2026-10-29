## Wanted: fraud busters

Some projects log way more hours than anyone actually worked. Editors left open all night. Time that never turned into code.

**Think you can catch them?**

### What you get

The hour patterns of thousands of projects: hours logged, active days, work sessions, the longest session, how much happened between midnight and 5 AM, commits and lines changed. The training set tells you which ones were padded. The test set doesn't.

### What you do

Build a detector. Give every project in the test set a probability that its hours were padded. Rank the padded ones above the honest ones and you climb the board.

### How it's scored

PR-AUC: it rewards catching the padded projects without accusing the honest ones.

More details drop at launch.

### Submission

```
project_id,is_padded
1,0.03
2,0.91
```
