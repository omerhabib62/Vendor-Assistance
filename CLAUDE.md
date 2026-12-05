# Rules for Claude Code in this repo
- Read docs/SPEC.md first. Build only what it lists.
- The model never calculates. All arithmetic stays in app/engine/compare.py.
- Never add code that sends email.
- Keep `pytest -q` green. Add a test for any engine change.
- Commit messages: plain, no AI attribution or Co-Authored-By lines.
- Commands for the user are in Windows cmd syntax.
