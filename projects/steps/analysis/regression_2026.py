"""Regressions behind the 2026 "Regression Analysis" tab.

Run from any folder: python regression_2026.py
Needs numpy, pandas and statsmodels. Writes ../regression_2026.html.

Also needs covariates_2026.csv in this folder, which is kept out of git because it
says where I was each day. Columns: date, location (Bay Area, Carbondale or Other),
high_f and precip_mm. Locations come from flights, with each travel day given to the
place where I spent more of it. Weather is for that day's location, from Open-Meteo's
historical archive.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

HERE = Path(__file__).resolve().parent
STEPS = HERE.parent
DAYS = ["Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# The 11 US federal holidays, on their calendar dates
HOLIDAYS = pd.to_datetime([
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-05-25", "2026-06-19", "2026-07-04",
    "2026-09-07", "2026-10-12", "2026-11-11", "2026-11-26", "2026-12-25",
])

df = pd.read_csv(STEPS / "steps_2026.csv", parse_dates=["date"])
df["dow"] = df.date.dt.dayofweek  # Monday = 0, the omitted day
df["month"] = df.date.dt.month
df["holiday"] = df.date.isin(HOLIDAYS).astype(int)
n = len(df)
df = df.merge(pd.read_csv(HERE / "covariates_2026.csv", parse_dates=["date"]), on="date")
df["carbondale"] = (df.location == "Carbondale").astype(int)
df["other"] = (df.location == "Other").astype(int)
df["wet"] = (df.precip_mm >= 1).astype(int)
df["high10"] = (df.high_f - 60) / 10  # centered at 60F so the constant describes a realistic day
assert len(df) == n == 365 and df.holiday.sum() == 11 and df.notna().all().all()


# --- Cutoff: the single break in mean steps that minimizes the sum of squared
# residuals, controlling for day of week and leaving 15% of the year at each end
dow = pd.get_dummies(df.dow).to_numpy(float)
demean = np.eye(n) - dow @ np.linalg.pinv(dow)
first, last = int(np.ceil(0.15 * n)), int(0.85 * n)
post = demean @ np.array([np.arange(n) >= k for k in range(first, last)], float).T


def break_index(y):
    """Row of the first day after the break."""
    return first + int(np.argmax((post.T @ y) ** 2 / (post ** 2).sum(axis=0)))


y = df.steps.to_numpy(float)
k = break_index(y)
cutoff = df.date[k - 1]

# 90% interval for the break date: moving-block bootstrap, 14-day blocks
rng = np.random.default_rng(2026)
step = smf.ols("steps ~ C(dow) + after", df.assign(after=(df.index >= k).astype(int))).fit()
resid, block, draws = step.resid.to_numpy(), 14, []
for _ in range(2000):
    starts = rng.integers(0, n - block + 1, n // block + 1)
    noise = np.concatenate([resid[s:s + block] for s in starts])[:n]
    draws.append(break_index(step.fittedvalues.to_numpy() + noise))
lo, hi = (df.date[int(q)] for q in np.percentile(draws, [5, 95]))


# --- Regressions, with HC3 standard errors. Newey-West errors over-reject badly
# in the short sample (about 20% of the time at the 5% level in simulations).
CONTROLS = ["holiday", "carbondale", "other", "wet", "high10"]


def fit(data, controls=CONTROLS):
    used = [c for c in controls if data[c].nunique() > 1]  # no Carbondale days before the cutoff
    formula = "steps ~ C(dow) + C(month) + " + " + ".join(used)
    return smf.ols(formula, data).fit(cov_type="HC3", use_t=True)


early = df[df.date <= cutoff]
models = [fit(df), fit(early)]
samples = [df, early]
top = early.loc[early[early.holiday == 1].steps.idxmax()]
without_top = fit(early[early.date != top.date])
no_temp = [fit(s, CONTROLS[:-1]) for s in samples]
trips = (df.location.ne("Bay Area") & df.location.ne(df.location.shift())).sum()
other = df[df.other == 1]
assert other.date.diff().dt.days.iloc[1:].eq(1).all()  # one trip
assert other.high_f.max() < df[df.location == "Bay Area"].high_f.min()


# --- Table
def num(x, d=0):
    return f"{x:,.{d}f}".replace("-", "\u2212")


def stars(p):
    return f'<span class="stars">{"*" * sum(p < cut for cut in (0.1, 0.05, 0.01))}</span>'


def pval(p):
    return "&lt;0.001" if p < 0.001 else f"{p:.3f}"


def day(x):
    return f"{x:%B} {x.day}"


def row(label, cells, cls=""):
    attr = f' class="{cls}"' if cls else ""
    tds = "".join(f"<td>{c}</td>" for c in cells)
    return f'    <tr{attr}><th scope="row">{label}</th>{tds}</tr>'


# None marks an omitted category, shown for reference
terms = [("Monday", None)] + [(d, f"C(dow)[T.{i}]") for i, d in enumerate(DAYS, 1)] + [
    ("Non-holiday", None),
    ("Holiday", "holiday"),
    ("Location: Bay Area", None),
    ("Location: Carbondale", "carbondale"),
    ("Location: Other", "other"),
    ("Dry day", None),
    ("Rain or snow", "wet"),
    ("High temp. (10\u00b0F)", "high10"),
    ("Constant", "Intercept"),
]
body = []
for label, term in terms:
    if term is None:
        body.append(row(label, ["omitted"] * len(models), "omitted"))
        body.append(row("", ["&nbsp;"] * len(models), "se"))  # keeps the row spacing even
        continue
    body.append(row(label, [num(m.params[term]) + stars(m.pvalues[term]) if term in m.params else "\u2013" for m in models]))
    body.append(row("", [f"({num(m.bse[term])})" if term in m.params else "" for m in models], "se"))
joint = ", ".join(f"C(dow)[T.{i}] = 0" for i in range(1, 7))
stats = [
    row("Month fixed effects", ["Yes", "Yes"], "rule"),
    row("Days of week equal, <i>p</i>", [pval(float(m.f_test(joint).pvalue)) for m in models]),
    row("Mean daily steps", [num(s.steps.mean()) for s in samples]),
    row("<i>R</i>\u00b2", [num(m.rsquared, 2) for m in models]),
    row("Adjusted <i>R</i>\u00b2", [num(m.rsquared_adj, 2) for m in models]),
    row("Holidays in sample", [int(s.holiday.sum()) for s in samples]),
    row("Days in Carbondale", [int(s.carbondale.sum()) for s in samples]),
    row("Days in Other", [int(s.other.sum()) for s in samples]),
    row("Days", [len(s) for s in samples]),
]
nl = "\n"
html = f"""<h1>Regression Analysis, 2026</h1>
<table>
  <caption>Dependent variable: daily steps</caption>
  <thead>
    <tr><td></td><th scope="col">Full year</th><th scope="col">Through {cutoff:%b} {cutoff.day}</th></tr>
  </thead>
  <tbody>
{nl.join(body + stats)}
  </tbody>
</table>
<div class="notes">
  <p>OLS with HC3 standard errors in parentheses. Each estimate is relative to its omitted category: Monday, non-holidays, the Bay Area or dry days. Holidays are the 11 US federal holidays. The constant is the predicted steps for a dry, non-holiday Monday in January in the Bay Area with a high of 60\u00b0F. * <i>p</i> &lt; 0.10, ** <i>p</i> &lt; 0.05, *** <i>p</i> &lt; 0.01.</p>
  <p>The cutoff is the date that best splits the year into two average step levels, controlling for day of week. Steps drop on {day(df.date[k])} (90% interval: {day(lo)} to {day(hi)}), from {num(y[:k].mean())} a day to {num(y[k:].mean())}.</p>
  <p>The holiday estimate in the second column rests on {int(early.holiday.sum())} days, one of them {day(top.date)} at {num(top.steps)} steps. Without that day it is {num(without_top.params["holiday"])} ({num(without_top.bse["holiday"])}).</p>
  <p>Locations come from flights, so trips by car or train count as Bay Area. Weather is for wherever I was that day, from <a href="https://open-meteo.com/">Open-Meteo</a>. A rain or snow day has at least 1 mm.</p>
  <p>The location estimates come from only {trips} trips, so their standard errors are probably too small. Other is a single trip that was colder than every Bay Area day, so its estimate depends on the temperature control. Without temperature it is {num(no_temp[0].params["other"])} ({num(no_temp[0].bse["other"])}) for the full year and {num(no_temp[1].params["other"])} ({num(no_temp[1].bse["other"])}) through {cutoff:%b} {cutoff.day}.</p>
</div>
"""
(STEPS / "regression_2026.html").write_text(html)
print(html)
