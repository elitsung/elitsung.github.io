"""Regressions behind the 2026 "Regression Analysis" tab.

Run from any folder: python regression_2026.py
Needs numpy, pandas and statsmodels. Writes ../regression_2026.html.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

STEPS = Path(__file__).resolve().parent.parent
FORMULA = "steps ~ C(dow) + holiday + C(month)"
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
assert n == 365 and df.holiday.sum() == 11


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
def fit(data):
    return smf.ols(FORMULA, data).fit(cov_type="HC3", use_t=True)


early = df[df.date <= cutoff]
models = [fit(df), fit(early)]
samples = [df, early]
top = early.loc[early[early.holiday == 1].steps.idxmax()]
without_top = fit(early[early.date != top.date])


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


terms = [(d, f"C(dow)[T.{i}]") for i, d in enumerate(DAYS, 1)] + [("Holiday", "holiday")]
body = []
for label, term in terms:
    body.append(row(label, [num(m.params[term]) + stars(m.pvalues[term]) for m in models]))
    body.append(row("", [f"({num(m.bse[term])})" for m in models], "se"))
joint = ", ".join(f"C(dow)[T.{i}] = 0" for i in range(1, 7))
stats = [
    row("Month fixed effects", ["Yes", "Yes"], "rule"),
    row("Days of week equal, <i>p</i>", [pval(float(m.f_test(joint).pvalue)) for m in models]),
    row("Mean daily steps", [num(s.steps.mean()) for s in samples]),
    row("<i>R</i>\u00b2", [num(m.rsquared, 2) for m in models]),
    row("Adjusted <i>R</i>\u00b2", [num(m.rsquared_adj, 2) for m in models]),
    row("Holidays in sample", [int(s.holiday.sum()) for s in samples]),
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
  <p>OLS with HC3 standard errors in parentheses. Day-of-week coefficients are relative to Monday. Holidays are the 11 US federal holidays. * <i>p</i> &lt; 0.10, ** <i>p</i> &lt; 0.05, *** <i>p</i> &lt; 0.01.</p>
  <p>The cutoff is the date that best splits the year into two average step levels, controlling for day of week. Steps drop on {day(df.date[k])} (90% interval: {day(lo)} to {day(hi)}), from {num(y[:k].mean())} a day to {num(y[k:].mean())}.</p>
  <p>The holiday estimate in the second column rests on {int(early.holiday.sum())} days, one of them {day(top.date)} at {num(top.steps)} steps. Without that day it is {num(without_top.params["holiday"])} ({num(without_top.bse["holiday"])}).</p>
</div>
"""
(STEPS / "regression_2026.html").write_text(html)
print(html)
