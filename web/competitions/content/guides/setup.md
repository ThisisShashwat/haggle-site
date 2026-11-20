Your hours only count if Hackatime saw them in your editor. **Hours in Google Colab, Kaggle or any other browser notebook don't count**, so work in VS Code.

### 1. Install the basics

- [VS Code](https://code.visualstudio.com/), the editor.
- [Python](https://www.python.org/downloads/), version 3.10 or newer.

### 2. Turn on Hackatime

1. Sign in at [hackatime.hackclub.com](https://hackatime.hackclub.com).
2. Open the [setup page](https://hackatime.hackclub.com/setup). It sets up your computer.
3. In VS Code, open **Extensions** (the squares icon on the left), search **Hackatime Time Tracker** and install it. Not the one called just "Hackatime": that one doesn't work.
4. When it asks, log in with your Hackatime account. If it doesn't ask, press **F1** and run **Hackatime Login**.

### 3. Get notebooks working

In **Extensions**, install **Python** and **Jupyter**, both by Microsoft.

### 4. Open the starter kit

1. Download the **starter kit** and `train.csv` from the [Data tab](/competitions/hour-detective/data/). Unzip the kit and put `train.csv` inside the folder.
2. In VS Code: **File → Open Folder**, pick that folder.
3. Open a terminal (**Terminal → New Terminal**) and run `pip install -r requirements.txt`.
4. Open `starter.ipynb`, click **Select Kernel** at the top right and pick your Python.
5. Press **Run All**. Save with **Ctrl + S** (Cmd + S on a Mac) as you go: saving is when Hackatime notices notebook work.

### 5. Check it's tracked

Code for a few minutes, then open [hackatime.hackclub.com](https://hackatime.hackclub.com). It should say how much you've logged today. The VS Code status bar shows it too. If it shows nothing, fix it before you keep going: hours Hackatime didn't see can't count.
