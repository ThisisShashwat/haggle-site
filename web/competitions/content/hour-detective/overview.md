## Wanted: hour detectives

Some projects claim way more hours than anyone worked. Editors left open all night. Time that never turned into code.

If you can tell how long a project really took just from its code, you can spot the ones that don't add up.

### What you get

4,500 real Hack Club projects: their git history, code, art, README and live site, plus the hours a reviewer approved.

### What you do

Build a model that predicts `hours_spent`. Ship it as a GitHub repo, and we run it on 500 projects you never see.

### Scoring

RMSLE: how far off your guesses are, on a log scale. Guessing 20 hours for a 10-hour project costs the same as guessing 200 for a 100-hour one. Lower wins. Guessing the median for every project scores about 0.97.

```python
from sklearn.metrics import root_mean_squared_log_error
root_mean_squared_log_error(actual, predicted)
```
