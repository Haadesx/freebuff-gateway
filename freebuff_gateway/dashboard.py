"""
Usage dashboard — serves a single HTML page with live usage stats.
"""

from freebuff_gateway.db import db


def render_dashboard() -> str:
    """Render the usage dashboard HTML page."""
    totals = db.get_totals()
    provider_breakdown = db.get_provider_breakdown()
    recent = db.get_recent_requests(limit=30)

    costs_display = f"${totals['cost_avoided']:.4f}"
    if totals['cost_avoided'] >= 1:
        costs_display = f"${totals['cost_avoided']:.2f}"
    if totals['cost_avoided'] >= 1000:
        costs_display = f"${totals['cost_avoided']:.0f}"

    # Build provider breakdown rows
    provider_rows = ""
    for p in provider_breakdown:
        pct = (p["count"] / max(totals["total_requests"], 1)) * 100
        provider_rows += f"""
        <tr>
            <td>{p["provider"]}</td>
            <td>{p["count"]}</td>
            <td>{p["tokens"]:,}</td>
            <td>{pct:.1f}%</td>
        </tr>"""

    # Build recent requests rows
    recent_rows = ""
    for r in recent:
        status_icon = "✓" if r["success"] else "✗"
        status_class = "success" if r["success"] else "error"
        recent_rows += f"""
        <tr>
            <td class="time-col">{r["datetime"]}</td>
            <td>{r["model"][:40]}</td>
            <td><span class="provider-badge {r["provider"]}">{r["provider"]}</span></td>
            <td class="num">{r["input_tokens"]:,}</td>
            <td class="num">{r["output_tokens"]:,}</td>
            <td class="num">{r["response_time_ms"]:.0f}ms</td>
            <td class="{status_class}">{status_icon}</td>
        </tr>"""

    if not recent_rows:
        recent_rows = '<tr><td colspan="7" class="empty">No requests yet. Start using the gateway!</td></tr>'

    success_rate = (
        (totals["successful_requests"] / max(totals["total_requests"], 1)) * 100
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>FreeBuff Gateway — Usage Dashboard</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, sans-serif;
    background: #0f0f1a;
    color: #e0e0e0;
    min-height: 100vh;
    padding: 0;
  }}
  .header {{
    background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
    border-bottom: 1px solid #2a2a4a;
    padding: 2rem 2rem 1.5rem;
  }}
  .header h1 {{
    font-size: 1.8rem;
    font-weight: 700;
    color: #fff;
    margin-bottom: 0.3rem;
  }}
  .header p {{
    color: #8888aa;
    font-size: 0.95rem;
  }}
  .container {{ max-width: 1200px; margin: 0 auto; padding: 1.5rem 2rem; }}
  .stats-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 1rem;
    margin-bottom: 2rem;
  }}
  .stat-card {{
    background: #1a1a2e;
    border: 1px solid #2a2a4a;
    border-radius: 12px;
    padding: 1.3rem;
    text-align: center;
    transition: transform 0.2s;
  }}
  .stat-card:hover {{ transform: translateY(-2px); }}
  .stat-value {{
    font-size: 2rem;
    font-weight: 700;
    color: #fff;
    margin-bottom: 0.3rem;
  }}
  .stat-label {{
    font-size: 0.8rem;
    color: #8888aa;
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }}
  .stat-card.cost .stat-value {{ color: #4ade80; }}
  .stat-card.tokens .stat-value {{ color: #60a5fa; }}
  .stat-card.requests .stat-value {{ color: #c084fc; }}
  .stat-card.success .stat-value {{ color: #fbbf24; }}
  .stat-card.speed .stat-value {{ color: #34d399; }}
  h2 {{
    font-size: 1.2rem;
    font-weight: 600;
    margin: 1.5rem 0 0.8rem;
    color: #ccc;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    background: #1a1a2e;
    border-radius: 12px;
    overflow: hidden;
    border: 1px solid #2a2a4a;
  }}
  th {{
    text-align: left;
    padding: 0.75rem 1rem;
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #8888aa;
    background: #12121e;
    border-bottom: 1px solid #2a2a4a;
  }}
  td {{
    padding: 0.6rem 1rem;
    font-size: 0.88rem;
    border-bottom: 1px solid #1e1e32;
  }}
  tr:last-child td {{ border-bottom: none; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .time-col {{ color: #888; font-size: 0.82rem; }}
  .provider-badge {{
    display: inline-block;
    padding: 0.15rem 0.5rem;
    border-radius: 4px;
    font-size: 0.75rem;
    font-weight: 600;
    text-transform: uppercase;
  }}
  .provider-badge.freebuff {{ background: #1a3a2e; color: #4ade80; }}
  .provider-badge.openrouter {{ background: #1e2a3e; color: #60a5fa; }}
  .provider-badge.ollama {{ background: #2e1e3e; color: #c084fc; }}
  .success {{ color: #4ade80; }}
  .error {{ color: #f87171; }}
  .empty {{ text-align: center; padding: 2rem; color: #666; }}
  .footer {{
    text-align: center;
    padding: 1.5rem;
    color: #555;
    font-size: 0.8rem;
  }}
  .refresh-link {{
    display: inline-block;
    margin-top: 0.5rem;
    color: #60a5fa;
    text-decoration: none;
    font-size: 0.85rem;
  }}
  .refresh-link:hover {{ text-decoration: underline; }}
  @media (max-width: 768px) {{
    .container {{ padding: 1rem; }}
    .stats-grid {{ grid-template-columns: repeat(2, 1fr); }}
    .time-col {{ display: none; }}
  }}
</style>
</head>
<body>
  <div class="header">
    <h1>⚡ FreeBuff Gateway Dashboard</h1>
    <p>Usage monitoring — tokens saved, costs avoided, requests served</p>
    <a href="javascript:location.reload()" class="refresh-link">↻ Refresh</a>
  </div>
  <div class="container">
    <div class="stats-grid">
      <div class="stat-card cost">
        <div class="stat-value">{costs_display}</div>
        <div class="stat-label">Cost Avoided</div>
      </div>
      <div class="stat-card tokens">
        <div class="stat-value">{totals['total_tokens']:,}</div>
        <div class="stat-label">Total Tokens</div>
      </div>
      <div class="stat-card requests">
        <div class="stat-value">{totals['total_requests']:,}</div>
        <div class="stat-label">Requests Served</div>
      </div>
      <div class="stat-card success">
        <div class="stat-value">{success_rate:.0f}%</div>
        <div class="stat-label">Success Rate</div>
      </div>
      <div class="stat-card speed">
        <div class="stat-value">{totals['avg_response_time']:.0f}ms</div>
        <div class="stat-label">Avg Response Time</div>
      </div>
    </div>

    <h2>📊 Provider Breakdown</h2>
    <table>
      <thead><tr>
        <th>Provider</th>
        <th>Requests</th>
        <th>Tokens</th>
        <th>Share</th>
      </tr></thead>
      <tbody>
        {provider_rows}
      </tbody>
    </table>

    <h2>📋 Recent Requests</h2>
    <table>
      <thead><tr>
        <th>Time</th>
        <th>Model</th>
        <th>Provider</th>
        <th class="num">In</th>
        <th class="num">Out</th>
        <th class="num">Latency</th>
        <th></th>
      </tr></thead>
      <tbody>
        {recent_rows}
      </tbody>
    </table>
  </div>
  <div class="footer">
    FreeBuff Gateway v0.1.0 — Free OpenAI-compatible API gateway
  </div>
</body>
</html>"""
