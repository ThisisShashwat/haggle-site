## Description

Every row in this dataset is a coding project, summarised from its activity log. Most projects are exactly what they look like. Some had their hours padded: the log says ten hours, the work says two.

Score each project in the test set with the probability that its hours were padded.

The data is synthetic. We wrote a simulator of honest and padded projects, so nobody's real activity is in here and there is nobody to look up. You have to learn the patterns.

## Evaluation

Submissions are scored with **PR-AUC**, the area under the precision-recall curve, on the padded class.

Padded projects are rare, roughly one in twelve. A model that answers "not padded" every time gets great accuracy and a terrible PR-AUC, which is the whole reason we don't use accuracy here.

### Submission file

For every `project_id` in `test.csv`, predict a probability between 0 and 1. The file needs a header row and exactly 10,000 rows:

```
project_id,is_padded
1,0.03
2,0.91
3,0.12
```

## Timeline

- **Monday 00:00 UTC**: data released, submissions open.
- **Every day**: up to 5 submissions, reset at 00:00 UTC.
- **Sunday 23:59 UTC**: submissions close. Pick up to 2 for final judging.
- **The Monday after**: private leaderboard revealed, top three verified.

## Prizes

Ship your project to GitHub and you get Hack Club's regular prizes for the hours you logged, whatever your rank. The top three on the private leaderboard also get winner prizes and a certificate, once we rerun their model and reproduce the score.

## Getting started

Grab `starter.ipynb` from the Data tab and open it in Colab. Run it top to bottom and you'll have a valid submission in about ten minutes. Then make it better.
