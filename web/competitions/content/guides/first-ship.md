A **ship** is your project, sent to us to score. It counts when it has all five, following Hack Club's [shipping rules](https://hackclub.gitbook.io/ysws-project-submission-guidelines/BLBRN8LIfoCZhFV6oMNR):

1. A **public GitHub repo** with a `predict.py` we can run, a README that says how to set it up and run it, and a commit every 30 minutes or so. More than 60 minutes of coding without a commit gets the ship disqualified.
2. A **playable URL**: a web page anyone can use without setup, where they try your model. [Host it](/guides/host/) on Vercel, Nest or Railway. Streamlit, Render, Colab and notebooks don't count.
3. A **description**: what you built, what you tried, what worked.
4. A **screenshot** of your project running. No GIFs or videos.
5. Your **Hackatime project**, with the hours tracked in VS Code ([how](/guides/setup/)). Hackatime is required: hours it didn't track don't count. Add your [Lapse](https://lapse.hackclub.com) timelapses too, as a backup.

### What predict.py does

When you ship, we put `train.csv` and `test.csv` next to your `predict.py`, run `python predict.py` with no internet, and read the `predictions.csv` it writes:

```
project_id,hours_spent
3f9a1c0b2e,12.5
```

One row for every project in `test.csv`, done within 10 minutes. `test.csv` has the same columns as `train.csv` minus `hours_spent`, `log_hours` and `hours_bucket`. pandas, scikit-learn, XGBoost, LightGBM and CatBoost are already installed; anything else goes in `requirements.txt`. Never upload `train.csv` to GitHub: add `*.csv` to your `.gitignore`.

### Step by step

1. Download `train.csv` from the Data tab and set up VS Code ([setup guide](/guides/setup/)).
2. Explore the data and train a model in a notebook. Check your score on part of `train.csv` you held back.
3. Put your best model in `predict.py`. To try it, save a few rows of `train.csv` without the answer columns as `test.csv` and run `python predict.py`.
4. Make your playable URL and [host it](/guides/host/).
5. Put the folder on GitHub as a **public** repo: [Git and GitHub in VS Code](https://code.visualstudio.com/docs/sourcecontrol/overview).
6. Write your README, take a screenshot of your app, and fill in the **Ship** tab.
