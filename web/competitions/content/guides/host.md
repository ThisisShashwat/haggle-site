Your **playable URL** is a web page where anyone can try your model, with no setup: they type in a few numbers about a project and get its hours. Each step links to the official guide.

### Make the page

1. **Save your model** to a file with joblib ([how](https://scikit-learn.org/stable/model_persistence.html)). Train it on a few columns people can type in, like lines of code and commits.
2. **Build a small Flask app** in `app.py` that loads that file and shows a form ([Flask quickstart](https://flask.palletsprojects.com/en/stable/quickstart/)). Name the Flask object `app`.
3. **Try it** on your computer, then push it to GitHub with your model file. `train.csv` stays off GitHub.

### Put it online

Pick one. Vercel is the quickest.

**Vercel** (free, no card)

1. Go to [vercel.com/new](https://vercel.com/new), sign in with GitHub and import your repo. It finds `app` in `app.py` and installs `requirements.txt` on its own ([Flask on Vercel](https://vercel.com/docs/frameworks/backend/flask)).
2. Click **Deploy**. From now on, every push to GitHub deploys again.
3. Leave it alone for an hour, then open your URL. The first load should still be quick, well under 30 seconds.

**Hack Club Nest** (free for Hack Clubbers, always on)

1. Apply at [dashboard.hackclub.app](https://dashboard.hackclub.app) with your **public** SSH key, the file ending in `.pub` ([how](https://guides.hackclub.app/index.php/Quickstart)). Review can take up to 72 hours, so apply early.
2. Log in with `ssh username@hackclub.app`. Clone your repo, go into it, and run `python3 -m venv .venv` then `.venv/bin/pip install -r requirements.txt`. Run `pwd` to get the folder's full path.
3. Run it as a service, so it keeps going after you log out: follow the [systemd guide](https://guides.hackclub.app/index.php/Systemd) with `WorkingDirectory=` your folder's path and `ExecStart=` your folder's path followed by `/.venv/bin/gunicorn --bind [::]:8000 app:app`.
4. In the dashboard's **Domains** tab, enter `username.hackclub.app` and port `8000`, then click **Add Domain** ([Dashboard guide](https://guides.hackclub.app/index.php/Dashboard)).

**Railway**

1. Go to [railway.com/new](https://railway.com/new), pick **Deploy from GitHub repo** and choose your repo ([Flask on Railway](https://railway.com/guides/flask)).
2. In the service's **Settings**, set the start command to `gunicorn app:app --bind 0.0.0.0:$PORT`.
3. In **Settings > Networking**, click **Generate Domain**.
4. The free plan can put your app to sleep when nobody uses it. Leave it alone for an hour, then check the first load takes under 30 seconds.

**Works on your computer but not online?** Run `pip install -U scikit-learn`, save your model again, and push the new file. Hosts install the newest scikit-learn, and the model file has to match it.

### Ship it

Paste your URL in the **Ship** tab's **Playable URL** field.
