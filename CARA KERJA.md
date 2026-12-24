# How to Run FusionML Explorer

## Start the app (on this computer)

Everything is already installed here: the packages, the data and the trained model. You only need two steps.

**1. Open PowerShell, go into the `FusionML-Explorer` folder**, and start the app:

```powershell
cd "D:\H(elp)TML\FusionML-Explorer"
```

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app
```

Wait until you see `Uvicorn running on http://127.0.0.1:8000`.

> Getting *"'.\.venv\Scripts\python.exe' is not recognized"*? You're in the wrong folder. Run the `cd` command first. Keep the quotes, because of the brackets in `H(elp)TML`.

**2. Open your browser** and go to: **http://127.0.0.1:8000/**

That's it. To stop the app, go back to PowerShell and press **Ctrl + C**.

> If the header chip says **"Data & model ready"**, everything is working.

---

## Using the app

The screen has three columns:

| Where | Panel | What to do |
|---|---|---|
| Left | **Reaction** | Pick a reaction. **Curated** has ready-made ones (D–T, D–D, D–³He…). **Build your own** lets you pick any target + particle. |
| Left | **Visual parameters** | Change colours, sizes and speed. Looks only, no effect on the numbers. |
| Centre | **Visualization** | 3D animation of the reaction. Use **Play / Pause / Reset**. Drag to rotate. |
| Centre | **Cross-section data** | Graph of measured data, reference data and the ML prediction. Switch between **S-factor** and **Cross-section**. Click a point to see details. |
| Right | **Nuclear & reaction data** | Calculated physics values (Q-value, Coulomb barrier, etc.). |
| Right | **ML prediction** | Type an energy and get the model's prediction with an uncertainty range. |

**Quick tour:**
1. In **Reaction → Curated**, click **³H(d,n)⁴He** (D–T).
2. Press **Play** to watch the animation.
3. Look at the graph: dots = real experiments, dashed line = reference, solid line = ML.
4. In **ML prediction**, enter an energy and press predict.

Note: only 4 reactions have an ML model (D–T, both D–D branches, D–³He). The others show physics values only.

Scroll down for **Learn the physics**, **Data sources** and **About**.

---

## Setting up on a new computer

Needs **Python 3.11 or newer**. In PowerShell, inside the `FusionML-Explorer` folder, run these one at a time:

**1. Create and install the environment**

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**2. Download the data** (once)

```powershell
.\.venv\Scripts\python.exe scripts/fetch_data.py
```

**3. Train the model** (once, about 5 minutes)

```powershell
.\.venv\Scripts\python.exe scripts/train.py
```

**4. Start the app**, same as above:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app
```

---

## Problems?

| Problem | Fix |
|---|---|
| Browser says it can't connect | The server isn't running. Run the `uvicorn` command again and keep that window open. |
| Chip says **"Missing: model"** | Run `scripts/train.py`. |
| Chip says **"Missing: dataset"** or data | Run `scripts/fetch_data.py`, then `scripts/build_dataset.py`. |
| "Port 8000 already in use" | Add `--port 8001` to the end of the uvicorn command, then open http://127.0.0.1:8001/ |

More detail: [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
