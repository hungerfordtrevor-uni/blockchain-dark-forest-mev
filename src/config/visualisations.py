
############################################################
#                 Sankey
############################################################

# Colour constants — kept consistent with the existing dark theme used
# across the rest of the visualisation files.
BG_COLOUR      = "#1a1a2e"   # page background
PAPER_COLOUR   = "#0e0e24"   # chart background
ATTACKER_COLOUR = "#f39c12"  # orange — attacker capital
VICTIM_COLOUR  = "#4a6fa5"   # neutral blue for the victim node
POOL_COLOUR    = "#7788bb"   # mid-tone blue for the pool node
PROFIT_COLOUR  = "#2ecc71"   # green  — attacker profit (they win)
LOSS_COLOUR    = "#e74c3c"   # red    — victim loss (they lose)
TEXT_COLOUR    = "#c8d0e8"   # light text on dark background


############################################################
#                 Flow Diagram
############################################################

# Colour palette for token circles — consistent colour per symbol across all cards
PALETTE = [
    "#4a6fa5", "#8e44ad", "#27ae60", "#e67e22",
    "#c0392b", "#2980b9", "#f39c12", "#16a085",
]

# All the CSS for the card — imported and embedded by waterfall_chart.py
CARD_CSS = """
* { box-sizing: border-box; }
.arb-card {
  background: #0e0e24;
  border: 1px solid #2a4a9a;
  border-radius: 12px;
  overflow: hidden;
  max-width: 860px;
  margin: 0 auto;
  box-shadow: 0 2px 28px rgba(40,80,180,0.18);
}
.arb-header {
  display: flex;
  border-bottom: 1px solid #1a2a4a;
}
.arb-stat {
  flex: 1;
  padding: 14px 20px;
  text-align: center;
}
.arb-stat + .arb-stat { border-left: 1px solid #1a2a4a; }
.stat-label {
  font-size: 10px;
  color: #556688;
  text-transform: uppercase;
  letter-spacing: 1px;
  margin-bottom: 5px;
}
.stat-value {
  font-size: 15px;
  font-weight: 600;
  color: #c8d0e8;
}
.profit-val { color: #2ecc71; font-size: 16px; }
.loss-val   { color: #e74c3c; font-size: 16px; }
.token-badge {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
  color: #fff;
  margin-left: 5px;
  vertical-align: middle;
}
.arb-flow {
  padding: 20px 28px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.hop-row {
  display: flex;
  align-items: center;
}
.token-node {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 165px;
  flex-shrink: 0;
}
.token-circle {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 800;
  font-size: 13px;
  color: #fff;
  flex-shrink: 0;
  letter-spacing: -1px;
}
.tok-sym { font-size: 13px; font-weight: 700; color: #d8e0f0; }
.tok-amt { font-size: 11px; color: #778899; font-family: monospace; margin-top: 2px; }
.hop-connector {
  flex: 1;
  display: flex;
  align-items: center;
  padding: 0 4px;
}
.conn-line { flex: 1; height: 1px; background: #2a3a6a; }
.exch-pill {
  background: #0a0a1e;
  border: 1px solid #2a3a6a;
  border-radius: 20px;
  padding: 4px 12px;
  font-size: 10px;
  color: #7788bb;
  white-space: nowrap;
  margin: 0 8px;
  flex-shrink: 0;
}
.conn-arrow { color: #3a6aaa; font-size: 18px; margin-left: 4px; flex-shrink: 0; }
.arb-footer {
  display: flex;
  align-items: center;
  padding: 10px 24px;
  border-top: 1px solid #1a2a4a;
  font-size: 11px;
  color: #445566;
  gap: 8px;
}
.arb-footer a { color: #4a8fff; text-decoration: none; margin-left: auto; }
.arb-footer a:hover { text-decoration: underline; }
"""
