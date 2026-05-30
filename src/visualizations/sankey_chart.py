import plotly.graph_objects as go

# Colour palette — one colour per flow link so the diagram is easy to read
# at a glance.  If there are more hops than colours we just cycle back to
# the start.
LINK_COLOURS = [
    "rgba(99,  110, 250, 0.6)",   # blue-purple
    "rgba(239, 85,  59,  0.6)",   # orange-red
    "rgba(0,   204, 150, 0.6)",   # teal
    "rgba(171, 99,  250, 0.6)",   # violet
    "rgba(255, 161, 90,  0.6)",   # amber
]


def _link_colour(index: int) -> str:
    # Pick a colour from the palette, wrapping around if there are lots of hops.
    return LINK_COLOURS[index % len(LINK_COLOURS)]


def build_sankey_figure(sankey_data: dict) -> go.Figure:
    """
    Takes the shaped data from sankey_data.py and turns it into a Plotly
    Sankey figure object.  The figure can then be shown in a browser or
    saved as an HTML file.
    """
    event       = sankey_data["event"]
    node_labels = sankey_data["node_labels"]
    sources     = sankey_data["sources"]
    targets     = sankey_data["targets"]
    values      = sankey_data["values"]
    link_labels = sankey_data["link_labels"]

    # Build a colour for each link based on its position in the hop chain
    link_colours = [_link_colour(i) for i in range(len(sources))]

    # The Etherscan URL lets the viewer jump straight to the on-chain record
    # for this transaction — handy for digging into the raw details.
    etherscan_url = f"https://etherscan.io/tx/{event['tx_hash']}"

    # The chart title packs in the key facts at a glance:
    # profit, pattern type, and a clickable Etherscan link.
    title_text = (
        f"Arbitrage — {event['pattern']} | "
        f"Profit: <b>${event['profit_usd']:,.2f}</b> | "
        f"Block: {event['block_number']} | "
        f"<a href='{etherscan_url}' target='_blank'>View on Etherscan ↗</a>"
    )

    # Every node gets the same Etherscan hover tip — so no matter which token
    # step the user hovers over, they always see the link to inspect the tx.
    node_hover_texts = [
        f"<b>{label}</b><br>"
        f"<a href='{etherscan_url}' target='_blank'>🔍 View tx on Etherscan ↗</a>"
        for label in node_labels
    ]

    fig = go.Figure(
        go.Sankey(
            arrangement="snap",   # keeps nodes aligned in tidy columns
            node=dict(
                # Each node is one step in the token path (e.g. WETH, USDC)
                label=node_labels,
                pad=20,           # vertical breathing room between nodes
                thickness=20,
                line=dict(color="black", width=0.5),
                # The hover tooltip on each node shows the token name and
                # a direct link to the full transaction on Etherscan.
                customdata=node_hover_texts,
                hovertemplate="%{customdata}<extra></extra>",
            ),
            link=dict(
                source=sources,
                target=targets,
                # The value controls the thickness of each flow band —
                # bigger value = thicker band = more money moving through.
                value=values,
                label=link_labels,
                color=link_colours,
                # Show the USD amount when the user hovers over a flow band
                customdata=link_labels,
                hovertemplate=(
                    "<b>Flow value:</b> %{customdata}<br>"
                    "<extra></extra>"
                ),
            ),
        )
    )

    fig.update_layout(
        title=dict(text=title_text, x=0.01, font=dict(size=14)),
        font_size=12,
        height=450,
        margin=dict(l=20, r=20, t=60, b=20),
        paper_bgcolor="#1a1a2e",   # dark background — fits the "dark forest" theme
        font_color="#e0e0e0",
    )

    return fig


def show_sankey(sankey_data: dict) -> None:
    # Render the chart in the default browser.  Good for quick local inspection.
    fig = build_sankey_figure(sankey_data)
    fig.show()


def save_sankey_html(sankey_data: dict, output_path: str) -> None:
    # Save the chart as a standalone HTML file that anyone can open without
    # needing Python installed.
    fig = build_sankey_figure(sankey_data)
    fig.write_html(output_path, include_plotlyjs="cdn")
    print(f"Saved Sankey chart → {output_path}")
