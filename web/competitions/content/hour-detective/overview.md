## Wanted: hour detectives

Some projects claim way more hours than anyone worked. Editors left open all night. Time that never turned into code.

If you can tell how long a project really took just from its code, you can spot the ones that don't add up.

### What you get

4,500 real Hack Club projects: their git history, code, art, README and live site, plus the hours a reviewer approved.

### What you do

Build a model that predicts `hours_spent`. Ship it as a GitHub repo, and we run it on 500 projects you never see.

### Scoring

Lower wins. For every project, we check how many times off your guess is, not how many hours. If a project took 10 hours and you guess 20, you're 2 times too high. Being 2 times too high on a 100-hour project costs exactly the same, so small projects count as much as big ones.

The score is called RMSLE. Guessing the same number for every project scores about 0.97.

```python
from sklearn.metrics import root_mean_squared_log_error
root_mean_squared_log_error(actual, predicted)
```
