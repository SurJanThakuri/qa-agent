# Agensi skill package (maintainers)

Files for the free "QA Agent" skill on Agensi. Since 2.0.0 the skill is self-contained: Agensi rejected 1.0.0 because it cloned and ran this repo. It shares ideas with qa-agent but no code, and it is web-only.

```
agensi-skill/
  qa-agent/                 # packaged: becomes the ZIP root
    SKILL.md
    requirements.txt        # playwright, exact version
    references/{setup,steps,exploring,bug-reporting}.md
    scripts/explore.py      # must stay below 20 KB and work without other package files
  LISTING.md                # marketplace form text (not packaged)
  screenshots/, logo.*      # listing images (not packaged)
  build_and_validate.py     # checks + builds dist/qa-agent-agensi.zip (not packaged)
```

Build: `uv run --no-project python agensi-skill/build_and_validate.py` (add `--check` to validate only).

The validator does not start a browser. After changing `explore.py`, also run it against `demo-apps/buggy-shop-web`.
