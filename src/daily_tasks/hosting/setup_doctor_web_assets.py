"""Responsibility: Render self-contained HTML5/CSS/JS assets for the Daily Tasks Local Web Console.
Public interface:
`-- render_web_console_html(csrf_token, version)
"""

from __future__ import annotations

import html
import json
from typing import Final

_NYSSA_MARK_PATH: Final = "M8 6 20 16V58H8ZM25 20 39 32V46L25 34ZM44 6H56V58L44 48Z"
_NYSSA_MARK_SVG: Final = (
    f'<svg width="26" height="26" viewBox="0 0 64 64" aria-hidden="true">'
    f'<path fill="#CC0000" d="{_NYSSA_MARK_PATH}"/></svg>'
)
_FAVICON_URI: Final = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
    f"%3Cpath fill='%23CC0000' d='{_NYSSA_MARK_PATH}'/%3E%3C/svg%3E"
)
_THEME_INIT_JS: Final = (
    "try{var t=localStorage.getItem('theme'),d=window.matchMedia('(prefers-color-scheme: dark)').matches;"
    "var dark=t==='dark'||(!t&&d);document.documentElement.classList.toggle('dark',dark);"
    "document.documentElement.classList.toggle('light',!dark);}catch(e){}"
)

_CONSOLE_CSS: Final = """
:root, :root.light {
  --bg: #ffffff; --surface: #f4f4f5; --fg: #18181b; --muted: #52525b; --border: #d4d4d8;
  --accent: #cc0000; --accent-hover: #a30000; --ok: #16a34a; --warn: #ea580c; --err: #cc0000;
}
:root.dark {
  --bg: #09090b; --surface: #18181b; --fg: #fafafa; --muted: #a1a1aa; --border: #27272a;
  --accent: #cc0000; --accent-hover: #e60000; --ok: #22c55e; --warn: #f59e0b; --err: #ef4444;
}
* { box-sizing: border-box; }
body { margin: 0; font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: var(--bg); color: var(--fg); font-size: 14px; line-height: 1.5; }
header { display: flex; align-items: center; justify-content: space-between; padding: 12px 24px;
  border-bottom: 1px solid var(--border); background: var(--surface); position: sticky; top: 0; z-index: 10; }
.brand { display: flex; align-items: center; gap: 10px; font-weight: 650; font-size: 15px; }
.actions { display: flex; align-items: center; gap: 8px; }
main { max-width: 1120px; margin: 0 auto; padding: 24px; display: grid; gap: 20px; }
.grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }
@media (max-width: 860px) { .grid { grid-template-columns: 1fr; } }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 20px; }
.card h2 { margin: 0 0 12px; font-size: 15px; font-weight: 600; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { text-align: left; padding: 8px 6px; border-bottom: 1px solid var(--border); }
th { color: var(--muted); font-weight: 600; }
code, pre { font-family: "JetBrains Mono", Consolas, monospace; font-size: 12px; }
pre { background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 12px;
  overflow-x: auto; max-height: 280px; margin: 10px 0 0; }
label { display: block; margin: 10px 0 4px; font-weight: 500; color: var(--muted); font-size: 12px; }
input, select { width: 100%; padding: 8px 10px; border-radius: 4px; border: 1px solid var(--border);
  background: var(--bg); color: var(--fg); font-size: 13px; }
button { cursor: pointer; padding: 7px 13px; border-radius: 4px; border: 1px solid var(--border);
  background: var(--bg); color: var(--fg); font-size: 13px; font-weight: 500; }
button.primary { background: var(--accent); color: #ffffff; border-color: var(--accent); }
button.primary:hover { background: var(--accent-hover); }
.pill { display: inline-block; padding: 2px 8px; border-radius: 9999px; font-size: 11px; font-weight: 600; }
.pill-ok { background: color-mix(in srgb, var(--ok) 18%, transparent); color: var(--ok); }
.pill-warn { background: color-mix(in srgb, var(--warn) 18%, transparent); color: var(--warn); }
.pill-err { background: color-mix(in srgb, var(--err) 18%, transparent); color: var(--err); }
#status-banner { min-height: 22px; font-size: 13px; }
"""

_CONSOLE_JS: Final = """
const TOKEN = __TOKEN__;
function toggleTheme() {
  const dark = !document.documentElement.classList.contains('dark');
  document.documentElement.classList.toggle('dark', dark);
  document.documentElement.classList.toggle('light', !dark);
  try { localStorage.setItem('theme', dark ? 'dark' : 'light'); } catch (e) {}
}
function pill(status) {
  const s = String(status || '').toLowerCase();
  const cls = (s === 'ok' || s === 'pass' || s === 'true') ? 'pill-ok' : (s === 'error' ? 'pill-err' : 'pill-warn');
  return '<span class="pill ' + cls + '">' + s.toUpperCase() + '</span>';
}
function formPayload() {
  const disabled = document.getElementById('disabled_sources').value
    .split(',').map(s => s.trim()).filter(Boolean);
  return {
    vault_root: document.getElementById('vault_root').value.trim(),
    user_name: document.getElementById('user_name').value.trim(),
    user_email: document.getElementById('user_email').value.trim(),
    timezone: document.getElementById('timezone').value.trim(),
    projects_root: document.getElementById('projects_root').value.trim(),
    daily_plans_relative: document.getElementById('daily_plans_relative').value.trim(),
    templates_dir: document.getElementById('templates_dir').value.trim(),
    disabled_sources: disabled,
    initial_lookback_days: Number(document.getElementById('lookback').value || 7),
    set_default_vault: true
  };
}
async function loadState() {
  const res = await fetch('/api/state');
  const data = await res.json();
  const p = (data.status && data.status.payload) || {};
  document.getElementById('overall-pill').innerHTML = pill(p.setup_complete ? 'pass' : 'warn');
  const scopeRows = (p.scope_checks || []).map(r =>
    '<tr><td>' + r.scope + '</td><td>' + pill(r.status) + '</td><td><code>' + r.path + '</code></td></tr>'
  ).join('');
  document.getElementById('scope-body').innerHTML = scopeRows || '<tr><td colspan="3">No scope data</td></tr>';
  const gates = p.gates || {};
  const gateRows = [
    ['1. Live MCP Server', gates.mcp_server_live],
    ['2. Schema v2 Configuration', gates.schema_v2_profiles_valid],
    ['3. Vault Templates Baseline', gates.templates_baseline_present],
    ['4. Communication Sources', gates.sources_configured]
  ].map(([k, v]) => '<tr><td>' + k + '</td><td>' + pill(v ? 'pass' : 'missing') + '</td></tr>').join('');
  document.getElementById('gates-body').innerHTML = gateRows;
  const prop = p.proposed_settings || {};
  document.getElementById('vault_root').value = prop.vault_root || p.vault_root || '';
  document.getElementById('user_name').value = prop.user_name || '';
  document.getElementById('user_email').value = prop.user_email || '';
  document.getElementById('timezone').value = prop.timezone || p.host_timezone || '';
  document.getElementById('projects_root').value = prop.projects_root || '';
  document.getElementById('daily_plans_relative').value = prop.daily_plans_relative || '';
  document.getElementById('templates_dir').value = prop.templates_dir || '';
  document.getElementById('lookback').value = prop.initial_lookback_days || 7;
}
async function postJson(path, body) {
  const res = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Nyssa-Token': TOKEN },
    body: JSON.stringify(body || {})
  });
  return { ok: res.ok, status: res.status, data: await res.json() };
}
async function previewDiff() {
  const out = await postJson('/api/preview', formPayload());
  document.getElementById('diff-output').textContent = out.data.diff || JSON.stringify(out.data, null, 2);
  const msg = out.ok ? 'Dry-run diff generated.' : (out.data.message || 'Preview failed');
  document.getElementById('status-banner').textContent = msg;
}
async function applyConfig() {
  const out = await postJson('/api/apply', formPayload());
  document.getElementById('diff-output').textContent = JSON.stringify(out.data, null, 2);
  document.getElementById('status-banner').textContent = out.ok
    ? 'Applied with backup: ' + (out.data.backup_dir || 'saved')
    : (out.data.message || 'Apply failed');
  if (out.ok) { await loadState(); }
}
async function stopServer() {
  await postJson('/api/stop', {});
  document.getElementById('status-banner').textContent = 'Local Web Console stopped.';
}
loadState();
"""


def render_web_console_html(*, csrf_token: str, version: str) -> str:
    """Return the complete self-contained HTML5 page for the Daily Tasks Local Web Console."""
    safe_ver = html.escape(version)
    script_body = _CONSOLE_JS.replace("__TOKEN__", json.dumps(csrf_token))
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>NyssaAI Daily Tasks Console v{safe_ver}</title>"
        f"<link rel='icon' href=\"{_FAVICON_URI}\">"
        f"<script>{_THEME_INIT_JS}</script>"
        f"<style>{_CONSOLE_CSS}</style></head><body>"
        "<header>"
        f"<div class='brand'>{_NYSSA_MARK_SVG}<span>NyssaAI Daily Tasks Console v{safe_ver}</span>"
        "<span id='overall-pill'></span></div>"
        "<div class='actions'>"
        "<button type='button' onclick='loadState()'>Refresh</button>"
        "<button type='button' onclick='toggleTheme()'>Theme</button>"
        "<button type='button' onclick='stopServer()'>Stop Server</button>"
        "</div></header>"
        "<main>"
        "<div id='status-banner' role='status'></div>"
        "<div class='grid'>"
        "<section class='card'><h2>Three-Scope Boundaries</h2>"
        "<table><thead><tr><th>Scope</th><th>Status</th><th>Path</th></tr></thead>"
        "<tbody id='scope-body'></tbody></table></section>"
        "<section class='card'><h2>Four Setup Gates</h2>"
        "<table><thead><tr><th>Gate</th><th>Status</th></tr></thead>"
        "<tbody id='gates-body'></tbody></table></section>"
        "</div>"
        "<section class='card'><h2>Guided Setup & Vault Layout</h2>"
        "<div class='grid'>"
        "<div>"
        "<label for='vault_root'>Vault Root (absolute path)</label><input id='vault_root' type='text'>"
        "<label for='user_name'>User Name</label><input id='user_name' type='text'>"
        "<label for='user_email'>User Email</label><input id='user_email' type='email'>"
        "<label for='timezone'>IANA Timezone</label><input id='timezone' type='text'>"
        "</div><div>"
        "<label for='projects_root'>Projects Root (vault-relative)</label><input id='projects_root' type='text'>"
        "<label for='daily_plans_relative'>Daily Plans Path</label><input id='daily_plans_relative' type='text'>"
        "<label for='templates_dir'>Templates Directory</label><input id='templates_dir' type='text'>"
        "<label for='disabled_sources'>Disabled Sources (comma-separated)</label>"
        "<input id='disabled_sources' type='text' value='gmail,slack'>"
        "<label for='lookback'>Initial Lookback Days</label><input id='lookback' type='number' value='7'>"
        "</div></div>"
        "<div class='actions' style='margin-top:14px'>"
        "<button type='button' onclick='previewDiff()'>Preview Diff</button>"
        "<button type='button' class='primary' onclick='applyConfig()'>Backup &amp; Apply</button>"
        "</div><pre id='diff-output'>Click Preview Diff to inspect pending changes.</pre>"
        "</section></main>"
        f"<script>{script_body}</script></body></html>"
    )
