# Agensi skill package (maintainers)

Agensi-specific files for publishing qa-agent as a free skill. The qa-agent repo stays the source of truth. This folder holds only the instructions that teach an agent to use its CLI.

```
agensi-skill/
  qa-agent/                    # packaged: becomes the ZIP root
    SKILL.md
    references/{setup,web-testing,android-testing,bug-reporting,troubleshooting}.md
    scripts/environment-check.js
  LISTING.md                   # marketplace form text (not packaged)
  build_and_validate.py        # checks + builds dist/qa-agent-agensi.zip (not packaged)
```

Build: `uv run --no-project python agensi-skill/build_and_validate.py` (or add `--check` to validate without building). It checks structure, frontmatter, links, secrets, script safety and ZIP integrity. With the backend installed, it also checks every `qa` command and flag in the docs against the real CLI help.

Publishing steps: `dist/AGENSI_PUBLISH_CHECKLIST.md`.
