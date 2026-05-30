import plotly.graph_objects as go

# Colours for each bar type
COLOUR_IN      = "#4a6fa5"              # blue   — capital entering a hop
COLOUR_OUT     = "#c0392b"              # red    — capital leaving a hop
COLOUR_PROFIT  = "#27ae60"              # green  — net profit
COLOUR_REVISIT = "#e67e22"              # orange — token that appears more than once (a loop)
COLOUR_THROUGH = "#8e44ad"             # purple — intermediate pass-through token (pool-to-pool hop)


def build_waterfall_figure(waterfall_data: dict) -> go.Figure:
    """
    Draws a stacked bar chart showing each arbitrage trade as two segments:
      - Blue (bottom): capital the bot deployed
      - Green (top):   profit earned on top of that capital
    The total height of the stack = total WETH returned, making the profit
    immediately visible as the green cap sitting above the blue base.
    """
    event = waterfall_data["event"]
    bars  = waterfall_data["bars"]

    # Pull out just the bars we need — deployed (blue base) and profit (green cap).
    # "returned" and "through" bars are not needed in a stacked layout.
    deployed_bars = [b for b in bars if b["type"] == "deployed"]
    profit_bars   = [b for b in bars if b["type"] == "profit_leg"]

    # Each bar pair shares the same x-label so Plotly stacks them on the same column.
    # We use the token name from the deployed bar as the column label.
    x_labels      = [b["label"].replace("\n", " ") for b in deployed_bars]
    deployed_vals = [b["value"] for b in deployed_bars]
    profit_vals   = [b["value"] for b in profit_bars]

    # The Etherscan link so the viewer can jump straight to the on-chain record
    etherscan_url = f"https://etherscan.io/tx/{event['tx_hash']}"

    title_text = (
        f"Arbitrage — {event['pattern']} | "
        f"Profit: <b>${event['profit_usd']:,.2f}</b> | "
        f"Block: {event['block_number']} | "
        f"<a href='{etherscan_url}' target='_blank'>View on Etherscan</a>"
    )

    fig = go.Figure()

    # Bottom segment — capital the bot put at risk
    fig.add_trace(go.Bar(
        x=x_labels,
        y=deployed_vals,
        name="Capital deployed",
        marker_color=COLOUR_IN,
        text=[f"${v:,.2f}" for v in deployed_vals],
        textposition="inside",
        textfont=dict(size=11, color="#ffffff"),
        hovertemplate="<b>Capital deployed</b><br>$%{y:,.2f}<extra></extra>",
    ))

    # Top segment — profit stacked on top in green
    fig.add_trace(go.Bar(
        x=x_labels,
        y=profit_vals,
        name="Profit earned",
        marker_color=COLOUR_PROFIT,
        text=[f"+${v:,.2f}" for v in profit_vals],
        textposition="inside",
        textfont=dict(size=11, color="#ffffff"),
        hovertemplate="<b>Profit earned</b><br>+$%{y:,.2f}<extra></extra>",
    ))

    fig.update_layout(
        barmode="stack",
        title=dict(text=title_text, x=0.01, font=dict(size=13)),
        font=dict(size=10, color="#e0e0e0"),
        height=480,
        margin=dict(l=20, r=20, t=60, b=80),
        paper_bgcolor="#1a1a2e",
        plot_bgcolor="#12122a",
        xaxis=dict(
            tickangle=-35,
            gridcolor="#2a2a4a",
            linecolor="#2a2a4a",
        ),
        yaxis=dict(
            title="USD Value",
            gridcolor="#2a2a4a",
            linecolor="#2a2a4a",
            tickprefix="$",
        ),
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=-0.35,
            xanchor="center",
            x=0.5,
            font=dict(size=10),
        ),
    )

    return fig


def show_waterfall(flow_card: dict) -> None:
    # Open a single-event flow card in the default browser.
    import tempfile, webbrowser, os
    from src.visualizations.flow_diagram import wrap_card_in_page
    html  = wrap_card_in_page(flow_card["html"], title="Arbitrage Event")
    tmp   = tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False, encoding="utf-8")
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
            "index":     i,
            "num_hops":  event["num_hops"],
            "pattern":   event["pattern"],
            "profit":    round(event["profit_usd"], 2),
            "short_hash": short_hash,
        })
        # All cards hidden initially — JS shows the right one after filtering
        card_divs.append(
            f'<div id="card-{i}" style="display:none">{card["html"]}</div>'
        )

    events_js  = json.dumps(events_meta)
    cards_html = "\n".join(card_divs)

    # Collect unique hop counts for the filter dropdown, sorted ascending
    hop_counts     = sorted({e["num_hops"] for e in events_meta})
    hop_options    = '<option value="all">All hops</option>\n' + "\n".join(
        f'<option value="{h}">{h}-hop</option>' for h in hop_counts
    )

    html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8"/>
  <title>Top Arbitrage Events</title>
  <style>
    body       {{ background:#1a1a2e; font-family:Arial,sans-serif; color:#e0e0e0; padding:28px; margin:0; }}
    h1         {{ font-size:16px; margin-bottom:4px; }}
    .subtitle  {{ font-size:12px; color:#888; margin-bottom:20px; }}
    .controls  {{ display:flex; align-items:center; gap:16px; margin-bottom:24px; flex-wrap:wrap; }}
    .ctrl-group {{ display:flex; align-items:center; gap:8px; }}
    label      {{ font-size:13px; color:#aaa; white-space:nowrap; }}
    select     {{
      background:#0e0e24; color:#e0e0e0; border:1px solid #2a4a9a;
      padding:8px 14px; border-radius:8px; font-size:13px; cursor:pointer;
    }}
    #event-picker {{ min-width:360px; max-width:600px; }}
    select:focus {{ outline:1px solid #4a8fff; }}
    {CARD_CSS}
  </style>
</head>
<body>
  <h1>Top Arbitrage Events</h1>
  <div class="subtitle">Filter by hop count, then select an event to inspect its fund flow.</div>

  <div class="controls">
    <div class="ctrl-group">
      <label for="hop-filter">Hops:</label>
      <select id="hop-filter" onchange="applyFilter()">
        {hop_options}
      </select>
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
      const hopVal  = document.getElementById('hop-filter').value;
      // Keep only events matching the selected hop count (or all if "all")
      const matched = hopVal === 'all'
        ? EVENTS
        : EVENTS.filter(e => e.num_hops === parseInt(hopVal));

      // Show the top 10 from the filtered set in the event picker
      const top10  = matched.slice(0, 10);
      const picker = document.getElementById('event-picker');
      picker.innerHTML = top10.map((e, i) =>
        `<option value="${{e.index}}">#${{i+1}} — ${{e.pattern}} — Profit: $${{e.profit.toLocaleString('en-US', {{minimumFractionDigits:2, maximumFractionDigits:2}})}} — ${{e.short_hash}}</option>`
      ).join('\\n');

      // Show the first matching card
      if (top10.length > 0) showCard(top10[0].index);
    }}

    function showCard(index) {{
      // Hide all cards then reveal the selected one
      document.querySelectorAll('[id^="card-"]').forEach(el => el.style.display = 'none');
      document.getElementById('card-' + index).style.display = 'block';
    }}

    // Populate on page load with all events showing
    applyFilter();
  </script>
</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"Saved flow diagram -> {output_path}")
