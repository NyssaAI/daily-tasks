---
{
  "product": "NyssaAI Daily Tasks",
  "tokens": {
    "colors": {
      "canvasDefaultLight": "#ffffff",
      "canvasSubtleLight": "#f4f4f5",
      "fgDefaultLight": "#18181b",
      "fgMutedLight": "#52525b",
      "borderDefaultLight": "#d4d4d8",
      "canvasDefaultDark": "#09090b",
      "canvasSubtleDark": "#18181b",
      "fgDefaultDark": "#fafafa",
      "fgMutedDark": "#a1a1aa",
      "borderDefaultDark": "#27272a",
      "accentEmphasis": "#cc0000",
      "accentEmphasisHoverLight": "#a30000",
      "accentEmphasisHoverDark": "#e60000",
      "statusHealthy": "#16a34a",
      "statusWarning": "#ea580c",
      "statusError": "#cc0000"
    },
    "typography": {
      "body": "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif",
      "mono": "JetBrains Mono, Cascadia Mono, SF Mono, Consolas, monospace"
    },
    "radii": {
      "card": "8px",
      "control": "4px",
      "pill": "9999px"
    }
  }
}
---

# NyssaAI Daily Tasks Setup & Doctor Design System

## 1. Dual-Mode Architecture & Brand Alignment

`daily-tasks` provides Dual-Mode Setup & Doctor while preserving the MCP-only agent boundary:

1. **Agent Chat Mode (Default on Linux, available everywhere)**: `daily_tasks_setup_status` returns structured JSON plus `chat_summary_markdown` containing four GFM Markdown tables (Three-Scope & Vault Layout, Four Setup Gates, Vault Role Paths, and Email & Chat Connectors) alongside `ui_mode`, `scope_checks`, and `folder_case_warnings`.
2. **Local Web Console (`daily_tasks_web_config` / `daily-tasks-mcp web`)**: Binds strictly to loopback `127.0.0.1:0` (or an explicit loopback port) and renders Primer Zinc + Nyssa Red (`#cc0000`) with the geometric `nyssa-mark.svg` emblem and flash-free light/dark toggle (`localStorage.getItem('theme')` with `prefers-color-scheme: dark` fallback).
3. **Loopback CSRF Protection**: Every server instance generates a fresh `secrets.token_urlsafe(24)` session token and requires `X-Nyssa-Token` on every `POST /api/*` request, returning `403 Forbidden` on missing or mismatched tokens with zero `Access-Control-Allow-Origin` headers.
4. **Dry-Run Diff & Rollback Backups**: `POST /api/preview` computes a unified diff without mutating disk. `POST /api/apply` snapshots existing `config.json`, `shared/vaults.json`, and `config-manifest.json` into `<runtime_root>/backups/<timestamp>/` before writing Schema Version 2 configuration and shared vault registry entries in lockstep.
5. **Zero External Runtime Dependencies**: Rendered as self-contained HTML5, CSS custom properties, and vanilla ES2022 JavaScript served by Python 3.12+ `http.server`.

## 2. Three-Scope & Vault Hygiene Visualization

- **Global Scope (`~/.nyssa-ai/`)**: Displays `~/.nyssa-ai/daily-tasks/config.json` and `~/.nyssa-ai/shared/vaults.json`.
- **Project Scope (`<repo_root>/.nyssa-ai/`)**: Displays optional repo-scoped overrides (`config.json`, `vaults.json`).
- **Vault Scope (`vault_root`)**: Pure user content with zero `.nyssa-ai/` files (`VAULT-NYSSA-POLLUTION` error if found) and non-blocking `VAULT-FOLDER-CASE` warnings for non-kebab folders.
- **Global Runtime (`<runtime_root>`)**: Isolates operational state and rollback backups (`<runtime_root>/backups/`) strictly outside `vault_root` and `repo_root`.
