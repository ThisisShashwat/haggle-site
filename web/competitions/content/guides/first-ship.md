A **ship** is your project, sent to us to score. It counts when it has all five, following Hack Club's [shipping rules](https://hackclub.gitbook.io/ysws-project-submission-guidelines/BLBRN8LIfoCZhFV6oMNR):

1. A **public GitHub repo** laid out like the starter kit, with a `predict.py` we can run, a README that says how to set it up and run it, and a commit every 30 minutes or so. More than 60 minutes of coding without a commit gets the ship disqualified.
2. A **playable URL**: a web page anyone can use without setup, where they try your model. The kit's `app.py` is one: [host it](/guides/host/) on Vercel, Nest or Railway. Streamlit, Render, Colab and notebooks don't count.
3. A **description**: what you built, what you tried, what worked.
4. A **screenshot** of your project running. No GIFs or videos.
5. Your **Hackatime project**, with the hours tracked in VS Code ([how](/guides/setup/)). Hackatime is required: hours it didn't track don't count. Add your [Lapse](https://lapse.hackclub.com) timelapses too, as a backup.

### The example repo

[Download the starter kit](https://github.com/ThisisShashwat/haggle-data/releases/download/hour-detective/hour-detective-starter.zip) (`train.csv` is inside). It already works, so build on it:

```
hour-detective/
├── predict.py         what we run
├── starter.ipynb      explore, train, check your score
├── train_app_model.py makes model.joblib for your web app
├── app.py             your playable URL: a small web page
├── model.joblib       made by train_app_model.py, commit it
├── requirements.txt   the packages you use
├── README.md          what you built and how
└── .gitignore         keeps the data off GitHub
```

`predict.py` is the one that matters. When you ship, we put `train.csv` and `test.csv` next to it, run `python predict.py` with no internet, and read the `predictions.csv` it writes:

```
project_id,hours_spent
3f9a1c0b2e,12.5
```

One row for every project in `test.csv`, done within 10 minutes. pandas, scikit-learn, XGBoost, LightGBM and CatBoost are already installed; anything else goes in `requirements.txt`. Never upload `train.csv` to GitHub: the `.gitignore` keeps it out.

### Step by step

1. Download the starter kit from the Data tab and unzip it. `train.csv` is inside.
2. Open the folder in VS Code and run `starter.ipynb` ([setup guide](/guides/setup/)).
3. Beat the starter's score. Copy what works into `predict.py`.
4. The notebook's last cell makes a practice `test.csv`. Run `python predict.py` to check it works.
5. Make your playable URL: `python train_app_model.py`, then [host app.py](/guides/host/).
6. Put the folder on GitHub as a **public** repo: [Git and GitHub in VS Code](https://code.visualstudio.com/docs/sourcecontrol/overview).
7. Write your README, take a screenshot of your app, and fill in the **Ship** tab.
