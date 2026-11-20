A **ship** is your project, sent to us to score. It counts when it has all five:

1. A **public GitHub repo** laid out like the starter kit, with a `predict.py` we can run.
2. A **playable URL**: a link anyone can open. Your notebook on GitHub works (GitHub shows notebooks), so does a Hugging Face Space or a Streamlit app.
3. A **description**: what you built, what you tried, what worked.
4. A **screenshot**: your notebook, a chart, your app.
5. Your **Hackatime project**, with the hours tracked in VS Code ([how](/guides/setup/)).

### The example repo

[Download the starter kit](/competitions/hour-detective/starter.zip). It already works, so build on it:

```
hour-detective/
├── predict.py         what we run
├── starter.ipynb      explore, train, check your score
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

1. Download the starter kit and `train.csv`, unzip the kit, put `train.csv` inside.
2. Open the folder in VS Code and run `starter.ipynb` ([setup guide](/guides/setup/)).
3. Beat the starter's score. Copy what works into `predict.py`.
4. The notebook's last cell makes a practice `test.csv`. Run `python predict.py` to check it works.
5. Put the folder on GitHub as a **public** repo: [Git and GitHub in VS Code](https://code.visualstudio.com/docs/sourcecontrol/overview).
6. Write your README, take a screenshot, and fill in the **Ship** tab.
