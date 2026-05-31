"""
Builds the Sankey (flow) diagram for a single sandwich attack.

A Sankey diagram uses arrows whose thickness represents the amount of money
flowing — thick arrow = big amount, thin arrow = small amount.

For a sandwich attack the flow looks like this:

  [Victim's Trade Value]
         |
         v
  [Liquidity Pool]
       /     \
      v       v
  [Attacker  [Victim Gets
   Profit]    Back]

This makes it immediately obvious how much of the victim's money ended up
in the attacker's pocket vs. how much came back to the victim.
"""

# Colour constants — kept consistent with the existing dark theme used
# across the rest of the visualisation files.
_BG_COLOUR     = "#1a1a2e"   # page background
_PAPER_COLOUR  = "#0e0e24"   # chart background
_VICTIM_COLOUR = "#4a6fa5"   # neutral blue for the victim node
_POOL_COLOUR   = "#7788bb"   # mid-tone blue for the pool node
_PROFIT_COLOUR = "#2ecc71"   # green  — attacker profit (they win)
_LOSS_COLOUR   = "#e74c3c"   # red    — victim loss (they lose)
_TEXT_COLOUR   = "#c8d0e8"   # light text on dark background


def build_sankey_html(event: dict, financials: dict) -> str:
    """
    Given one sandwich attack event and its financial numbers, return a
    self-contained HTML string containing the Plotly Sankey diagram.

    The 'event' dict comes from get_all_sandwich_events().
    The 'financials' dict comes from get_sandwich_financials().
    """
    try:
        import plotly.graph_objects as go
    except ImportError:
        # If Plotly isn't installed, return a plain error card so the page
        # still loads — the user will just see a message instead of a chart.
        return '<div style="color:#e74c3c;padding:20px;">Plotly not installed — run: pip install plotly</div>'

    victim_value   = financials.get("victim_value")
    attacker_profit = financials.get("attacker_profit")
    victim_loss    = financials.get("victim_loss")
    token_type     = financials.get("token_type") or "value"

    # If we have no financial data at all, show a fallback message rather than
    # an empty or broken chart.
    if victim_value is None:
        return (
            f'<div style="color:#aaa;padding:20px;font-family:Arial,sans-serif;">'
            f'No swap value data available for this attack '
            f'(block {event["block_number"]}).</div>'
        )

    # Clamp any negative values to zero — a negative profit or loss here means
    # the data is incomplete, and a negative-width Sankey arrow doesn't render.
    attacker_profit = max(attacker_profit or 0.0, 0.0)
    victim_back     = max((victim_value or 0.0) - attacker_profit, 0.0)

    # Map the internal token_type codes to readable labels.
    # "native" means the chain's native coin (ETH on Ethereum), not a token symbol.
    _unit_labels = {"native": "ETH", "usd": "USD", "eth": "ETH"}
    unit = _unit_labels.get((token_type or "").lower(), (token_type or "?").upper())

    # ── Sankey node and link definitions ─────────────────────────────────────
    # Plotly Sankey works with an index-based system:
    #   Node 0 = Victim's Trade  (source of all value)
    #   Node 1 = Liquidity Pool  (the pool that was squeezed)
    #   Node 2 = Attacker Profit (what the bot kept)
    #   Node 3 = Victim Received (what came back to the victim)

    # Sankey node labels don't render HTML — use a newline for the second line.
    node_labels = [
        f"Victim Trade\n{victim_value:.4f} {unit}",
        "Liquidity Pool",
        f"Attacker Profit\n{attacker_profit:.4f} {unit}",
        f"Victim Received\n{victim_back:.4f} {unit}",
    ]
    node_colours = [_VICTIM_COLOUR, _POOL_COLOUR, _PROFIT_COLOUR, _LOSS_COLOUR]

    # Links define which nodes are connected and how much flows between them.
    # source / target are node indices from the list above.
    link_sources  = [0, 1, 1]                          # from: Victim, Pool, Pool
    link_targets  = [1, 2, 3]                          # to:   Pool, Attacker, Victim
    link_values   = [victim_value, attacker_profit, victim_back]
    link_colours  = [
        "rgba(74,111,165,0.45)",    # victim -> pool (neutral blue, semi-transparent)
        "rgba(46,204,113,0.55)",    # pool -> attacker (green, they profit)
        "rgba(231,76,60,0.45)",     # pool -> victim (red, they lose)
    ]
    link_labels = [
        f"{victim_value:.4f} {unit} enters pool",
        f"{attacker_profit:.4f} {unit} captured by bot",
        f"{victim_back:.4f} {unit} returned to victim",
    ]

    fig = go.Figure(go.Sankey(
        arrangement="snap",
        node=dict(
            pad=24,
            thickness=20,
            line=dict(color="#2a3a6a", width=0.5),
            label=node_labels,
            color=node_colours,
        ),
        link=dict(
            source=link_sources,
            target=link_targets,
            value=link_values,
            color=link_colours,
            label=link_labels,
        ),
    ))

    # Short attacker/victim addresses for the title — full hashes are too long
    attacker_short = event["attacker"][:10] + "..."
    victim_short   = event["victim"][:10]   + "..."

    fig.update_layout(
        title=dict(
            text=(
                f"Sandwich Attack — Block {event['block_number']}<br>"
                f"<span style='font-size:12px;color:#778899'>"
                f"Attacker: {attacker_short} &nbsp;|&nbsp; Victim: {victim_short}"
                f"</span>"
            ),
            font=dict(color=_TEXT_COLOUR, size=15),
            x=0.01,
        ),
        paper_bgcolor=_PAPER_COLOUR,
        plot_bgcolor=_PAPER_COLOUR,
        # Layout-level font applies to all text in the chart including node labels —
        # this overrides Plotly's default white-glow style on Sankey labels.
        font=dict(color=_TEXT_COLOUR, family="Arial, sans-serif", size=12),
        margin=dict(t=80, l=20, r=20, b=20),
        height=380,
    )

    # include_plotlyjs=False means the chart snippet contains no <script> CDN tag —
    # the page wrapper (visualize_sandwich.py) loads Plotly once in the <head>
    # instead of repeating it for every single diagram on the page.
    chart_html = fig.to_html(full_html=False, include_plotlyjs=False)

    # Add a footer with Etherscan links for all three transactions involved in
    # the attack — same style as the arbitrage card footer in flow_diagram.py.
    # Having all three lets you click through and verify the squeeze on-chain.
    # Ensure tx hashes have the 0x prefix — the DB stores them without it.
    def etherscan_url(tx_hash: str) -> str:
        h = tx_hash if tx_hash.startswith("0x") else "0x" + tx_hash
        return f"https://etherscan.io/tx/{h}"

    footer = f"""
<div style="
  display:flex; align-items:center; gap:16px;
  padding:10px 4px; margin-top:4px;
  border-top:1px solid #1a2a4a;
  font-size:11px; color:#445566;
  font-family:Arial,sans-serif;
">
  <span>Block {event['block_number']}</span>
  <span>&middot;</span>
  <span>{event['pattern'] or 'sandwich'}</span>
  <span style="margin-left:auto; display:flex; gap:12px;">
    <a href="{etherscan_url(event['frontrun_tx'])}" target="_blank" style="color:#4a8fff;text-decoration:none;">
      Frontrun &#8599;
    </a>
    <a href="{etherscan_url(event['victim_tx'])}" target="_blank" style="color:#e74c3c;text-decoration:none;">
      Victim &#8599;
    </a>
    <a href="{etherscan_url(event['backrun_tx'])}" target="_blank" style="color:#2ecc71;text-decoration:none;">
      Backrun &#8599;
    </a>
  </span>
</div>"""

    return chart_html + footer
