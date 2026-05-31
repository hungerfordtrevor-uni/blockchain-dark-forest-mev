"""
Generates the sandwich attack visualisation HTML page.

Reads all detected sandwich attacks from the database, builds a Sankey
diagram for each one, and saves them into a single HTML file with a
dropdown picker — same structure as the arbitrage visualisation page.
"""

import sqlite3

from src.visualizations.db_queries import get_all_sandwich_events, get_sandwich_financials
from src.visualizations.sankey_diagram import build_sankey_html


def save_sandwich_html(db_path: str = "mev_data.db", output_path: str = "sandwich_attacks.html") -> None:
    """
    Main entry point for this module.  Connects to the database, pulls every
    detected sandwich attack, builds a Sankey diagram for each one, then
    writes everything out as a single self-contained HTML file.
    """
    conn = sqlite3.connect(db_path)

    events = get_all_sandwich_events(conn)

    if not events:
        print("[!] No sandwich events found in the database — nothing to visualise.")
        conn.close()
        return

    print(f"[*] Building Sankey diagrams for {len(events)} sandwich attack(s)...")

    # Build a diagram and collect metadata for every event so we can populate
    # the dropdown picker in the HTML page.
    # Fetch financials for every event first so we can sort by victim loss
    # before building diagrams — worst attacks appear at the top of the dropdown.
    events_with_financials = [
        (event, get_sandwich_financials(conn, event)) for event in events
    ]
    # Sort by attacker profit descending — this is the most reliably non-zero
    # metric we have, and the biggest profit directly corresponds to the worst
    # loss for the victim (the more the attacker extracted, the more was stolen).
    events_with_financials.sort(
        key=lambda pair: pair[1].get("attacker_profit") or 0.0,
        reverse=True,
    )

    diagrams  = []   # list of raw HTML snippets, one per event
    meta_list = []   # list of display labels for the dropdown

    for i, (event, financials) in enumerate(events_with_financials):
        html_snippet = build_sankey_html(event, financials)

        diagrams.append(html_snippet)

        # Build a short human-readable label for the dropdown.
        # Shows victim loss so the worst attacks are obviously labelled at the top.
        profit = financials.get("attacker_profit")
        unit   = (financials.get("token_type") or "").upper()
        if profit is not None:
            profit_str = f"Profit: {profit:.4f} {unit}"
        else:
            profit_str = "Profit: unknown"

        victim_loss = financials.get("victim_loss")
        victim_loss_val = victim_loss if victim_loss is not None else 0.0
        victim_loss_str = f"{victim_loss_val:.4f} {unit}" if victim_loss is not None else "unknown"

        meta_list.append({
            "index":           i,
            "block_number":    event["block_number"],
            "pattern":         event["pattern"] or "sandwich",
            "profit_str":      profit_str,
            "victim_loss_str": f"Slippage: {victim_loss_str}",
            "attacker":        event["attacker"][:10] + "...",
            "attacker_profit": profit if profit is not None else 0.0,
            "victim_loss":     victim_loss_val,
        })

    conn.close()

    # Write out the final HTML page combining all diagrams.
    html = _build_page_html(diagrams, meta_list)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"[✓] Saved sandwich attack visualisation -> {output_path}")


def _build_page_html(diagrams: list[str], meta_list: list[dict]) -> str:
    """
    Wraps all the individual Sankey snippets into one HTML page.
    The page has a dropdown at the top — selecting an event hides all other
    diagrams and shows only the selected one.  Same UX as the arbitrage page.
    """
    import json

    # Embed each diagram in a hidden div — JS swaps visibility on picker change.
    diagram_divs = "\n".join(
        f'<div id="diagram-{i}" class="diagram" style="display:none">{html}</div>'
        for i, html in enumerate(diagrams)
    )

    meta_js = json.dumps(meta_list)

    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8"/>
  <title>Sandwich Attack Visualisation</title>
  <!-- Plotly loaded once here — diagrams reference it without re-downloading it -->
  <script src="https://cdn.plot.ly/plotly-latest.min.js"></script>
  <style>
    /* ── Page shell — matches the arbitrage visualisation dark theme ── */
    * {{ box-sizing: border-box; }}
    body {{
      background: #1a1a2e;
      font-family: Arial, sans-serif;
      color: #e0e0e0;
      padding: 28px;
      margin: 0;
    }}
    h1         {{ font-size: 16px; margin-bottom: 4px; }}
    .subtitle  {{ font-size: 12px; color: #888; margin-bottom: 20px; }}
    .controls  {{ display: flex; align-items: center; gap: 16px; margin-bottom: 24px; flex-wrap: wrap; }}
    .ctrl-group {{ display: flex; align-items: center; gap: 8px; }}
    label      {{ font-size: 13px; color: #aaa; white-space: nowrap; }}

    /* ── Dropdown styling — same as arbitrage page ── */
    select {{
      background: #0e0e24;
      color: #e0e0e0;
      border: 1px solid #2a4a9a;
      padding: 8px 14px;
      border-radius: 8px;
      font-size: 13px;
      cursor: pointer;
      min-width: 420px;
      max-width: 680px;
    }}
    select:focus {{ outline: 1px solid #4a8fff; }}

    /* ── Summary badge row shown above each chart ── */
    .attack-summary {{
      background: #0e0e24;
      border: 1px solid #2a4a9a;
      border-radius: 10px;
      padding: 14px 20px;
      margin-bottom: 16px;
      display: flex;
      gap: 32px;
      flex-wrap: wrap;
    }}
    .sum-stat {{ display: flex; flex-direction: column; gap: 3px; }}
    .sum-label {{ font-size: 10px; color: #556688; text-transform: uppercase; letter-spacing: 1px; }}
    .sum-value {{ font-size: 14px; font-weight: 600; color: #c8d0e8; }}
    .profit-val {{ color: #2ecc71; }}
    .loss-val   {{ color: #e74c3c; }}
  </style>
</head>
<body>
  <h1>Sandwich Attack Visualisation</h1>
  <div class="subtitle">
    Each attack shows how value flowed from the victim through the liquidity pool
    to the attacker bot. Select an event from the dropdown to inspect it.
  </div>

  <div class="controls">
    <div class="ctrl-group">
      <label for="event-picker">Attack:</label>
      <select id="event-picker" onchange="showDiagram(this.value)"></select>
    </div>
    <div class="ctrl-group">
      <label for="sort-picker">Sort by:</label>
      <select id="sort-picker" onchange="resort(this.value)">
        <option value="attacker_profit">Attacker Profit</option>
        <option value="victim_loss">Victim Slippage</option>
      </select>
    </div>
  </div>

  <!-- All diagrams live here — only the selected one is visible at a time -->
  {diagram_divs}

  <script>
    // All attack metadata loaded from Python — used to build the dropdown labels.
    const META = {meta_js};

    // Sorted order is maintained as an array of META entries so re-sorting
    // only rebuilds the picker options — the diagram divs never move.
    let sorted = [...META];
    let currentSortField = 'attacker_profit';

    function populatePicker() {{
      const picker = document.getElementById('event-picker');
      picker.innerHTML = sorted.map((m, i) => {{
        // Show whichever metric we're currently sorting by so the reorder is
        // visible in the label — the numbers will move when you change sort.
        const sortLabel = currentSortField === 'victim_loss'
          ? m.victim_loss_str
          : m.profit_str;
        return `<option value="${{m.index}}">#${{i+1}} — Block ${{m.block_number}} — ${{m.pattern}} — ${{sortLabel}} — ${{m.attacker}}</option>`;
      }}).join('\\n');
    }}

    function resort(field) {{
      currentSortField = field;
      sorted = [...META].sort((a, b) => (b[field] || 0) - (a[field] || 0));
      populatePicker();
      // Jump to the new first item so the reorder is immediately visible.
      if (sorted.length > 0) showDiagram(sorted[0].index);
    }}

    function showDiagram(index) {{
      document.querySelectorAll('.diagram').forEach(el => el.style.display = 'none');
      const target = document.getElementById('diagram-' + index);
      if (target) {{
        target.style.display = 'block';
        // Plotly charts rendered inside a hidden div don't know their container
        // size. Resizing after making the div visible forces a full redraw at
        // the correct dimensions — otherwise the chart renders small until the
        // user manually resizes the browser window.
        const plotDiv = target.querySelector('.plotly-graph-div');
        if (plotDiv) Plotly.Plots.resize(plotDiv);
      }}
      document.getElementById('event-picker').value = String(index);
    }}

    populatePicker();
    if (META.length > 0) showDiagram(META[0].index);
  </script>
</body>
</html>"""


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate sandwich attack Sankey visualisation")
    parser.add_argument("--save", default="sandwich_attacks.html", help="Output HTML file path")
    parser.add_argument("--db",   default="mev_data.db",           help="Path to the SQLite database")
    args = parser.parse_args()

    save_sandwich_html(db_path=args.db, output_path=args.save)
