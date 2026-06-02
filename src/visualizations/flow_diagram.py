#"""
#Generates the HTML flow diagram cards for arbitrage visualisation.
#
#Each card shows one arbitrage event as a hop-by-hop flow:
#  [Token In] --exchange--> [Token Out] --exchange--> [Token In]
#
#with a header summary (input / output / gross profit) and a footer
#linking to Etherscan.
#"""

from src.config.visualisations import CARD_CSS, PALETTE

def _token_colour(symbol: str) -> str:
    # Pick a colour from the palette based on the token symbol so the same
    # token always gets the same colour across all charts on the page.
    return PALETTE[sum(ord(c) for c in symbol) % len(PALETTE)]


def _fmt_amount(value: float) -> str:
    # Format token amounts to something readable — large numbers get commas,
    # small numbers get more decimal places so precision isn't lost.
    if value == 0:
        return "0"
    abs_v = abs(value)
    if abs_v >= 1_000:
        return f"{value:,.4f}"
    elif abs_v >= 0.001:
        return f"{value:.4f}"
    else:
        return f"{value:.6f}"


def build_flow_card_html(event: dict, hops: list[dict]) -> str:
    """
    Build the HTML for one arbitrage event card.
    Shows a header with input/output/profit, then one row per hop
    showing which tokens were swapped and on which exchange.
    """
    if not hops:
        # No swap data found — show a minimal fallback card
        return (
            f'<div class="arb-card">'
            f'<div style="padding:20px;color:#aaa">No hop data available for '
            f'{event["tx_hash"][:16]}...</div></div>'
        )

    first_hop = hops[0]
    last_hop  = hops[-1]

    in_sym    = first_hop["token_in_symbol"]
    in_amt    = _fmt_amount(first_hop["amount_in"])
    out_sym   = last_hop["token_out_symbol"]
    out_amt   = _fmt_amount(last_hop["amount_out"])
    profit    = event["profit_usd"]

    etherscan = f"https://etherscan.io/tx/{event['tx_hash']}"

    # ── Header ──────────────────────────────────────────────────────────────
    in_colour  = _token_colour(in_sym)
    out_colour = _token_colour(out_sym)

    header = f"""
<div class="arb-header">
  <div class="arb-stat">
    <div class="stat-label">Input</div>
    <div class="stat-value">
      {in_amt}
      <span class="token-badge" style="background:{in_colour}">{in_sym}</span>
    </div>
  </div>
  <div class="arb-stat">
    <div class="stat-label">Output</div>
    <div class="stat-value">
      {out_amt}
      <span class="token-badge" style="background:{out_colour}">{out_sym}</span>
    </div>
  </div>
  <div class="arb-stat">
    <div class="stat-label">Gross Profit</div>
    <div class="stat-value {'loss-val' if profit < 0 else 'profit-val'}">${profit:,.2f}</div>
  </div>
</div>"""

    # ── Hop rows ─────────────────────────────────────────────────────────────
    rows = []
    for hop in hops:
        i_sym   = hop["token_in_symbol"]
        o_sym   = hop["token_out_symbol"]
        i_amt   = _fmt_amount(hop["amount_in"])
        o_amt   = _fmt_amount(hop["amount_out"])
        i_col   = _token_colour(i_sym)
        o_col   = _token_colour(o_sym)
        # Show the first two letters of the symbol in the circle so it's
        # recognisable even without a logo image
        i_lbl   = i_sym[:2].upper()
        o_lbl   = o_sym[:2].upper()
        proto   = hop["protocol"] or "Unknown DEX"

        rows.append(f"""
  <div class="hop-row">
    <div class="token-node">
      <div class="token-circle" style="background:{i_col}">{i_lbl}</div>
      <div>
        <div class="tok-sym">{i_sym}</div>
        <div class="tok-amt">{i_amt}</div>
      </div>
    </div>
    <div class="hop-connector">
      <div class="conn-line"></div>
      <div class="exch-pill">{proto}</div>
      <div class="conn-line"></div>
      <div class="conn-arrow">&#8594;</div>
    </div>
    <div class="token-node">
      <div class="token-circle" style="background:{o_col}">{o_lbl}</div>
      <div>
        <div class="tok-sym">{o_sym}</div>
        <div class="tok-amt">{o_amt}</div>
      </div>
    </div>
  </div>""")

    flow = '<div class="arb-flow">' + "\n".join(rows) + '\n</div>'

    # ── Footer ───────────────────────────────────────────────────────────────
    # Format the block timestamp as a readable UTC date/time if available.
    # block_timestamp is a Unix epoch integer — we convert it here in Python
    # so the HTML stays simple with no JS date handling needed.
    ts = event.get("block_timestamp")
    if ts:
        from datetime import datetime, timezone
        dt       = datetime.fromtimestamp(ts, tz=timezone.utc)
        ts_str   = dt.strftime("%d %b %Y, %H:%M UTC").lstrip("0")
        time_str = f"<span>&middot;</span><span>{ts_str}</span>"
    else:
        time_str = ""

    footer = f"""
<div class="arb-footer">
  <span>Block {event['block_number']}</span>
  {time_str}
  <span>&middot;</span>
  <span>{event['pattern']}</span>
  <a href="{etherscan}" target="_blank">View on Etherscan &#8599;</a>
</div>"""

    return f'<div class="arb-card">{header}{flow}{footer}</div>'


def wrap_card_in_page(card_html: str, title: str = "Arbitrage Event") -> str:
    """Wrap a single card in a full standalone HTML page (used for single-tx saves)."""
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8"/>
  <title>{title}</title>
  <style>
    body {{ background:#1a1a2e; font-family:Arial,sans-serif; padding:32px; margin:0; }}
    {CARD_CSS}
  </style>
</head>
<body>
  {card_html}
</body>
</html>"""
