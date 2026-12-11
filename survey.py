#!/usr/bin/env python3
"""
HTML report for the "What's your usage of Generative AI?" survey export (.tsv).

What it does
------------
1. Reads the 3-row-header export (title row / question-group row / column row),
   handling multi-line answers inside quotes.
2. Cleans it:
   - checkbox columns ("X" or empty)  ->  1 / 0
   - answer scales                     ->  ordered categories + numeric scores
       frequency  : Never=0, Rarely=1, Frequently=2, Every day=3
       confidence : No=0, Little=1, Moderate=2, High=3
       expertise  : Beginner=0, Intermediate=1, Expert=2
       ethics     : Not at all=0, Slightly=1, Neutral=2, Justifiable=3, Highly=4
   - paid subscription text            ->  number (€/month, blank = NaN)
   - adds counts: n_models, n_steps_used, n_steps_refrained
3. Saves the cleaned table (CSV) and ONE self-contained HTML page with all the
   charts embedded in it (no other files are needed to open or share it).
   Respondents who answered "I prefer not to answer" for role/field are left out
   of the by-role / by-field charts.

Usage
-----
Put the original .tsv export in the same folder as this script, then run:

    python genai_survey_charts.py

It writes, next to the .tsv:
    <export name>_clean.csv
    <export name>_report.html      <- open this in any browser

Options:

    python genai_survey_charts.py path/to/export.tsv -o report.html
    python genai_survey_charts.py --png charts      # also save one PNG per chart
"""

import argparse
import base64
import csv
import html
import io
from datetime import datetime
from pathlib import Path
from string import Template

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

# --------------------------------------------------------------------------
# Style
# --------------------------------------------------------------------------
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"
SEQ_BLUE = ["#eef5fe", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
SEQ_CMAP = matplotlib.colors.LinearSegmentedColormap.from_list("seq_blue", SEQ_BLUE)
DIV_CMAP = matplotlib.colors.LinearSegmentedColormap.from_list(
    "div", ["#ec4647", "#f6a3a3", "#efefef", "#9dc8f7", "#257de0"]
)

sns.set_theme(style="whitegrid", context="notebook")
plt.rcParams.update({
    "axes.edgecolor": GRID, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.labelcolor": TEXT_2, "xtick.color": TEXT_2, "ytick.color": TEXT_2,
    "text.color": TEXT, "axes.titleweight": "bold", "axes.titlesize": 13,
    "axes.titlelocation": "left", "figure.dpi": 110, "savefig.dpi": 150,
    "savefig.bbox": "tight", "font.size": 10,
})

# --------------------------------------------------------------------------
# Ordered scales (strings are matched after stripping whitespace)
# --------------------------------------------------------------------------
SCALES = {
    "frequency": ["Never", "Rarely", "Frequently", "Every day"],
    "confidence": ["No confidence", "Little confidence", "Moderate confidence", "High confidence"],
    "expertise": ["Beginner", "Intermediate", "Expert"],
    # Kept in the order the survey offered it ("Neutral" sits between Slightly and Justifiable).
    "ethics": ["Not at all Justifiable", "Slightly Justifiable", "Neutral",
               "Justifiable", "Highly Justifiable"],
}

# Short names for the raw survey columns
RENAME = {
    "What is your role in the lab? (grouped to avoid anonymity issues)": "role",
    "What is your field of study?": "field",
    "How often do you use generative AI in a professional context?": "frequency",
    "Paid subscription? How much in € per month (total the amount if multiple services)?": "paid_eur",
    "How much confidence do you have in AI's responses?": "confidence",
    "How much do you consider yourself an expert in using this tool?": "expertise",
    "How do you verify the reliability of the information provided by AI? (optional)": "verify_text",
    "Negative experiences with AI / encountered limitations (optional)": "negative_text",
    "Positive experiences with AI (optional)": "positive_text",
    "To what extent you consider your usage of gen AI in your research activity to be "
    "ethically justifiable with respect to ecological or social concerns ?": "ethics",
    "Additional comments": "comments",
    "Séquentiel": "id",
}

TASK_SHORT = {
    "Idea generation": "Idea generation",
    "Literature review": "Literature review",
    "Coding / Debugging": "Coding / debugging",
    "Experimental design": "Experimental design",
    "Data analysis": "Data analysis",
    "Interpretation of results": "Interpreting results",
    "Writing (draft)": "Writing (draft)",
    "Writing (final or near-final)": "Writing (final)",
    "Spelling and grammar check": "Spelling / grammar",
    "Presentations/posters/illustrations": "Presentations / figures",
    "Peer-review": "Peer review",
    "Tasks not directly related to my field (e.g., 3D models, IT support, electronics, etc.)":
        "Non-field tasks (IT, 3D…)",
}


# --------------------------------------------------------------------------
# Loading & cleaning
# --------------------------------------------------------------------------
def load_raw(path: Path) -> tuple[pd.DataFrame, str, list[str], list[str]]:
    """Return (answers, survey_title, group_header_row, column_header_row)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter="\t", quotechar='"'))
    rows = [r for r in rows if any(c.strip() for c in r)]
    title = next((c.strip() for c in rows[0] if c.strip()), path.stem)
    groups, columns, body = rows[1], rows[2], rows[3:]
    width = len(columns)
    body = [(r + [""] * width)[:width] for r in body]
    return pd.DataFrame(body, columns=range(width)), title, groups, columns


def find_group(groups: list[str], startswith: str) -> int:
    for i, g in enumerate(groups):
        if g.strip().startswith(startswith):
            return i
    raise ValueError(f"Question group starting with {startswith!r} not found")


def clean(path: Path):
    """Return (clean_df, survey_title, model_cols, use_cols, refrain_cols)."""
    raw, title, groups, columns = load_raw(path)
    names = [c.strip() for c in columns]

    # Locate the three checkbox groups by their group headers
    m0 = find_group(groups, "Which model")
    u0 = find_group(groups, "In which step")
    r0 = find_group(groups, "For which tasks")
    paid_idx = next(i for i in range(m0, u0) if names[i].startswith("Paid subscription"))
    model_idx = list(range(m0, paid_idx))
    use_idx = list(range(u0, r0))
    refrain_idx = list(range(r0, r0 + len(use_idx)))

    df = pd.DataFrame(index=raw.index)
    models, use_cols, refrain_cols = [], [], []

    # Plain columns
    for i, name in enumerate(names):
        if i in model_idx or i in use_idx or i in refrain_idx:
            continue
        if name in RENAME:
            df[RENAME[name]] = raw[i].str.strip()

    # Checkbox columns: "X" -> 1, anything else -> 0
    def to01(s: pd.Series) -> pd.Series:
        return s.str.strip().str.upper().eq("X").astype(int)

    for i in model_idx:
        col = f"model_{names[i]}"
        df[col] = to01(raw[i]); models.append(col)
    for i in use_idx:
        col = f"use_{TASK_SHORT.get(names[i], names[i])}"
        df[col] = to01(raw[i]); use_cols.append(col)
    for i in refrain_idx:
        col = f"refrain_{TASK_SHORT.get(names[i], names[i])}"
        df[col] = to01(raw[i]); refrain_cols.append(col)

    # Ordered categories + numeric scores
    for key, levels in SCALES.items():
        s = df[key].replace("", np.nan)
        df[key] = pd.Categorical(s, categories=levels, ordered=True)
        df[f"{key}_score"] = df[key].cat.codes.replace(-1, np.nan)

    for key in ("role", "field"):
        df[key] = df[key].replace({"": "No answer", "I prefer not to answer": "No answer"})

    # Money: keep digits / decimal point; blank -> NaN
    df["paid_eur"] = pd.to_numeric(
        df["paid_eur"].str.replace(",", ".").str.extract(r"([\d.]+)")[0], errors="coerce"
    )

    df["n_models"] = df[models].sum(axis=1)
    df["n_steps_used"] = df[use_cols].sum(axis=1)
    df["n_steps_refrained"] = df[refrain_cols].sum(axis=1)
    df["id"] = pd.to_numeric(df["id"], errors="coerce")
    return df, title, models, use_cols, refrain_cols


# --------------------------------------------------------------------------
# Report: collects the charts, then writes one HTML page
# --------------------------------------------------------------------------
class Report:
    def __init__(self, png_dir: Path | None = None):
        self.png_dir = png_dir
        self.sections = []          # dicts: anchor, title, note, img (base64 PNG)

    def add(self, fig, name: str, title: str, note: str = ""):
        """Embed a figure in the report (and optionally save it as a PNG)."""
        buf = io.BytesIO()
        fig.savefig(buf, format="png")
        if self.png_dir:
            fig.savefig(self.png_dir / name)
            print("  wrote", self.png_dir / name)
        plt.close(fig)
        png = buf.getvalue()
        # Show at the figure's natural size (PNG is 150 dpi, CSS pixels are 96 per inch),
        # so charts look the same size as in matplotlib and stay sharp on hi-res screens.
        css_width = round(int.from_bytes(png[16:20], "big") * 96 / plt.rcParams["savefig.dpi"])
        self.sections.append({
            "anchor": Path(name).stem, "title": title, "note": note, "width": css_width,
            "img": base64.b64encode(png).decode("ascii"),
        })
        print("  added", title)

    def write(self, path: Path, survey_title: str, stats: list[tuple[str, str]], source: str):
        esc = html.escape
        toc = "\n".join(
            f'<li><a href="#{s["anchor"]}">{esc(s["title"])}</a></li>' for s in self.sections)
        cards = "\n".join(
            f'<section class="card" id="{s["anchor"]}">\n'
            f'  <h2>{i}. {esc(s["title"])}</h2>\n'
            + (f'  <p class="note">{esc(s["note"])}</p>\n' if s["note"] else "")
            + f'  <img src="data:image/png;base64,{s["img"]}" width="{s["width"]}" '
            f'alt="{esc(s["title"])}">\n'
            f'</section>'
            for i, s in enumerate(self.sections, 1))
        tiles = "\n".join(
            f'<div class="stat"><div class="v">{esc(v)}</div><div class="k">{esc(k)}</div></div>'
            for k, v in stats)
        page = PAGE.substitute(
            title=esc(survey_title), toc=toc, cards=cards, stats=tiles, source=esc(source),
            date=datetime.now().strftime("%d %B %Y, %H:%M"),
        )
        path.write_text(page, encoding="utf-8")


PAGE = Template("""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$title — results</title>
<style>
  :root { --text:#191919; --text2:#666; --line:#e6e6e6; --bg:#f6f7f9; --accent:#257de0; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text);
         font: 15px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
  main { max-width: 980px; margin: 0 auto; padding: 40px 20px 60px; }
  header h1 { font-size: 28px; line-height:1.2; margin: 0 0 6px; }
  header .meta { color: var(--text2); margin: 0 0 24px; }
  .stats { display:grid; grid-template-columns: repeat(auto-fit, minmax(160px,1fr));
           gap:12px; margin-bottom: 24px; }
  .stat { background:#fff; border:1px solid var(--line); border-radius:10px; padding:14px 16px; }
  .stat .v { font-size: 24px; font-weight: 700; }
  .stat .k { color: var(--text2); font-size: 13px; }
  nav { background:#fff; border:1px solid var(--line); border-radius:10px;
        padding:14px 18px; margin-bottom: 24px; }
  nav h2 { font-size: 13px; text-transform: uppercase; letter-spacing:.05em;
           color: var(--text2); margin:0 0 6px; }
  nav ol { margin:0; padding-left: 20px; columns: 2; column-gap: 32px; }
  nav a { color: var(--accent); text-decoration: none; }
  nav a:hover { text-decoration: underline; }
  .card { background:#fff; border:1px solid var(--line); border-radius:10px;
          padding:20px 22px; margin-bottom: 20px; scroll-margin-top: 16px; }
  .card h2 { font-size: 18px; margin: 0 0 4px; }
  .card .note { color: var(--text2); margin: 0 0 14px; font-size: 14px; }
  .card img { display:block; max-width:100%; height:auto; margin: 0 auto; }
  footer { color: var(--text2); font-size: 13px; text-align:center; margin-top: 30px; }
  @media (max-width: 640px) { nav ol { columns: 1; } }
  @media print { body { background:#fff; } nav { display:none; }
                 .card { break-inside: avoid; border:none; padding:0; } }
</style>
</head>
<body>
<main>
<header>
  <h1>$title</h1>
  <p class="meta">Survey results · generated $date from <code>$source</code></p>
</header>
<div class="stats">
$stats
</div>
<nav>
  <h2>Charts</h2>
  <ol>
$toc
  </ol>
</nav>
$cards
<footer>Respondents who chose “I prefer not to answer” for role or field are left out
of the by-role and by-field charts.</footer>
</main>
</body>
</html>
""")


# --------------------------------------------------------------------------
# Charts
# --------------------------------------------------------------------------
def label_bars(ax, fmt="{:.0f}", horizontal=True, pad=3):
    for c in ax.containers:
        ax.bar_label(c, fmt=fmt, padding=pad, color=TEXT_2, fontsize=9)


def chart_models(df, models, report, n):
    counts = (df[models].sum().rename(lambda c: c.replace("model_", ""))
              .sort_values(ascending=False))
    fig, ax = plt.subplots(figsize=(7, 4))
    sns.barplot(x=counts.values, y=counts.index, color=BLUE, ax=ax, width=0.7)
    label_bars(ax)
    ax.set(xlabel="Respondents", ylabel="", title=f"Which models people use (n={n})")
    ax.grid(axis="y", visible=False)
    sns.despine(left=True, bottom=True)
    report.add(fig, "01_models.png", "Models used",
               "Number of respondents who ticked each model. One person can tick several.")


# Role colours (kept distinct from the blue/orange used for "use" vs "refrain")
ROLES = ["Post-doc/PI", "Student/Engineer"]
ROLE_PALETTE = {"Post-doc/PI": AQUA, "Student/Engineer": "#6a4ce2"}


def known_roles(df):
    """Drop respondents whose role is 'No answer' (only for by-role charts)."""
    return df[df["role"].isin(ROLES)]


def chart_frequency_by_role(df, report):
    d = known_roles(df[df["frequency"].notna()])
    counts = d["role"].value_counts()
    # Share of each role (each role's bars sum to 100 %)
    share = (d.groupby("role")["frequency"].value_counts(normalize=True)
             .mul(100).rename("share").reset_index())
    share["role"] = share["role"].map(lambda r: f"{r} (n={counts[r]})")
    hue_order = [f"{r} (n={counts[r]})" for r in ROLES if r in counts]
    palette = {f"{r} (n={counts[r]})": c for r, c in ROLE_PALETTE.items() if r in counts}
    fig, ax = plt.subplots(figsize=(7, 4))
    sns.barplot(data=share, x="frequency", y="share", hue="role", order=SCALES["frequency"],
                hue_order=hue_order, palette=palette, ax=ax)
    label_bars(ax, fmt="{:.0f}%")
    ax.set(xlabel="", ylabel="% of role")
    ax.set_title("How often people use generative AI, by role", pad=26)
    ax.legend(title="", frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2)
    ax.grid(axis="x", visible=False)
    sns.despine(left=True)
    report.add(fig, "02_frequency_by_role.png", "Usage frequency by role",
               "Share of each role choosing each answer; each role's bars add up to 100 %.")


ANSWER_ORDER = ["Use AI", "Don't use AI", "Refrain from using AI"]
ANSWER_COLORS = {"Use AI": BLUE, "Don't use AI": "#c9c9c9", "Refrain from using AI": ORANGE}


def task_answers(d, use_cols):
    """Long table: one row per respondent x task with Use / Don't use / Refrain.
    Someone who ticked both 'use' and 'refrain' for a task counts as 'Use AI'."""
    rows = []
    for c in use_cols:
        task = c.replace("use_", "")
        use, ref = d[c] == 1, d[f"refrain_{task}"] == 1
        ans = np.where(use, "Use AI", np.where(ref, "Refrain from using AI", "Don't use AI"))
        rows.append(pd.DataFrame({"id": d["id"], "role": d["role"], "task": task, "answer": ans}))
    return pd.concat(rows, ignore_index=True)


def chart_task_use_by_field(df, use_cols, report):
    """Stacked bars per field: for each task, % who use / don't use / refrain from AI."""
    d = df[df["field"] != "No answer"]
    counts = d["field"].value_counts()
    fields = sorted(counts.index)
    tasks = [c.replace("use_", "") for c in use_cols]                   # survey order
    long = task_answers(d.assign(role=d["field"]), use_cols)            # 'role' column holds the field here
    share = (pd.crosstab([long["role"], long["task"]], long["answer"], normalize="index") * 100)
    share = share.reindex(columns=ANSWER_ORDER, fill_value=0)

    fig, axes = plt.subplots(1, len(fields), figsize=(13, 6.5), sharey=True, squeeze=False)
    axes = axes[0]
    y = np.arange(len(tasks))
    for ax, field in zip(axes, fields):
        r = share.loc[field].reindex(tasks)
        left = np.zeros(len(tasks))
        for answer in ANSWER_ORDER:                                     # Use | Don't use | Refrain
            bars = ax.barh(y, r[answer], left=left, height=0.75, color=ANSWER_COLORS[answer],
                           edgecolor="white", linewidth=1.5, label=answer)
            labels = [f"{v:.0f}%" if v >= 8 else "" for v in r[answer]]
            ax.bar_label(bars, labels=labels, label_type="center", fontsize=8.5,
                         color="white" if answer != "Don't use AI" else TEXT)
            left += r[answer].values
        ax.set_yticks(y, tasks)
        ax.set(xlabel="% of field", ylabel="", xlim=(0, 100), ylim=(len(tasks) - 0.5, -0.5))
        ax.set_title(f"{field} (n={counts[field]})", fontsize=11)
        ax.grid(False)
        ax.tick_params(axis="y", length=0)
        sns.despine(ax=ax, left=True, bottom=True)
    axes[0].legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.06), ncol=3)
    fig.suptitle("Use of AI for each task, by field", x=0.01, ha="left",
                 fontweight="bold", fontsize=13, y=1.02)
    report.add(fig, "03_task_use_by_field.png", "Use of AI for each research task, by field",
               "For each task, the share of the field who use AI, don't use it, or deliberately "
               "refrain from it. Ticking both 'use' and 'refrain' counts as 'use'.")


def chart_confidence_vs_expertise(df, report):
    d = df.dropna(subset=["confidence", "expertise"])
    # Share within each expertise level: every column sums to 100 %
    ct = pd.crosstab(d["confidence"], d["expertise"], normalize="columns") * 100
    ct = ct.reindex(index=SCALES["confidence"][::-1], columns=SCALES["expertise"], fill_value=0)
    counts = d["expertise"].value_counts()
    ct.columns = [f"{c}\n(n={counts[c]})" for c in ct.columns]
    fig, ax = plt.subplots(figsize=(6, 4.5))
    sns.heatmap(ct, annot=True, fmt=".0f", cmap=SEQ_CMAP, vmin=0, vmax=100,
                linewidths=2, linecolor="white",
                cbar_kws={"label": "% of expertise level"}, ax=ax)
    ax.set(xlabel="Self-rated expertise", ylabel="Confidence in answers",
           title="Confidence vs. self-rated expertise (% per column)")
    ax.tick_params(axis="both", length=0)
    report.add(fig, "04_confidence_vs_expertise.png", "Confidence vs. self-rated expertise",
               "Each column adds up to 100 %: how confident people at each expertise level are "
               "in AI's answers.")


def chart_ethics_by_frequency(df, report):
    d = df[df["ethics"].notna() & df["frequency"].notna()]
    ct = pd.crosstab(d["ethics"], d["frequency"]).reindex(
        index=SCALES["ethics"], columns=SCALES["frequency"], fill_value=0)
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    sns.heatmap(ct, annot=True, fmt="d", cmap=SEQ_CMAP, linewidths=2, linecolor="white",
                cbar_kws={"label": "Respondents"}, ax=ax)
    ax.set(xlabel="Usage frequency", ylabel="",
           title="Is it ethically justifiable? (by usage frequency)")
    ax.tick_params(axis="both", length=0)
    report.add(fig, "05_ethics_by_frequency.png", "Ethical justifiability by usage frequency",
               "Number of respondents for each combination of answers.")


def chart_ethics_by_role(df, report):
    d = known_roles(df[df["ethics"].notna()])
    share = (d.groupby("role")["ethics"].value_counts(normalize=True)
             .mul(100).rename("share").reset_index())
    counts = d["role"].value_counts()
    share["role"] = share["role"].map(lambda r: f"{r} (n={counts[r]})")
    hue_order = [f"{r} (n={counts[r]})" for r in ROLES if r in counts]
    palette = {f"{r} (n={counts[r]})": c for r, c in ROLE_PALETTE.items() if r in counts}
    fig, ax = plt.subplots(figsize=(8, 4.2))
    sns.barplot(data=share, x="ethics", y="share", hue="role", order=SCALES["ethics"],
                hue_order=hue_order, palette=palette, ax=ax, width=0.75, gap=0.1)
    label_bars(ax, fmt="{:.0f}%")
    ax.set(xlabel="", ylabel="% of role")
    ax.set_title("Is it ethically justifiable? (by role in the lab)", pad=26)
    ax.set_xticks(ax.get_xticks(), [s.replace(" Justifiable", "\njustifiable") for s in SCALES["ethics"]])
    ax.legend(title="", frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2)
    ax.grid(axis="x", visible=False)
    sns.despine(left=True)
    report.add(fig, "06_ethics_by_role.png", "Ethical justifiability by role",
               "Share of each role choosing each answer; each role's bars add up to 100 %.")


def spend_bounds(values: pd.Series) -> list[int]:
    """Upper bounds of the spending ranges for the amounts > 0 in `values`.

    Starts with one 1–10 € range, then grows on a log scale (1-2-5 steps):
    11–20, 21–50, 51–100, 101–200 ... An empty range is merged into the next
    one up (e.g. nobody at 11–20 -> one 11–50 range), so every bar has people in it."""
    paid = values[values > 0]
    if paid.empty:
        return []
    grid, mag = [], 10
    while not grid or grid[-1] < paid.max():
        for f in (1, 2, 5):
            grid.append(f * mag)
            if grid[-1] >= paid.max():
                break
        mag *= 10
    lows = [0] + grid[:-1]
    # Keep a bound only if someone falls in its range; dropping it merges the range upward
    return [hi for lo, hi in zip(lows, grid) if ((paid > lo) & (paid <= hi)).any()]


def spend_labels(bounds: list[int], has_zero: bool) -> list[str]:
    """'0 €' (if anyone answered 0), then one label per range, upper bound included."""
    lows = [1] + [b + 1 for b in bounds[:-1]]
    return (["0 €"] if has_zero else []) + [f"{lo}–{hi} €" for lo, hi in zip(lows, bounds)]


def spend_range(v: float, bounds: list[int], labels: list[str]) -> str:
    if v == 0:
        return labels[0]
    offset = len(labels) - len(bounds)          # 1 if there is a '0 €' bar, else 0
    return labels[offset + next(i for i, b in enumerate(bounds) if v <= b)]


def chart_paid(df, report):
    d = known_roles(df.dropna(subset=["paid_eur"])).copy()
    if d.empty:
        print("  skipped monthly spending (nobody answered)")
        return
    bounds = spend_bounds(d["paid_eur"])
    labels = spend_labels(bounds, has_zero=(d["paid_eur"] == 0).any())
    d["amount"] = pd.Categorical(d["paid_eur"].map(lambda v: spend_range(v, bounds, labels)),
                                 categories=labels)
    counts = pd.crosstab(d["amount"], d["role"], dropna=False).reindex(
        index=labels, columns=ROLES, fill_value=0)

    fig, ax = plt.subplots(figsize=(max(6, 1.1 * len(labels) + 2), 4))
    x = np.arange(len(labels))
    bottom = np.zeros(len(labels))
    for role in ROLES:
        ax.bar(x, counts[role], bottom=bottom, width=0.7, color=ROLE_PALETTE[role],
               edgecolor="white", linewidth=2, label=role)
        bottom += counts[role].values
    for i, v in enumerate(bottom):
        if v:
            ax.text(i, v + 0.2, f"{v:.0f}", ha="center", va="bottom", color=TEXT_2, fontsize=9)
    ax.set_xticks(x, labels)
    ax.set(xlabel="Paid subscriptions, € / month (log-scale ranges)", ylabel="Respondents")
    ax.set_title(f"Monthly spend on AI subscriptions (answered by {len(d)})", pad=32)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, title="", frameon=False)
    ax.grid(axis="x", visible=False)
    sns.despine(left=True)
    report.add(fig, "07_monthly_spending.png", "Monthly spend on AI subscriptions",
               "Total € per month across all paid services. Ranges grow on a log scale "
               "(1–10, 11–20, 21–50, 51–100 € …, upper bound included); a range nobody "
               "falls in is merged into the next one up. Blank answers are left out.")


def chart_correlations(df, report):
    d = df.copy()
    # Role as a 0/1 category: 1 = Post-doc/PI, 0 = Student/Engineer, "No answer" left blank
    d["role_pi"] = d["role"].map({"Post-doc/PI": 1, "Student/Engineer": 0})
    cols = {
        "role_pi": "Role (PI = 1)", "frequency_score": "Frequency",
        "confidence_score": "Confidence", "expertise_score": "Expertise",
        "ethics_score": "Ethics", "paid_eur": "€ / month", "n_models": "# models",
        "n_steps_used": "# tasks used", "n_steps_refrained": "# tasks refrained",
    }
    corr = d[list(cols)].rename(columns=cols).corr()
    fig, ax = plt.subplots(figsize=(8, 6.5))
    sns.heatmap(corr, annot=True, fmt=".2f", cmap="coolwarm", vmin=-1, vmax=1,
                square=True, ax=ax, cbar_kws={"label": "Pearson r"})
    ax.set(title="Correlation between answers")
    report.add(fig, "08_correlations.png", "Correlation between answers",
               "Pearson correlation between the numeric scores (scales coded 0, 1, 2…). "
               "Red = move together, blue = move in opposite directions.")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def headline_stats(df) -> list[tuple[str, str]]:
    n = len(df)
    freq = df["frequency"].dropna()
    regular = freq.isin(["Frequently", "Every day"]).mean() * 100 if len(freq) else np.nan
    paid = df["paid_eur"].dropna()
    paying = (paid > 0).mean() * 100 if len(paid) else np.nan
    fmt = lambda v: "–" if pd.isna(v) else f"{v:.0f} %"
    return [
        ("responses", str(n)),
        ("use AI frequently or every day", fmt(regular)),
        ("pay for a subscription", fmt(paying)),
        ("models used per person (median)", f"{df['n_models'].median():.0f}"),
    ]


def find_tsv(folder: Path) -> Path:
    """Newest .tsv in the folder (the original survey export)."""
    found = sorted(folder.glob("*.tsv"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not found:
        raise SystemExit(f"No .tsv file found in {folder} - put the survey export there.")
    if len(found) > 1:
        print(f"Several .tsv files found, using the newest: {found[0].name}")
    return found[0]


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tsv", type=Path, nargs="?",
                    help="survey export (.tsv). Default: newest .tsv in this script's folder")
    ap.add_argument("-o", "--out", type=Path, default=None,
                    help="HTML report path (default: '<export name>_report.html' next to the .tsv)")
    ap.add_argument("--png", type=Path, default=None, metavar="FOLDER",
                    help="also save each chart as a PNG in this folder")
    args = ap.parse_args()

    tsv = args.tsv or find_tsv(here)
    out = args.out or tsv.with_name("index.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.png:
        args.png.mkdir(parents=True, exist_ok=True)

    df, title, models, use_cols, refrain_cols = clean(tsv)
    n = len(df)
    clean_csv = tsv.with_name(f"{tsv.stem}_clean.csv")
    df.to_csv(clean_csv, index=False, encoding="utf-8-sig")   # utf-8-sig so Excel shows accents
    print(f"Read {tsv.name}: {n} responses")
    print(f"Clean CSV -> {clean_csv}")

    report = Report(png_dir=args.png)
    chart_models(df, models, report, n)
    chart_frequency_by_role(df, report)
    chart_task_use_by_field(df, use_cols, report)
    chart_confidence_vs_expertise(df, report)
    chart_ethics_by_frequency(df, report)
    chart_ethics_by_role(df, report)
    chart_paid(df, report)
    chart_correlations(df, report)

    report.write(out, title, headline_stats(df), tsv.name)
    print(f"Report    -> {out}")


if __name__ == "__main__":
    main()