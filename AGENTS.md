# Agent Instructions

- Anchor all domain names and boundary contracts to `docs/GLOSSARY.md` (Ubiquitous Language).
- Follow `rules/nyssa-baseline.md` for Three-Scope isolation, `.temp/` hygiene, naming, and peer-plugin routing.
- Verify changes with `uv run python scripts/assemble.py check && uv run python scripts/validate.py && uv run pytest && uv run python evals/report.py check`.
