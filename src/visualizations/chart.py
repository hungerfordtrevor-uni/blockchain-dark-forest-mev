"""
Renders arbitrage events as HTML flow diagram pages.
Each event is a self-contained card built by flow_diagram.py —
this module handles saving and serving those cards.
"""


def show_waterfall(flow_card: dict) -> None:
    # Open a single-event flow card in the default browser.
    import tempfile, webbrowser
    from src.visualizations.flow_diagram import wrap_card_in_page
    html = wrap_card_in_page(flow_card["html"], title="Arbitrage Event")
    tmp  = tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False, encoding="utf-8")
    tmp.write(html)
    tmp.close()
    webbrowser.open(f"file:///{tmp.name}")


def save_waterfall_html(flow_card: dict, output_path: str) -> None:
    # Save a single-event flow card as a standalone HTML file.
    from src.visualizations.flow_diagram import wrap_card_in_page
    html = wrap_card_in_page(flow_card["html"], title="Arbitrage Event")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Saved flow diagram -> {output_path}")


def save_top10_html(flow_cards: list[dict], output_path: str) -> None:
    # Build a single HTML page with a hop-count filter and an event picker.
    # All cards are embedded — the hop filter repopulates the event picker
    # with the top 10 events matching that hop count, all in the browser.
    from src.visualizations.flow_diagram import CARD_CSS
    import json

    # Build the JS metadata array — one entry per event so the browser can
    # filter and rank without knowing anything about the card HTML.
    events_meta = []
    card_divs   = []

    for i, card in enumerate(flow_cards):
        event      = card["event"]
        short_hash = event["tx_hash"][:10] + "..."
        events_meta.append({
            "index":      i,
            "num_hops":   event["num_hops"],
            "pattern":    event["pattern"],
            "profit":     round(event["profit_usd"], 2),
            "short_hash": short_hash,
            # Unix timestamp so the date filter can compare directly in JS
            "timestamp":  event.get("block_timestamp"),
        })
        # All cards hidden initially — JS shows the right one after filtering
        card_divs.append(
            f'<div id="card-{i}" style="display:none">{card["html"]}</div>'
        )

    events_js  = json.dumps(events_meta)
    cards_html = "\n".join(card_divs)

    # Collect unique hop counts for the filter dropdown, sorted ascending
    hop_counts  = sorted({e["num_hops"] for e in events_meta})
    hop_options = '<option value="all">All hops</option>\n' + "\n".join(
        f'<option value="{h}">{h}-hop</option>' for h in hop_counts
    )

    html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8"/>
  <title>Top Arbitrage Events</title>
  <style>
    body        {{ background:#1a1a2e; font-family:Arial,sans-serif; color:#e0e0e0; padding:28px; margin:0; }}
    h1          {{ font-size:16px; margin-bottom:4px; }}
    .subtitle   {{ font-size:12px; color:#888; margin-bottom:20px; }}
    .controls   {{ display:flex; align-items:center; gap:16px; margin-bottom:24px; flex-wrap:wrap; }}
    .ctrl-group {{ display:flex; align-items:center; gap:8px; }}
    label       {{ font-size:13px; color:#aaa; white-space:nowrap; }}
    select, input[type="date"] {{
      background:#0e0e24; color:#e0e0e0; border:1px solid #2a4a9a;
      padding:8px 14px; border-radius:8px; font-size:13px; cursor:pointer;
    }}
    input[type="date"]::-webkit-calendar-picker-indicator {{ filter:invert(0.7); cursor:pointer; }}
    #event-picker {{ min-width:360px; max-width:600px; }}
    select:focus, input[type="date"]:focus {{ outline:1px solid #4a8fff; }}
    {CARD_CSS}
  </style>
</head>
<body>
  <h1>Top Arbitrage Events</h1>
  <div class="subtitle">Filter by hop count, then select an event to inspect its fund flow.</div>

  <div class="controls">
    <div class="ctrl-group">
      <label for="sort-filter">Show:</label>
      <select id="sort-filter" onchange="applyFilter()">
        <option value="profit">Top 10 Profit</option>
        <option value="loss">Top 10 Loss</option>
      </select>
    </div>
    <div class="ctrl-group">
      <label for="hop-filter">Hops:</label>
      <select id="hop-filter" onchange="applyFilter()">
        {hop_options}
      </select>
    </div>
    <div class="ctrl-group">
      <label for="date-from">From:</label>
      <input type="date" id="date-from" onchange="applyFilter()"/>
    </div>
    <div class="ctrl-group">
      <label for="date-to">To:</label>
      <input type="date" id="date-to" onchange="applyFilter()"/>
    </div>
    <div class="ctrl-group">
      <label for="event-picker">Event:</label>
      <select id="event-picker" onchange="showCard(this.value)"></select>
    </div>
  </div>

  {cards_html}

  <script>
    // All event metadata — used to populate the event picker after filtering.
    // Events are already sorted by profit descending (most profitable first).
    const EVENTS = {events_js};

    function applyFilter() {{
      const sortVal = document.getElementById('sort-filter').value;
      const hopVal  = document.getElementById('hop-filter').value;
      const fromVal = document.getElementById('date-from').value;
      const toVal   = document.getElementById('date-to').value;

      // Convert date strings (YYYY-MM-DD) to Unix timestamps for comparison.
      const fromTs = fromVal ? new Date(fromVal + 'T00:00:00Z').getTime() / 1000 : null;
      const toTs   = toVal   ? new Date(toVal   + 'T23:59:59Z').getTime() / 1000 : null;

      let matched = EVENTS;

      // Profit mode: only winners, sorted highest first.
      // Loss mode: only losers, sorted most negative first (biggest loss at top).
      if (sortVal === 'profit')
        matched = matched.filter(e => e.profit > 0).sort((a, b) => b.profit - a.profit);
      else
        matched = matched.filter(e => e.profit < 0).sort((a, b) => a.profit - b.profit);

      if (hopVal !== 'all')
        matched = matched.filter(e => e.num_hops === parseInt(hopVal));

      if (fromTs !== null)
        matched = matched.filter(e => e.timestamp !== null && e.timestamp >= fromTs);

      if (toTs !== null)
        matched = matched.filter(e => e.timestamp !== null && e.timestamp <= toTs);

      const top10  = matched.slice(0, 10);
      const picker = document.getElementById('event-picker');

      // Label profit events as "Profit" and loss events as "Loss" in the picker
      picker.innerHTML = top10.map((e, i) => {{
        const sign  = e.profit >= 0 ? '+' : '';
        const label = e.profit >= 0 ? 'Profit' : 'Loss';
        return `<option value="${{e.index}}">#${{i+1}} — ${{e.pattern}} — ${{label}}: ${{sign}}$${{Math.abs(e.profit).toLocaleString('en-US', {{minimumFractionDigits:2, maximumFractionDigits:2}})}} — ${{e.short_hash}}</option>`;
      }}).join('\\n');

      if (top10.length > 0) showCard(top10[0].index);
      else {{
        document.querySelectorAll('[id^="card-"]').forEach(el => el.style.display = 'none');
        picker.innerHTML = '<option>No events match these filters</option>';
      }}
    }}

    function showCard(index) {{
      document.querySelectorAll('[id^="card-"]').forEach(el => el.style.display = 'none');
      document.getElementById('card-' + index).style.display = 'block';
    }}

    applyFilter();
  </script>
</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"Saved flow diagram -> {output_path}")
