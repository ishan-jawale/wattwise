"""Build the WattWise results report (HTML) from clustering/output/.

    .venv/bin/python clustering/report.py

Writes clustering/output/report.html. Rerun after any change to the clustering runs.
Add a line to CHANGES when a result or a decision changes.
"""
import html
import json

import numpy as np
import pandas as pd
from sklearn.metrics import adjusted_rand_score

from kmeans_reference import HOURS, OUT, load

CHANGES = [
    "First version: winter reference against full period (k = 6, coverage 0.8), label overlap on the "
    "9,450 shared winter days, and the 18-run coverage x k sweep.",
    "Full period is now the main run, winter the comparison. k sweep run on the full period: no elbow, "
    "silhouette 0.114 to 0.121, k = 6 kept because its six centroids are distinct.",
    "k extended to 3-10 in the score sweep and the robustness sweep (48 runs). For k >= 4 the top evening routine has L 1.47-1.64. At k = 3 the single wide evening cluster has L 1.34-1.39. At k = 9-10, clusters copy the evening routine at the same hour. k = 6 stays.",
    "Added \"What k-means sees\": 40 real days behind each centroid, and a 2-D PCA map of 2,500 days colored by routine.",
    "Added home 62 appliance breakdown of the 17:00-20:00 window per routine (clustering/appliances.py).",
    "Plug hold rule changed from 10 to 65 minutes after reading the IDEAL docs. Plugs now 63% of home 62 energy (was 41%). Washing machine + dishwasher still 48-54% of the extra evening-peak energy.",
    "Plug, temperature and mains data fetched for all 39 enhanced homes. Cross-home appliance comparison added (clustering/appliances_all.py): laundry and dishwasher about a quarter of the extra evening-peak energy, not half.",
]

F_COLOR, W_COLOR = "var(--s1)", "var(--s2)"  # main run (full) is series 1


def esc(s):
    return html.escape(str(s))


def pct(x, d=0):
    return f"{100 * x:.{d}f}%"


def read_run(window):
    s = pd.read_csv(OUT / f"{window}_summary.csv")
    run = dict(line.strip().split("=", 1) for line in open(OUT / f"{window}_run.txt").read().split()
               if "=" in line)
    return s, run


def line_chart(series, width=300, height=150, ymax=None, title=""):
    """series: list of (values24, color, dash, label). Returns SVG with the 17-20 window shaded."""
    l, r, t, b = 34, 8, 8, 22
    pw, ph = width - l - r, height - t - b
    ymax = ymax or max(max(v) for v, *_ in series) * 1.1
    x = lambda h: l + pw * h / 23
    y = lambda v: t + ph * (1 - v / ymax)
    step = 0.05 if ymax > 0.12 else 0.02
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">',
           f'<rect x="{x(17):.1f}" y="{t}" width="{x(20) - x(17):.1f}" height="{ph}" fill="var(--band)"/>']
    for v in np.arange(0, ymax + 1e-9, step):
        out.append(f'<line x1="{l}" x2="{width - r}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--grid)"/>'
                   f'<text x="{l - 4}" y="{y(v) + 3:.1f}" class="tick" text-anchor="end">{100 * v:.0f}%</text>')
    for h in range(0, 24, 3):
        out.append(f'<text x="{x(h):.1f}" y="{height - 6}" class="tick" text-anchor="middle">{h:02d}</text>')
    out.append(f'<line x1="{l}" x2="{width - r}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="var(--axis)"/>')
    for vals, color, dash, label in series:
        pts = " ".join(f"{x(h):.1f},{y(v):.1f}" for h, v in enumerate(vals))
        out.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2" '
                   f'stroke-dasharray="{dash}" stroke-linejoin="round"/>')
        for h, v in enumerate(vals):
            out.append(f'<circle cx="{x(h):.1f}" cy="{y(v):.1f}" r="7" fill="transparent">'
                       f'<title>{esc(label)}, {h:02d}:00: {pct(v, 1)} of the day</title></circle>')
    out.append("</svg>")
    return "".join(out)


def leverage_bars(s, color, width=360):
    l, row, t = 150, 26, 6
    xmax = 1.8
    height = t + row * len(s) + 22
    pw = width - l - 40
    x = lambda v: l + pw * v / xmax
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Peak leverage per routine">']
    for v in [0, 0.5, 1.0, 1.5]:
        out.append(f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{t}" y2="{height - 18}" '
                   f'stroke="{"var(--axis)" if v == 1 else "var(--grid)"}" '
                   f'stroke-dasharray="{"4 3" if v == 1 else ""}"/>'
                   f'<text x="{x(v):.1f}" y="{height - 4}" class="tick" text-anchor="middle">{v:.1f}</text>')
    for i, r in enumerate(s.itertuples()):
        yy = t + i * row
        hot = r.leverage > 1
        out.append(f'<text x="{l - 8}" y="{yy + 16}" class="lab" text-anchor="end">{esc(r.name)}</text>'
                   f'<rect x="{l}" y="{yy + 5}" width="{x(r.leverage) - l:.1f}" height="14" rx="3" '
                   f'fill="{color}" opacity="{1 if hot else 0.45}">'
                   f'<title>{esc(r.name)}: L = {r.leverage:.2f} ({pct(r.share_of_peak, 1)} of peak from '
                   f'{pct(r.share_of_use, 1)} of use)</title></rect>'
                   f'<text x="{x(r.leverage) + 5:.1f}" y="{yy + 16}" class="val">{r.leverage:.2f}</text>')
    out.append("</svg>")
    return "".join(out)


def heatmap(ct, wnames, fnames):
    cw, ch, l, t = 64, 34, 150, 92
    width, height = l + cw * len(fnames) + 60, t + ch * len(wnames) + 8
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Label overlap" class="wide">']
    for j, n in enumerate(fnames):
        cx = l + j * cw + cw / 2
        out.append(f'<text transform="translate({cx:.1f},{t - 8}) rotate(-35)" class="lab">{esc(n)}</text>')
    for i, n in enumerate(wnames):
        out.append(f'<text x="{l - 8}" y="{t + i * ch + ch / 2 + 4}" class="lab" text-anchor="end">{esc(n)}</text>')
        for j in range(len(fnames)):
            v = ct[i, j]
            out.append(f'<rect x="{l + j * cw + 1}" y="{t + i * ch + 1}" width="{cw - 2}" height="{ch - 2}" rx="3" '
                       f'fill="var(--s1)" fill-opacity="{0.06 + 0.94 * v:.2f}">'
                       f'<title>{pct(v)} of winter "{esc(n)}" days are "{esc(fnames[j])}" in the full run</title></rect>'
                       f'<text x="{l + j * cw + cw / 2}" y="{t + i * ch + ch / 2 + 4}" text-anchor="middle" '
                       f'class="cell{" on" if v > 0.5 else ""}">{pct(v) if v >= 0.01 else "·"}</text>')
    out.append("</svg>")
    return "".join(out)


def k_chart(series, lo, hi, fmt, width=320, height=190, title=""):
    """series: list of (ks, values, color, dash, label). x axis is k; k = 6 is marked."""
    l, r, t, b = 44, 34, 10, 24
    pw, ph = width - l - r, height - t - b
    kmin, kmax = 3, 10
    x = lambda k: l + pw * (k - kmin) / (kmax - kmin)
    y = lambda v: t + ph * (1 - (v - lo) / (hi - lo))
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">',
           f'<line x1="{x(6):.1f}" x2="{x(6):.1f}" y1="{t}" y2="{t + ph}" stroke="var(--axis)" stroke-dasharray="4 3"/>']
    for v in np.linspace(lo, hi, 5):
        out.append(f'<line x1="{l}" x2="{width - r}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--grid)"/>'
                   f'<text x="{l - 5}" y="{y(v) + 3:.1f}" class="tick" text-anchor="end">{fmt(v)}</text>')
    for k in range(kmin, kmax + 1):
        out.append(f'<text x="{x(k):.1f}" y="{height - 6}" class="tick" text-anchor="middle">{k}</text>')
    for ks_, vals, color, dash, label in series:
        pts = [(x(k), y(v)) for k, v in zip(ks_, vals) if pd.notna(v)]
        if not pts:
            continue
        out.append(f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in pts)}" fill="none" stroke="{color}" '
                   f'stroke-width="2" stroke-dasharray="{dash}" stroke-linejoin="round"/>')
        for k, v in zip(ks_, vals):
            if pd.notna(v):
                out.append(f'<circle cx="{x(k):.1f}" cy="{y(v):.1f}" r="3" fill="{color}"/>'
                           f'<circle cx="{x(k):.1f}" cy="{y(v):.1f}" r="8" fill="transparent">'
                           f'<title>{esc(label)}, k = {k}: {fmt(v)}</title></circle>')
    out.append("</svg>")
    return "".join(out)


def progress_banner():
    f = OUT / "progress.json"
    if not f.exists():
        return ""
    p = json.loads(f.read_text())
    if p["done"] >= p["total"]:
        return ""
    return (f'<div class="running"><b>Running: {esc(p["task"])}</b> · {p["done"]} of {p["total"]} done · now {esc(p["detail"])}'
            f'<div class="bar"><i style="width:{100 * p["done"] / p["total"]:.0f}%"></i></div>'
            f'<span>Numbers below update as each run finishes.</span></div>')


def day_panels(days, centers, names, n=40, width=300, height=150):
    """One panel per cluster: n random real days (thin) behind the centroid (thick)."""
    l, r, t, b = 34, 8, 8, 22
    pw, ph = width - l - r, height - t - b
    ymax = 0.30
    x = lambda h: l + pw * h / 23
    y = lambda v: t + ph * (1 - min(v, ymax) / ymax)
    out = []
    for c in range(len(centers)):
        g = days[days.cluster == c]
        g = g.sample(n=min(n, len(g)), random_state=6242)
        svg = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(names[c])}: sample days">',
               f'<rect x="{x(17):.1f}" y="{t}" width="{x(20) - x(17):.1f}" height="{ph}" fill="var(--band)"/>']
        for v in [0, 0.1, 0.2, 0.3]:
            svg.append(f'<line x1="{l}" x2="{width - r}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--grid)"/>'
                       f'<text x="{l - 4}" y="{y(v) + 3:.1f}" class="tick" text-anchor="end">{100 * v:.0f}%</text>')
        for h in range(0, 24, 3):
            svg.append(f'<text x="{x(h):.1f}" y="{height - 6}" class="tick" text-anchor="middle">{h:02d}</text>')
        for row in g[HOURS].to_numpy(float):
            svg.append(f'<polyline points="{" ".join(f"{x(h):.1f},{y(v):.1f}" for h, v in enumerate(row))}" '
                       f'fill="none" stroke="var(--muted)" stroke-width="1" opacity="0.25"/>')
        svg.append(f'<polyline points="{" ".join(f"{x(h):.1f},{y(v):.1f}" for h, v in enumerate(centers[c]))}" '
                   f'fill="none" stroke="var(--c{c})" stroke-width="2.5"/></svg>')
        out.append(f'<figure class="pair"><figcaption><span class="rt"><i class="dot" style="background:var(--c{c})"></i>'
                   f'{esc(names[c])}</span><span class="lv">{len(days[days.cluster == c]):,} days</span></figcaption>'
                   f'{"".join(svg)}</figure>')
    return "".join(out)


def pca_scatter(days, centers, names, n=2500, width=620, height=420):
    """Days projected on the first two principal components, colored by cluster."""
    from sklearn.decomposition import PCA
    g = days.sample(n=min(n, len(days)), random_state=6242)
    pca = PCA(n_components=2, random_state=6242).fit(days[HOURS].to_numpy(float))
    P, Cp = pca.transform(g[HOURS].to_numpy(float)), pca.transform(centers)
    lo, hi = np.percentile(P, [0.5, 99.5], axis=0)
    l, r, t, b = 22, 16, 16, 30
    pw, ph = width - l - r, height - t - b
    x = lambda v: l + pw * (v - lo[0]) / (hi[0] - lo[0])
    y = lambda v: t + ph * (1 - (v - lo[1]) / (hi[1] - lo[1]))
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Days on the first two principal components">',
           f'<rect x="{l}" y="{t}" width="{pw}" height="{ph}" fill="none" stroke="var(--grid)"/>']
    for (a, bb), c in zip(P, g.cluster.to_numpy()):
        if lo[0] <= a <= hi[0] and lo[1] <= bb <= hi[1]:
            out.append(f'<circle cx="{x(a):.1f}" cy="{y(bb):.1f}" r="2.2" fill="var(--c{c})" opacity="0.55"/>')
    for c, (a, bb) in enumerate(Cp):
        out.append(f'<circle cx="{x(a):.1f}" cy="{y(bb):.1f}" r="8" fill="var(--c{c})" stroke="var(--fg)" stroke-width="2">'
                   f'<title>centroid: {esc(names[c])}</title></circle>'
                   f'<text x="{x(a) + 12:.1f}" y="{y(bb) + (-8 if c % 2 else 16):.1f}" class="lab">{esc(names[c])}</text>')
    ev = pca.explained_variance_ratio_
    out.append(f'<text x="{l + pw / 2}" y="{height - 8}" class="tick" text-anchor="middle">component 1 ({pct(ev[0])} of variance)</text>'
               f'<text transform="translate(10,{t + ph / 2}) rotate(-90)" class="tick" text-anchor="middle">component 2 ({pct(ev[1])})</text></svg>')
    return "".join(out), ev


APP_PARTS = [("fridgefreezer", "fridge-freezer", "var(--c2)"), ("kettle", "kettle", "var(--c3)"),
             ("washingmachine", "washing machine", "var(--c1)"), ("dishwasher", "dishwasher", "var(--c0)"),
             ("other", "everything else", "var(--axis)")]


def appliance_section(home=62):
    f = OUT / f"home{home}_appliance_peak.csv"
    if not f.exists():
        return ""
    a = pd.read_csv(f).sort_values("cluster")
    a["other_wh_per_day"] = a.other_wh_per_day + a.get("vacuumcleaner_wh_per_day", 0)
    width, l, row, t = 640, 150, 30, 8
    xmax = float(np.ceil(a.peak_wh_per_day.max() / 500) * 500)
    pw = width - l - 60
    height = t + row * len(a) + 24
    x = lambda v: l + pw * v / xmax
    svg = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Home {home}: 17:00-20:00 energy by appliance">']
    for v in np.arange(0, xmax + 1, 500):
        svg.append(f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{t}" y2="{height - 18}" stroke="var(--grid)"/>'
                   f'<text x="{x(v):.1f}" y="{height - 4}" class="tick" text-anchor="middle">{v / 1000:.1f} kWh</text>')
    for i, r in enumerate(a.itertuples()):
        yy = t + i * row
        svg.append(f'<text x="{l - 8}" y="{yy + 17}" class="lab" text-anchor="end">{esc(r.routine)}</text>')
        x0 = 0.0
        for key, label, color in APP_PARTS:
            v = getattr(r, f"{key}_wh_per_day")
            svg.append(f'<rect x="{x(x0):.1f}" y="{yy + 5}" width="{max(x(x0 + v) - x(x0) - 1.5, 0):.1f}" height="16" '
                       f'fill="{color}"><title>{esc(r.routine)}: {label} {v:.0f} Wh per day in 17:00-20:00 '
                       f'({pct(v / r.peak_wh_per_day)})</title></rect>')
            x0 += v
        svg.append(f'<text x="{x(x0) + 6:.1f}" y="{yy + 17}" class="val">{r.peak_wh_per_day / 1000:.2f} ({r.days} d)</text>')
    svg.append("</svg>")
    key = "".join(f'<span><i class="sq" style="background:{c}"></i>{lab}</span>' for _, lab, c in APP_PARTS)

    base = a[a.routine == "daytime/steady"].iloc[0]
    ev = a[a.routine.isin(["early evening peak", "evening peak"])]
    extra = (ev.peak_wh_per_day - base.peak_wh_per_day)
    shift = (ev.washingmachine_wh_per_day + ev.dishwasher_wh_per_day
             - base.washingmachine_wh_per_day - base.dishwasher_wh_per_day)
    h = pd.read_csv(OUT / f"home{home}_appliance_hours.csv")
    kettle_pk = h.loc[h.hour.isin([17, 18, 19]), "kettle"].sum()
    cross = ""
    cf = OUT / "appliance_peak_summary.csv"
    if cf.exists():
        c = pd.read_csv(cf)
        tot = c[c.part == "peak_wh"].iloc[0]
        c = c[c.part != "peak_wh"]
        body = "".join(f"<tr><td>{esc(r.part)}</td><td>{r.homes_with_data}</td><td>{r.other_days_wh:.0f}</td>"
                       f"<td>{r.evening_days_wh:.0f}</td><td>{r.extra_wh_mean:+.0f}</td></tr>" for r in c.itertuples())
        cross = f"""<h3 style="margin:8px 0 0;font-size:17px">All enhanced homes</h3>
  <p>Same comparison inside each of {int(tot.homes_with_data)} enhanced homes (at least 10 evening-peak and 10 other days):
  evening-peak days use {tot.evening_days_wh / 1000:.2f} kWh in 17:00–20:00 against {tot.other_days_wh / 1000:.2f} kWh on the same home's other days,
  {tot.extra_wh_mean / 1000:.2f} kWh more. Each appliance group is averaged only over homes and days where its plugs reported.</p>
  <div class="tw" style="max-width:660px"><table><thead><tr><th>Group</th><th>Homes</th><th>Other days Wh</th><th>Evening-peak days Wh</th><th>Extra Wh</th></tr></thead>
  <tbody>{body}</tbody></table></div>
  <ul>
    <li>Laundry and the dishwasher each add about 170 Wh on evening-peak days, together roughly a quarter of the extra.
      Home 62, where they were about half, is not typical.</li>
    <li>Most of the extra comes from loads without a plug: the cooker and hob, lights, TV and other wired loads.</li>
    <li>Electric heating is large but only 2 homes have a heater plug. Do not generalise it.</li>
    <li>Plugs report on only about 44% of labelled days (median), so each group rests on fewer days than the table of routines.</li>
  </ul>"""

    return f"""<section>
  <h2>Inside the evening peak: one home's appliances</h2>
  <p>Home {home} is the only local home with appliance plugs (fridge-freezer, kettle, washing machine, dishwasher, vacuum).
  Each bar is the home's mean energy in 17:00–20:00 on days of one routine, split by appliance. "Everything else" is the
  whole-home meter minus the plugs: cooker, lights, TV and all unplugged loads.</p>
  <div class="key">{key}</div>
  <div class="scroll" style="max-width:660px">{"".join(svg)}</div>
  <ul>
    <li>On evening-peak days the home uses {extra.min() / 1000:.1f} to {extra.max() / 1000:.1f} kWh more in 17:00–20:00 than on
      daytime/steady days. The washing machine and dishwasher supply {pct((shift / extra).min())} to {pct((shift / extra).max())} of that extra.
      In this home, many evening-peak days are laundry and dishwasher evenings. Those loads can move to another hour.</li>
    <li>The fridge-freezer is about the same on every routine. It sets the base load and does not make the peak.</li>
    <li>{pct(kettle_pk)} of the kettle's energy falls in 17:00–20:00 (the window is 12.5% of the day).</li>
    <li>Limits: one home, {int(a.days.sum())} labelled days. Plugs report "on change (or approx every hour)" (IDEAL docs), so each reading is held up to 65 minutes.
      With that rule the plugs cover 63% of the home's energy but exceed the whole-home meter in 3.7% of minutes, and the fridge-freezer
      averages 109 W, which looks high. With a 10-minute hold they cover 41%. The washing machine and dishwasher result (48–54%) is the same under both rules.</li>
  </ul>
  {cross}
</section>
"""


def table(df, cols, fmts, hot=None):
    head = "".join(f"<th>{esc(c)}</th>" for c in cols.values())
    rows = []
    for r in df.itertuples():
        cls = ' class="hot"' if hot and hot(r) else ""
        cells = "".join(f"<td>{fmts.get(c, str)(getattr(r, c))}</td>" for c in cols)
        rows.append(f"<tr{cls}>{cells}</tr>")
    return f'<div class="tw"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def main():
    ws, wrun = read_run("winter")
    fs, frun = read_run("full")
    sw = pd.read_csv(OUT / "sweep.csv")
    ks = pd.read_csv(OUT / "full_k_scores.csv")
    wks = pd.read_csv(OUT / "winter_k_scores.csv")
    wl = pd.read_csv(OUT / "winter_labels.csv")
    fl = pd.read_csv(OUT / "full_labels.csv")

    # rows: main (full) routine, columns: winter routine, on the winter days both runs label
    m = wl.merge(fl, on=["homeid", "date"], suffixes=("_w", "_f"))
    ct = pd.crosstab(m.cluster_f, m.cluster_w, normalize="index").reindex(
        index=range(len(fs)), columns=range(len(ws)), fill_value=0).to_numpy()
    overlap_ari = adjusted_rand_score(m.cluster_w, m.cluster_f)
    partner = ct.argmax(axis=1)
    ftop, wtop = fs.leverage.idxmax(), ws.leverage.idxmax()

    winter_days, full_days = load("winter", verbose=False), load("full", verbose=False)
    wmean, fmean = winter_days[HOURS].mean().to_numpy(), full_days[HOURS].mean().to_numpy()
    wpeak, fpeak = wmean[17:20].sum(), fmean[17:20].sum()

    C = lambda s, i: s.loc[i, HOURS].to_numpy(float)
    ymax = max(ws[HOURS].to_numpy().max(), fs[HOURS].to_numpy().max()) * 1.08
    pairs = []
    for i in range(len(fs)):
        j = partner[i]
        second = np.argsort(ct[i])[-2]
        note = (f'In winter, {pct(ct[i, j])} of its days are <b>{esc(ws.name[j])}</b>'
                + (f', {pct(ct[i, second])} <b>{esc(ws.name[second])}</b>' if ct[i, second] >= 0.2 else ""))
        svg = line_chart([(C(fs, i), F_COLOR, "", f"full {fs.name[i]}"),
                          (C(ws, j), W_COLOR, "5 3", f"winter {ws.name[j]}")], ymax=ymax,
                         title=f"full {fs.name[i]} against winter {ws.name[j]}")
        pairs.append(f'<figure class="pair"><figcaption><span class="rt">{esc(fs.name[i])}</span>'
                     f'<span class="lv">L {fs.leverage[i]:.2f} · winter {ws.leverage[j]:.2f}</span></figcaption>'
                     f'{svg}<p class="note">{note}</p></figure>')

    mean_svg = line_chart([(fmean, F_COLOR, "", "full-period mean day"), (wmean, W_COLOR, "5 3", "winter mean day")],
                          width=620, height=220, title="Mean daily profile")

    top = sw.top_routine_L
    lev_cols = {"name": "Routine", "share_of_days": "Days", "share_of_use": "Use", "share_of_peak": "Peak",
                "leverage": "L", "weekend_share": "Weekend", "heated_home_share": "Shower/heater home"}
    f2 = lambda v: f"{v:.2f}"
    p1 = lambda v: pct(v, 1)
    lev_fmts = {"share_of_days": p1, "share_of_use": p1, "share_of_peak": p1, "leverage": f2,
                "weekend_share": pct, "heated_home_share": pct, "name": esc}
    hot = lambda r: r.leverage > 1

    fs_peak = fs[fs.leverage > 1]

    fdays = full_days.merge(fl.assign(date=pd.to_datetime(fl.date)), on=["homeid", "date"])
    fcent = fs[HOURS].to_numpy(float)
    panels_html = day_panels(fdays, fcent, list(fs.name))
    pca_svg, pca_ev = pca_scatter(fdays, fcent, list(fs.name))

    score_charts = []
    for col, name, fmt in [("silhouette", "Silhouette (higher is better)", lambda v: f"{v:.3f}"),
                           ("davies_bouldin", "Davies-Bouldin (lower is better)", lambda v: f"{v:.2f}"),
                           ("inertia", "Inertia (look for an elbow)", lambda v: f"{v:.0f}")]:
        vals = pd.concat([ks[col], wks[col]])
        pad = (vals.max() - vals.min()) * 0.1
        svg = k_chart([(ks.k, ks[col], F_COLOR, "", "full"), (wks.k, wks[col], W_COLOR, "5 3", "winter")],
                      vals.min() - pad, vals.max() + pad, fmt, title=name)
        score_charts.append(f'<div><span class="panel-h">{name}</span>{svg}</div>')

    def sweep_panels(col, lo, hi, fmt):
        panels = []
        for window, color in [("full", F_COLOR), ("winter", W_COLOR)]:
            series = [(g.k, g[col], color, dash, f"coverage {cov}")
                      for (cov, g), dash in zip(sw[sw.window == window].groupby("min_coverage"), ["2 3", "", "7 3"])]
            panels.append(f'<div><span class="panel-h">{window}</span>{k_chart(series, lo, hi, fmt, title=col)}</div>')
        return f'<div class="two">{"".join(panels)}</div>'

    sweep_L = sweep_panels("top_routine_L", 1.0, 1.8, lambda v: f"{v:.2f}")
    sweep_days = sweep_panels("peak_routines_share_of_days", 0.0, 0.6, lambda v: pct(v))
    ref = sw[(sw.min_coverage == 0.8) & (sw.k == 6)]
    k_done = sorted(sw.k.unique())

    page = f"""<title>WattWise Routine Comparison</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600&family=Public+Sans:wght@400;600&family=JetBrains+Mono:wght@400;600&display=swap">
<style>
/* Layout: one reading column, figures break wider; a meter-dial feel from the evening band. */
:root {{
  --bg: #f6f7f5; --surface: #fcfcfb; --fg: #14171a; --muted: #5d6166; --faint: #8a8e93;
  --grid: #e3e5e1; --axis: #b9bdb6; --band: rgba(235,104,52,.10); --line: rgba(20,23,26,.10);
  --s1: #2a78d6; --s2: #eb6834; --hot: #fff3ec;
  --c0: #2a78d6; --c1: #eb6834; --c2: #1baf7a; --c3: #eda100; --c4: #e87ba4; --c5: #008300;
  --display: "Fraunces", Georgia, serif; --body: "Public Sans", system-ui, sans-serif;
  --mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #111315; --surface: #1a1c1e; --fg: #eceeea; --muted: #a9adb1; --faint: #7d8186;
  --grid: #2a2d30; --axis: #474b4f; --band: rgba(217,89,38,.16); --line: rgba(255,255,255,.10);
  --s1: #3987e5; --s2: #d95926; --hot: #2a1f19; --c0: #3987e5; --c1: #d95926; --c2: #199e70; --c3: #c98500; --c4: #d55181; --c5: #008300; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --bg: #111315; --surface: #1a1c1e; --fg: #eceeea; --muted: #a9adb1; --faint: #7d8186;
  --grid: #2a2d30; --axis: #474b4f; --band: rgba(217,89,38,.16); --line: rgba(255,255,255,.10);
  --s1: #3987e5; --s2: #d95926; --hot: #2a1f19; --c0: #3987e5; --c1: #d95926; --c2: #199e70; --c3: #c98500; --c4: #d55181; --c5: #008300; color-scheme: dark; }}
body {{ background: var(--bg); color: var(--fg); font: 15px/1.6 var(--body); }}
main {{ max-width: 980px; margin: 0 auto; padding-block: 40px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
  display: grid; gap: 40px; }}
section {{ display: grid; gap: 14px; min-width: 0; }}
h1, h2 {{ font-family: var(--display); font-weight: 600; text-wrap: balance; margin: 0; letter-spacing: -.01em; }}
h1 {{ font-size: clamp(28px, 5vw, 42px); line-height: 1.1; }}
h2 {{ font-size: 23px; }}
p {{ margin: 0; max-width: 68ch; }}
.eyebrow {{ font: 600 12px var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }}
.lede {{ color: var(--muted); font-size: 16.5px; }}
.key {{ display: flex; gap: 18px; flex-wrap: wrap; font: 13px var(--mono); color: var(--muted); }}
.key i {{ display: inline-block; width: 22px; height: 0; border-top: 2px solid; vertical-align: middle; margin-right: 6px; }}
.key .main {{ border-color: var(--s1); }} .key .cmp {{ border-color: var(--s2); border-top-style: dashed; }}
.key .b {{ width: 16px; height: 12px; border: 0; background: var(--band); }}
.findings {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }}
.finding {{ background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 14px 16px; display: grid; gap: 4px; align-content: start; }}
.finding b {{ font: 600 26px var(--mono); }}
.finding span {{ color: var(--muted); font-size: 14px; }}
.pairs {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px; }}
.pair {{ margin: 0; background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 12px; display: grid; gap: 6px; min-width: 0; }}
.pair figcaption {{ display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }}
.rt {{ font-weight: 600; }} .lv {{ font: 12px var(--mono); color: var(--muted); }}
.note {{ font-size: 13px; color: var(--muted); }}
svg {{ width: 100%; height: auto; display: block; }}
svg text {{ fill: var(--muted); }}
.tick {{ font: 10px var(--mono); fill: var(--faint); }}
.lab {{ font: 12px var(--body); fill: var(--fg); }}
.val, .kk {{ font: 11px var(--mono); fill: var(--muted); }}
.cell {{ font: 12px var(--mono); fill: var(--fg); }} .cell.on {{ fill: #fff; font-weight: 600; }}
.two {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 18px; }}
.two > div {{ min-width: 0; display: grid; gap: 6px; }}
.panel-h {{ font: 600 13px var(--mono); color: var(--muted); }}
.scroll {{ overflow-x: auto; }} .scroll svg.wide {{ min-width: 520px; max-width: 720px; }}
.tw {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); }}
table {{ border-collapse: collapse; width: 100%; font-size: 13.5px; font-variant-numeric: tabular-nums; }}
th, td {{ padding: 7px 12px; text-align: right; white-space: nowrap; border-bottom: 1px solid var(--line); }}
th:first-child, td:first-child {{ text-align: left; }}
th {{ font: 600 11px var(--mono); text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }}
tr.hot td {{ background: var(--hot); }} tr.hot td:nth-child(5) {{ font-weight: 600; }}
tbody tr:last-child td {{ border-bottom: 0; }}
ul {{ margin: 0; padding-left: 20px; display: grid; gap: 6px; max-width: 70ch; }}
code {{ font: 13px var(--mono); }}
.foot {{ color: var(--faint); font-size: 13px; }}
.dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; vertical-align: baseline; }}
.key .sq {{ border: 0; height: 12px; width: 12px; }}
.sq {{ display: inline-block; width: 12px; height: 12px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; }}
.key .ln {{ border-top: 2px solid var(--muted); }}
.three {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 18px; }}
.three > div {{ min-width: 0; display: grid; gap: 6px; }}
.running {{ position: sticky; top: env(safe-area-inset-top, 0px); z-index: 5; background: var(--surface); border: 1px solid var(--s1);
  border-radius: 8px; padding: 12px 16px; display: grid; gap: 8px; font-size: 14px; }}
.running span {{ color: var(--muted); font-size: 13px; }}
.bar {{ height: 6px; background: var(--grid); border-radius: 3px; overflow: hidden; }}
.bar i {{ display: block; height: 100%; background: var(--s1); }}
</style>
<main>
{progress_banner()}
<header style="display:grid;gap:12px">
  <div class="eyebrow">PeakLens · WattWise profiles · k-means, k = 6 · main run: full period</div>
  <h1>Evening routines supply the peak across the whole study</h1>
  <p class="lede">The <b>main run</b> uses the full period: every kept day
  ({int(frun['kept_days']):,} home-days, {frun['homes']} homes). The <b>winter run</b> (Dec 2017 to Mar 2018,
  {int(wrun['kept_days']):,} home-days, {wrun['homes']} homes) is the comparison. Both keep days with coverage ≥ 0.8,
  cap each home at 60 days for fitting, and use all kept days for leverage. Peak window: 17:00 to 20:00 local.</p>
  <div class="key"><span><i class="main"></i>full period (main run)</span><span><i class="cmp"></i>winter (comparison)</span><span><i class="b"></i>17:00–20:00 peak window</span></div>
</header>

<section>
  <h2>The short answer</h2>
  <div class="findings">
    <div class="finding"><b>{fs.leverage[ftop]:.2f}</b>
      <span>Leverage of the 18:00 routine in the main run. It supplies about 1.5x its share of energy to the peak. Winter: {ws.leverage[wtop]:.2f}.</span></div>
    <div class="finding"><b>{pct(fs_peak.share_of_peak.sum())}</b>
      <span>Share of peak energy from the two routines with L &gt; 1 (18:00 and 19:00). They are {pct(fs_peak.share_of_days.sum())} of days.</span></div>
    <div class="finding"><b>{top.min():.2f}–{top.max():.2f}</b>
      <span>Range of the top evening routine's L over all {len(sw)} sweep runs (coverage 0.5/0.8/0.9 × k {k_done[0]}–{k_done[-1]} × both windows).</span></div>
    <div class="finding"><b>{pct(ct[ftop, wtop])}</b>
      <span>Winter days in the main run's 18:00 routine that the winter run also puts in its 18:00 routine.</span></div>
  </div>
  <ul>
    <li><b>Main run:</b> only the routines that peak inside the window have L &gt; 1: 18:00 (L {fs.leverage[3]:.2f}) and 19:00 (L {fs.leverage[4]:.2f}).
      The 21:00 routine peaks after the window, so its L is {fs.leverage[5]:.2f}.</li>
    <li><b>Same in winter:</b> morning spike, late morning and the 18:00 routine have nearly the same shape and L in both runs.</li>
    <li><b>Different in winter:</b> winter separates <i>daytime</i> from <i>steady</i>, and has one wider 19:00–21:00 evening routine (L {ws.leverage[4]:.2f}) in place of the 19:00 and 21:00 pair.</li>
    <li>The two labelings agree only partly (ARI {overlap_ari:.2f} on the shared winter days). The difference is in the non-peak routines.</li>
  </ul>
</section>

<section>
  <h2>What k-means sees</h2>
  <p>Each day is 24 numbers: the share of that day's energy in each hour. k-means puts each day with the nearest of
  6 centers. Below, each panel shows 40 random real days of one main-run routine (thin grey) and the routine's center (thick).
  The center is the average of all its days, so it is smoother and lower than any single day.</p>
  <div class="pairs">{panels_html}</div>
  <p>The map below squeezes the 24 numbers into 2, so every day becomes a dot (2,500 random days). Dot color is the routine.
  Big dots are the centers. The two axes keep {pct(pca_ev.sum())} of the variation between days. The colors touch and overlap:
  the routines are regions of one continuous cloud, not separate islands. That is why silhouette is low.</p>
  <div style="max-width:640px">{pca_svg}</div>
</section>

<section>
  <h2>The average day</h2>
  <p>Mean of the 24 hourly shares over all kept days. A flat day puts 12.5% into the three peak hours.
  The full period puts <b>{pct(fpeak, 1)}</b> there, winter <b>{pct(wpeak, 1)}</b>. Winter is slightly more peaked, as expected for heating and light.</p>
  <div style="max-width:640px">{mean_svg}</div>
</section>

<section>
  <h2>Routine by routine</h2>
  <p>Each panel is one main-run routine (solid) and the winter routine that takes most of the same winter days (dashed).
  The matching comes from the labels, not from the curve shapes. Hover a point for its value.</p>
  <div class="pairs">{"".join(pairs)}</div>
</section>

<section>
  <h2>Where the main-run routines go in winter</h2>
  <p>Both runs label the same {len(m):,} winter home-days. Each row is a main-run routine. Each cell is the share
  of its winter days that the winter run puts in each column. A strong diagonal means the routine is the same in both runs.</p>
  <div class="scroll">{heatmap(ct, list(fs.name), list(ws.name))}</div>
</section>

<section>
  <h2>Peak leverage</h2>
  <p>L = share of peak energy ÷ share of total energy. L &gt; 1 means the routine is over-represented in 17:00–20:00.
  Solid bars are above 1.</p>
  <div class="two">
    <div><span class="panel-h">Full period (main)</span>{leverage_bars(fs, F_COLOR)}</div>
    <div><span class="panel-h">Winter</span>{leverage_bars(ws, W_COLOR)}</div>
  </div>
  <div class="panel-h">Full period (main)</div>
  {table(fs, lev_cols, lev_fmts, hot)}
  <div class="panel-h">Winter</div>
  {table(ws, lev_cols, lev_fmts, hot)}
  <p class="note">Days, use and peak are shares across all kept days. "Shower/heater home": share of the routine's days
  from homes with an electric shower or electric heater. Cluster ids sort by the centroid's peak hour, so the same id is not the same routine across runs.</p>
</section>

{appliance_section()}
<section>
  <h2>Does it hold under other settings?</h2>
  <p>{len(sw)} runs so far: both windows × min coverage 0.5, 0.8, 0.9 × k = {k_done[0]} to {k_done[-1]}. Clusters are not matched across runs.
  Line style is the coverage threshold. The dashed vertical line marks k = 6.</p>
  <div class="key"><span><i class="ln" style="border-top-style:dotted"></i>coverage ≥ 0.5</span><span><i class="ln"></i>coverage ≥ 0.8</span><span><i class="ln" style="border-top-style:dashed"></i>coverage ≥ 0.9</span></div>
  <div class="panel-h">L of the routine with the most energy in 17:00–20:00</div>
  {sweep_L}
  <div class="panel-h">Days in "peak routines" (centroid puts ≥ 25% of the day in 17:00–20:00)</div>
  {sweep_days}
  <ul>
    <li>The top routine's L is between {top.min():.2f} and {top.max():.2f} over all runs.
      At the reference setting (coverage 0.8, k = 6) it is {ref.top_routine_L.min():.2f} to {ref.top_routine_L.max():.2f}.
      For k ≥ 4 it is {sw[sw.k >= 4].top_routine_L.min():.2f} to {sw[sw.k >= 4].top_routine_L.max():.2f}. At k = 3 there is only one
      wide evening cluster (17:00 to 21:00), so its L is lower ({sw[sw.k == 3].top_routine_L.min():.2f} to {sw[sw.k == 3].top_routine_L.max():.2f}).</li>
    <li>The share of days in peak routines moves from {pct(sw.peak_routines_share_of_days.min())} to
      {pct(sw.peak_routines_share_of_days.max())}. It depends on how many evening clusters k makes. Report it only with its k.</li>
    <li>Silhouette is {sw.silhouette.min():.2f} to {sw.silhouette.max():.2f} in all runs. The clusters are soft regions of a continuum, not separate groups.</li>
  </ul>
</section>

<section>
  <h2>Choice of k</h2>
  <p>Scores for k = 3 to 10 on the balanced days of each window. The dashed vertical line marks k = 6.</p>
  <div class="key"><span><i class="main"></i>full period (main run)</span><span><i class="cmp"></i>winter</span></div>
  <div class="three">{"".join(score_charts)}</div>
  <div class="two">
    <div>{table(ks.assign(k=ks.k.astype(int)), {"k": "k", "inertia": "Inertia", "silhouette": "Silhouette", "davies_bouldin": "Davies-Bouldin"},
                {"inertia": lambda v: f"{v:.1f}", "silhouette": lambda v: f"{v:.3f}", "davies_bouldin": f2}, lambda r: r.k == 6)}</div>
    <div><p>Table: full period (main run). The scores do not pick k: inertia has no elbow and silhouette stays near
      {ks.silhouette.min():.2f} to {ks.silhouette.max():.2f}. At k = 6 the six centroids are distinct: 07:00 spike, 08:00–10:00,
      flat daytime, 18:00, 19:00 and 21:00. k = 7 only splits the morning spike in two.
      Davies-Bouldin falls steadily as k grows, which is usual and does not mark a best k.</p>
      <p>At k = 9 and 10, two clusters often peak at the same hour (two 19:00 clusters, for example).
      The extra clusters copy an evening routine at a different width or level. They do not find new routines.</p>
      <p>Seed stability at k = 6, 10 seeds, pairwise ARI: full period median <b>{float(frun['seed_ari_median']):.3f}</b>
      (min {float(frun['seed_ari_min']):.3f}), winter median <b>{float(wrun['seed_ari_median']):.3f}</b>
      (min {float(wrun['seed_ari_min']):.3f}). Most seeds give the same partition. At least one seed finds another local optimum.</p></div>
  </div>
</section>

<section>
  <h2>Limits to keep in mind</h2>
  <ul>
    <li>Clusters describe timing only. Size returns through leverage, which uses real Wh.</li>
    <li>k-means is not shift-tolerant. A 6 pm and a 7 pm dinner can land in different clusters. k-Shape is the planned baseline.</li>
    <li>Centroids are averages, so their peaks look lower and wider than any single day.</li>
    <li>Partly missing hours carry that hour's mean power. The coverage threshold limits how much of this is in the data.</li>
    <li>255 Scottish homes only.</li>
    <li>The solar and battery results are about winter evenings. For those, use the winter run, not the full period.</li>
  </ul>
</section>

<section>
  <h2>Changes</h2>
  <ul>{"".join(f"<li>{esc(c)}</li>" for c in CHANGES)}</ul>
  <p class="foot">Built by <code>clustering/report.py</code> from <code>clustering/output/</code>
  (winter_*, full_*, sweep.csv) and <code>wattwise/output/homeday_profiles.parquet</code>.</p>
</section>
</main>
"""
    (OUT / "report.html").write_text(page)
    print(f"wrote {OUT / 'report.html'}")


if __name__ == "__main__":
    main()
