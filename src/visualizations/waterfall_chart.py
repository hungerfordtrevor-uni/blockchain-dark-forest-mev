import plotly.graph_objects as go

# Colours for each bar type
COLOUR_IN      = "#4a6fa5"              # blue   — capital entering a hop
COLOUR_OUT     = "#c0392b"              # red    — capital leaving a hop
COLOUR_PROFIT  = "#27ae60"              # green  — net profit
COLOUR_REVISIT = "#e67e22"              # orange — token that appears more than once (a loop)
COLOUR_THROUGH = "#8e44ad"             # purple — intermediate pass-through token (pool-to-pool hop)


def _bar_colour(bar: dict) -> str:
    # Pick the right colour for a bar based on its type and whether the token
    # has been seen before in this transaction (which flags a loop).
    if bar["type"] == "profit":
        return COLOUR_PROFIT
    if bar["is_revisit"]:
        return COLOUR_REVISIT
    if bar["type"] == "through":
        return COLOUR_THROUGH
    if bar["type"] == "in":
        return COLOUR_IN
    return COLOUR_OUT


def build_waterfall_figure(waterfall_data: dict) -> go.Figure:
    """
    Takes the shaped bar data from waterfall_data.py and draws an interactive
    Plotly bar chart.  Blue = capital in, red = capital out, green = profit.
    Orange flags any token that appears more than once (i.e. a loop).
    """
    event = waterfall_data["event"]
    bars  = waterfall_data["bars"]

    labels  = [b["label"]           for b in bars]
    values  = [b["value"]           for b in bars]
    colours = [_bar_colour(b)       for b in bars]

    # Hover text for each bar — shows the type and USD value clearly
    hover_texts = []
    for b in bars:
        if b["type"] == "profit":
            hover_texts.append(f"<b>Net Profit</b><br>+${b['value']:,.2f}")
        elif b["type"] == "through":
            hover_texts.append(f"<b>Pass-through (intermediate hop)</b><br>~${b['value']:,.2f}")
        elif b["type"] == "in":
            hover_texts.append(f"<b>Capital in</b><br>${b['value']:,.2f}")
        else:
            hover_texts.append(f"<b>Capital out</b><br>−${b['value']:,.2f}")

    # The Etherscan link so the viewer can jump straight to the on-chain record
    etherscan_url = f"https://etherscan.io/tx/{event['tx_hash']}"

    title_text = (
        f"Arbitrage — {event['pattern']} | "
        f"Profit: <b>${event['profit_usd']:,.2f}</b> | "
        f"Block: {event['block_number']} | "
        f"<a href='{etherscan_url}' target='_blank'>View on Etherscan ↗</a>"
    )

    fig = go.Figure()

    fig.add_trace(go.Bar(
        x=labels,
        y=values,
        marker_color=colours,
        text=[f"${v:,.2f}" for v in values],
        textposition="outside",
        textfont=dict(size=10, color="#e0e0e0"),
        hovertext=hover_texts,
        hovertemplate="%{hovertext}<extra></extra>",
        # Add a glow effect to the profit bar by giving it a distinct marker line
        marker=dict(
            color=colours,
            line=dict(
                color=["#27ae60" if b["type"] == "profit" else "rgba(0,0,0,0)" for b in bars],
                width=[3 if b["type"] == "profit" else 0 for b in bars],
            )
        ),
    ))

    # Dashed connector lines between bars to guide the eye across hops
    # We draw them as invisible scatter points — Plotly handles the rest
    fig.update_layout(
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

    # Add a manual legend using invisible scatter traces — gives us labelled
    # colour swatches at the bottom without extra libraries.
    legend_items = [
        ("Capital in",                 COLOUR_IN),
        ("Capital out",                COLOUR_OUT),
        ("Net profit",                 COLOUR_PROFIT),
        ("Pass-through (intermediate)", COLOUR_THROUGH),
        ("Revisited token (loop)",     COLOUR_REVISIT),
    ]
    for name, colour in legend_items:
        fig.add_trace(go.Scatter(
            x=[None], y=[None],
            mode="markers",
            marker=dict(size=10, color=colour, symbol="square"),
            name=name,
            showlegend=True,
        ))

    return fig


def show_waterfall(waterfall_data: dict) -> None:
    # Open the chart directly in the default browser for a quick look.
    fig = build_waterfall_figure(waterfall_data)
    fig.show()


def save_waterfall_html(waterfall_data: dict, output_path: str) -> None:
    # Save as a standalone HTML file — no Python needed to open it.
    fig = build_waterfall_figure(waterfall_data)
    fig.write_html(output_path, include_plotlyjs="cdn")
    print(f"Saved waterfall chart -> {output_path}")


def save_top10_html(waterfall_data_list: list[dict], output_path: str) -> None:
    # Build a single HTML page showing the top 10 arbitrage events.
    # A dropdown at the top lets the user pick which event to view —
    # selecting one swaps out the chart below without reloading the page.
    # All 10 chart data blobs are embedded in the page so no server is needed.

    import json

    # Serialise each figure to a JSON blob that Plotly's JS library can render.
    # We do this once per event so the page just swaps data, not re-renders.
    charts_json = []
    dropdown_options = []

    for i, wd in enumerate(waterfall_data_list):
        event = wd["event"]
        fig   = build_waterfall_figure(wd)

        # Extract just the data and layout — Plotly.react() needs these
        fig_dict = fig.to_dict()
        charts_json.append({
            "data":   fig_dict["data"],
            "layout": fig_dict["layout"],
        })

        # Build a human-readable label for the dropdown
        short_hash = event["tx_hash"][:10] + "..."
        dropdown_options.append(
            f'<option value="{i}">'
            f'#{i+1} — {event["pattern"]} — '
            f'Profit: ${event["profit_usd"]:,.2f} — '
            f'{short_hash}'
            f'</option>'
        )

    charts_js   = json.dumps(charts_json)
    options_html = "\n".join(dropdown_options)

    # The page is pure HTML + JS — no framework, no server, just Plotly from CDN.
    html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8"/>
  <title>Top 10 Arbitrage Events</title>
  <script src="https://cdn.plot.ly/plotly-3.5.0.min.js"></script>
  <style>
    body      {{ background:#1a1a2e; font-family:Arial,sans-serif; color:#e0e0e0; padding:24px; margin:0; }}
    h1        {{ font-size:16px; margin-bottom:4px; }}
    .subtitle {{ font-size:12px; color:#aaa; margin-bottom:20px; }}
    label     {{ font-size:13px; margin-right:10px; }}
    select    {{
      background:#12122a; color:#e0e0e0; border:1px solid #3a3a6a;
      padding:8px 12px; border-radius:6px; font-size:13px;
      width:100%; max-width:700px; cursor:pointer; margin-bottom:20px;
    }}
    select:focus {{ outline: 1px solid #7b9cff; }}
    #chart    {{ width:100%; }}
  </style>
</head>
<body>
  <h1>Top 10 Arbitrage Events</h1>
  <div class="subtitle">Select an event to inspect its fund flow. Hover bars for detail. Click Etherscan link in the title to view on-chain.</div>

  <label for="event-picker">Event:</label>
  <select id="event-picker" onchange="showChart(this.value)">
    {options_html}
  </select>

  <div id="chart"></div>

  <script>
    // All 10 charts are pre-built and stored here — switching the dropdown
    // just tells Plotly to swap to a different data set instantly.
    const CHARTS = {charts_js};

    function showChart(index) {{
      const chart = CHARTS[index];
      Plotly.react('chart', chart.data, chart.layout, {{responsive: true}});
    }}

    // Show the first (most profitable) event on page load
    showChart(0);
  </script>
</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"Saved top-10 waterfall chart -> {output_path}")
