"""
Builds the Sankey (flow) diagram for a single sandwich attack.

A Sankey diagram uses arrows whose thickness represents the amount of money
flowing — thick arrow = big amount, thin arrow = small amount.

When real victim token amounts are available (attacks detected after the
SCRUM-157 upgrade) the diagram shows five flows:

  [Attacker Capital In]   [Victim Trade In]
            \                  /
             v                v
            [Liquidity Pool]
           /        |         \
          v         v          v
  [Attacker    [Victim      [Victim
   Return]      Received]    Slippage Loss]

When only base_value data is available (older attacks) it falls back to the
original three-node layout so existing records still render correctly.
"""

# Colour constants — kept consistent with the existing dark theme used
# across the rest of the visualisation files.
_BG_COLOUR      = "#1a1a2e"   # page background
_PAPER_COLOUR   = "#0e0e24"   # chart background
_ATTACKER_COLOUR = "#f39c12"  # orange — attacker capital
_VICTIM_COLOUR  = "#4a6fa5"   # neutral blue for the victim node
_POOL_COLOUR    = "#7788bb"   # mid-tone blue for the pool node
_PROFIT_COLOUR  = "#2ecc71"   # green  — attacker profit (they win)
_LOSS_COLOUR    = "#e74c3c"   # red    — victim loss (they lose)
_TEXT_COLOUR    = "#c8d0e8"   # light text on dark background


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

    victim_value    = financials.get("victim_value")
    attacker_profit = financials.get("attacker_profit")
    frontrun_val    = financials.get("frontrun_value")
    backrun_val     = financials.get("backrun_value")
    victim_amt_in   = financials.get("victim_amount_in")
    victim_amt_out  = financials.get("victim_amount_out")
    token_type      = financials.get("token_type") or "value"

    # If we have no financial data at all, show a fallback message rather than
    # an empty or broken chart.
    if victim_value is None:
        return (
            f'<div style="color:#aaa;padding:20px;font-family:Arial,sans-serif;">'
            f'No swap value data available for this attack '
            f'(block {event["block_number"]}).</div>'
        )

    # Map the internal token_type codes to readable labels.
    # "native" means the chain's native coin (ETH on Ethereum), not a token symbol.
    _unit_labels = {"native": "ETH", "usd": "USD", "eth": "ETH"}
    unit = _unit_labels.get((token_type or "").lower(), (token_type or "?").upper())

    # ── Five-node layout (used when frontrun/backrun base_values are available) ──
    # All flow values are in base_value units (ETH or USD) so the band widths are
    # directly comparable.  Raw token amounts stored on the event are shown as
    # human-readable annotations in node labels only — they must NOT drive flow
    # values because victim_amount_in is in one token and victim_amount_out is in
    # a completely different token, so putting them on the same scale is meaningless.
    #
    # Node 0 = Attacker Capital In   (frontrun_val)
    # Node 1 = Victim Trade In       (victim_val)
    # Node 2 = Liquidity Pool
    # Node 3 = Attacker Return       (backrun_val)
    # Node 4 = Victim Received       (victim_val − attacker_profit, in base_value)
    # Node 5 = Victim Slippage Loss  (attacker_profit expressed in base_value)
    victim_loss      = financials.get("victim_loss")
    attacker_capital = financials.get("attacker_capital")

    if frontrun_val is not None and backrun_val is not None and victim_value is not None:
        # Use attacker_capital (frontrun + any extra bundled backrun capital) when
        # available — falls back to frontrun_val for attacks with no bundled capital.
        attacker_in_val      = attacker_capital if attacker_capital is not None else frontrun_val
        attacker_profit_val  = max(backrun_val - attacker_in_val, 0.0)
        attacker_in  = max(attacker_in_val, 0.0)
        attacker_out = max(backrun_val, 0.0)

        # Use the pre-attack-price slippage calculation from db_queries when
        # available.  The old proxy (slippage ≈ attacker profit) breaks whenever
        # attacker profit is denominated differently to the victim's trade — e.g.
        # a WETH→Token attack where the attacker's huge ETH return dwarfs the
        # tiny victim trade.  The real slippage can never exceed the victim's own
        # input value, so we clamp as a safety net regardless.
        if victim_loss is not None:
            slippage_val = min(victim_loss, victim_value)
        else:
            slippage_val = min(attacker_profit_val, victim_value)
        victim_received_val = max(victim_value - slippage_val, 0.0)

        # Annotate with raw token counts where available so the reader can see
        # actual token quantities, while keeping the flow bands in comparable units.
        victim_out_annotation = (
            f"\n({victim_amt_out:.2f} tokens received)" if victim_amt_out is not None else ""
        )
        victim_in_annotation = (
            f"\n({victim_amt_in:.4f} tokens sent)" if victim_amt_in is not None else ""
        )

        node_labels = [
            f"Attacker Capital\n{attacker_in:.4f} {unit}" + (
                f"\n(incl. {attacker_in - max(frontrun_val, 0.0):.4f} bundled)"
                if attacker_capital is not None and attacker_capital > (frontrun_val or 0.0)
                else ""
            ),
            f"Victim Trade\n{victim_value:.4f} {unit}{victim_in_annotation}",
            "Liquidity Pool",
            f"Attacker Return\n{attacker_out:.4f} {unit}",
            f"Victim Received\n{victim_received_val:.4f} {unit}{victim_out_annotation}",
            f"Victim Slippage Loss\n{slippage_val:.4f} {unit}",
        ]
        node_colours = [
            _ATTACKER_COLOUR, _VICTIM_COLOUR, _POOL_COLOUR,
            _ATTACKER_COLOUR, _PROFIT_COLOUR, _LOSS_COLOUR,
        ]

        link_sources = [0, 1, 2, 2, 2]
        link_targets = [2, 2, 3, 4, 5]
        # Use a minimum of 0.0001 so zero-value links still render as a hairline
        # rather than disappearing entirely — keeps the graph readable.
        link_values  = [
            max(attacker_in,        0.0001),
            max(victim_value,       0.0001),
            max(attacker_out,       0.0001),
            max(victim_received_val, 0.0001),
            max(slippage_val,       0.0001),
        ]
        link_colours = [
            "rgba(243,156,18,0.50)",    # attacker capital  -> pool (orange)
            "rgba(74,111,165,0.45)",    # victim trade      -> pool (blue)
            "rgba(243,156,18,0.60)",    # pool -> attacker return (orange)
            "rgba(46,204,113,0.55)",    # pool -> victim received (green)
            "rgba(231,76,60,0.65)",     # pool -> slippage loss (red)
        ]
        link_labels = [
            f"{attacker_in:.4f} {unit} attacker capital in",
            f"{victim_value:.4f} {unit} victim trade value",
            f"{attacker_out:.4f} {unit} attacker extracted",
            f"{victim_received_val:.4f} {unit} returned to victim",
            f"{slippage_val:.4f} {unit} lost to slippage",
        ]

    else:
        # ── Three-node fallback (older attacks without stored token amounts) ────
        # Keeps existing records rendering correctly with the approximation that
        # was used before this upgrade.
        attacker_profit_clamped = max(attacker_profit or 0.0, 0.0)
        victim_back = max((victim_value or 0.0) - attacker_profit_clamped, 0.0)

        node_labels = [
            f"Victim Trade\n{victim_value:.4f} {unit}",
            "Liquidity Pool",
            f"Attacker Profit\n{attacker_profit_clamped:.4f} {unit}",
            f"Victim Received\n{victim_back:.4f} {unit}",
        ]
        node_colours = [_VICTIM_COLOUR, _POOL_COLOUR, _PROFIT_COLOUR, _LOSS_COLOUR]

        link_sources = [0, 1, 1]
        link_targets = [1, 2, 3]
        link_values  = [victim_value, attacker_profit_clamped, victim_back]
        link_colours = [
            "rgba(74,111,165,0.45)",
            "rgba(46,204,113,0.55)",
            "rgba(231,76,60,0.45)",
        ]
        link_labels = [
            f"{victim_value:.4f} {unit} enters pool",
            f"{attacker_profit_clamped:.4f} {unit} captured by bot",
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
    chart_html = fig.to_html(full_html=False, include_plotlyjs=False, config={"responsive": True})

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
