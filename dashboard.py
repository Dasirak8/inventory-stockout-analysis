"""Render an offline, dependency-free HTML scorecard from aggregate tables."""
from html import escape
from pathlib import Path

WEEKDAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
SOURCE_URL = 'https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K'


def render(result, lock, scope):
    _, dates, product_days, observed, flagged, affected, full = result['summary'][0]
    by_hour = result['by_hour']
    row_peak = max(by_hour, key=lambda row: row[2] / row[1])
    row_low = min(by_hour, key=lambda row: row[2] / row[1])
    cells = {(d, h): (n, f) for d, h, n, f in result['by_weekday_hour']}
    max_rate = max(f / n for n, f in cells.values()) or 1
    hours = [h for h, _, _ in by_hour]
    heat_head = ''.join(f'<th scope="col">{h:02d}</th>' for h in hours)
    heat_rows = []
    for weekday, label in enumerate(WEEKDAYS, 1):
        values = []
        for h in hours:
            if (weekday, h) not in cells:
                values.append('<td>—</td>')
                continue
            n, f = cells[weekday, h]
            rate = f / n
            intensity = round(10 + 78 * rate / max_rate)
            fg = '#ffffff' if intensity >= 65 else '#102820'
            values.append(f'<td style="--tint:{intensity}%;color:{fg}" '
                          f'title="{label} {h:02d}:00 · {f:,} / {n:,} flagged hours">{rate:.1%}</td>')
        heat_rows.append(f'<tr><th scope="row">{label}</th>{"".join(values)}</tr>')

    top = sorted(result['by_category'], key=lambda row: (-row[-1], row[0], row[1]))[:5]
    category_rows = ''.join(f'<tr><th scope="row">MG {mg} / Cat {cat}</th><td>{f:,}</td>'
                            f'<td>{n:,}</td><td>{f/n:.2%}</td></tr>' for mg, cat, _, n, f in top)
    sum_rows = ''.join(f'<tr><th scope="row">{escape(p)}</th><td>{d}</td><td>{n:,}</td>'
                       f'<td>{f:,}</td><td>{f/n:.2%}</td></tr>'
                       for p,d,_,n,f,_,_ in result['summary'] if p != 'all')
    first = result['daily'][0][0].isoformat()
    last = result['daily'][-1][0].isoformat()
    peak_h, peak_n, peak_f = row_peak
    low_h, low_n, low_f = row_low
    late_flagged = sum(f for h, _, f in by_hour if h >= 18)
    late_share = f'{late_flagged / flagged:.1%}' if flagged else '0.0%'
    top_share = f'{sum(row[-1] for row in top) / flagged:.1%}' if flagged else '0.0%'
    css = (Path(__file__).resolve().parent / 'dashboard.css').read_text(encoding='utf-8')
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Inventory Stockout Analysis</title><style>{css}</style></head>
<body><main>
<header><p class="eyebrow">Retail operations / Availability</p><h1>Inventory Stockout Analysis</h1>
<p class="sub">{first} to {last} &middot; {scope['stores']:,} stores &middot; {scope['store_product_pairs']:,} store–product pairs</p></header>
<section class="summary" aria-label="Key metrics">
<div class="headline"><span>Flagged inventory hours</span><strong>{flagged/observed:.2%}</strong>
<small>{flagged:,} / {observed:,} observed hours</small></div>
<div><span>Days with a flag</span><strong>{affected/product_days:.2%}</strong>
<small>{affected:,} / {product_days:,} store–product–days</small></div>
<div><span>Flagged all 16 hours</span><strong>{full/product_days:.2%}</strong>
<small>{full:,} / {product_days:,} store–product–days</small></div>
</section>
<section><h2>Where in the week do stockouts cluster?</h2>
<p>Peak hour <strong>{peak_h:02d}:00 ({peak_f/peak_n:.2%})</strong>, versus {low_f/low_n:.2%} at {low_h:02d}:00.
The 18:00–22:00 window accounts for <strong>{late_share}</strong> of all flagged hours.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Weekday and hour rate heatmap"><table class="heat">
<caption>Stockout rate by weekday and hour starting at the displayed time. Darker cells indicate higher rates.</caption>
<thead><tr><th scope="col">Day</th>{heat_head}</tr></thead><tbody>{''.join(heat_rows)}</tbody></table></div></section>
<div class="detail"><section><h2>Where to start a category review</h2>
<p>Top five category codes by flagged-hour volume account for {top_share} of all flags. Codes have no supplied business names.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Category ranking"><table><thead><tr>
<th scope="col">Category</th><th scope="col">Flagged</th><th scope="col">Observed</th><th scope="col">Rate</th></tr></thead>
<tbody>{category_rows}</tbody></table></div></section>
<section><h2>Check the date split</h2><p>Both splits are descriptive, not a forecast or experiment. The dataset covers {dates} dates.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Date split"><table><thead><tr>
<th scope="col">Split</th><th scope="col">Dates</th><th scope="col">Observed</th><th scope="col">Flagged</th><th scope="col">Rate</th></tr></thead>
<tbody>{sum_rows}</tbody></table></div></section></div>
<footer><strong>How to read this:</strong> Observations are store–product–hours in the 06:00 inclusive to 22:00 exclusive source window. Rates are pooled ratios of counts, not average store rates. This study describes the benchmark, not lost sales, causes, or a representative retail baseline.
<p>Data: <a href="{SOURCE_URL}">{escape(lock['dataset'])}</a> (CC BY 4.0). Aggregation by this project.</p></footer>
</main></body></html>
'''
