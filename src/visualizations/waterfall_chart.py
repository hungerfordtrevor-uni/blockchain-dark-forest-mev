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
    # Build a single HTML page with a dropdown showing the top N arbitrage events.
    # Each event is a pre-built HTML card — switching the dropdown shows/hides
    # cards instantly with no server and no Plotly dependency.
    from src.visualizations.flow_diagram import CARD_CSS

    dropdown_options = []
    card_divs        = []

    for i, card in enumerate(flow_cards):
        event      = card["event"]
        short_hash = event["tx_hash"][:10] + "..."
        dropdown_options.append(
            f'<option value="{i}">'
            f'#{i+1} — {event["pattern"]} — '
            f'Profit: ${event["profit_usd"]:,.2f} — '
            f'{short_hash}'
            f'</option>'
        )
        # First card visible, rest hidden — JS toggles on dropdown change
        display = "block" if i == 0 else "none"
        card_divs.append(
            f'<div id="card-{i}" style="display:{display}">{card["html"]}</div>'
        )

    options_html = "\n".join(dropdown_options)
    cards_html   = "\n".join(card_divs)

    html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8"/>
  <title>Top Arbitrage Events</title>
  <style>
    body      {{ background:#1a1a2e; font-family:Arial,sans-serif; color:#e0e0e0; padding:28px; margin:0; }}
    h1        {{ font-size:16px; margin-bottom:4px; }}
    .subtitle {{ font-size:12px; color:#888; margin-bottom:20px; }}
    label     {{ font-size:13px; margin-right:10px; }}
    select    {{
      background:#0e0e24; color:#e0e0e0; border:1px solid #2a4a9a;
      padding:8px 14px; border-radius:8px; font-size:13px;
      width:100%; max-width:760px; cursor:pointer; margin-bottom:24px;
    }}
    select:focus {{ outline: 1px solid #4a8fff; }}
    {CARD_CSS}
  </style>
</head>
<body>
  <h1>Top Arbitrage Events</h1>
  <div class="subtitle">Select an event to inspect its hop-by-hop fund flow.</div>

  <label for="event-picker">Event:</label>
  <select id="event-picker" onchange="showCard(this.value)">
    {options_html}
  </select>

  {cards_html}

  <script>
    function showCard(index) {{
      document.querySelectorAll('[id^="card-"]').forEach(function(el) {{
        el.style.display = 'none';
      }});
      document.getElementById('card-' + index).style.display = 'block';
    }}
  </script>
</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"Saved top-N flow diagram -> {output_path}")
