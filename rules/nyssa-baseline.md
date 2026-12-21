---
trigger: always_on
description: Universal NyssaAI Three-Scope storage, kebab-case naming, .temp/ scratch, Ubiquitous Language, writing hygiene, and peer-plugin routing baseline.
---

# NyssaAI Baseline Foundation

> [!IMPORTANT] Scope Directive
> Universal baseline invariants for any installed NyssaAI plugin (`agent-skills`, `daily-tasks`, `product-factory`, `plugin-builder`), identical standalone or combined.

## File Operations & Naming

- **Do** follow user instructions and local schemes first without inventing top-level folders; use lowercase `kebab-case` (`YYYY.MM.DD-<slug>` true creation dates on time-bound folders/deliverables, never invented/import dates), UTF-8 no-BOM, and LF.
- **Do Not** overwrite before checking collisions, remove sources before verifying links, or delete retained items without authorization (archive instead); delegate moves/link-repair to `manage-file-operations` when installed.

## Temporary Scratch (.temp/)

- **Do** isolate disposable work in `repo_root/.temp/` (`.temp/dist/`, `.temp/tests/`, `.temp/codegraph/`, `.temp/evals/`) or `vault_root/.temp/`, and global backups in `~/.nyssa-ai/<plugin>/runtime/`; never write scratch in tracked folders, `artifacts/`, `.agents/`, `.hermes/`, or read-only `plugin_root`.

## Three-Scope Configuration & Vault Basics

- **Do** layer `.nyssa-ai/<plugin>/config.json` from **Global** (`~/.nyssa-ai/<plugin>/config.json`, `user_home`) to **Project** (`repo_root/.nyssa-ai/<plugin>/config.json`) with read-only task overrides; keep `runtime/` in Global unless overridden via `--runtime-root`, `NYSSA_RUNTIME_ROOT`, persona dirs (`SOUL.md`+`IDENTITY.md`), or `runtimeRoot`.
- **Do** keep telemetry opt-in (`telemetry.enabled: false` default; zero `usage/` files when false) and treat **Vault** (`vault_root`, spanning-tree `para`/`standard`/`custom` schema in `~/.nyssa-ai/shared/vaults.json`) as pure content (zero `.nyssa-ai/`), aligned with `daily-tasks` (`RecordKind` via `state`, never `task-state`) and `manage-vault` when installed.

## Ubiquitous Language, Writing Hygiene & Peer Routing

- **Do** anchor terms to `docs/GLOSSARY.md` (or vault glossary) and write human prose thesis-first without em-dashes (`write-like-me` when installed).
- **Do** delegate to installed NyssaAI peers (`agent-skills`, `daily-tasks`, `product-factory` `factory-*` stations, `plugin-builder`) and fall back cleanly when standalone.
