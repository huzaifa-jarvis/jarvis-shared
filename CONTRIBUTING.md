# Contributing

- Open an issue or pull request. Small, single-purpose changes are easiest to review.
- Every change that alters behaviour needs a test in `tests/` (fake tmux, no real sessions). Run `pytest tests`.
- Keep it plain: standard-library Python, plain files, no secrets, no personal data, no real client names.
- Record the reason for a design choice in the pull request text or in `WHY.md` (what changed, why, how to undo).
- Swapping in a newer model or tool: put the model name and the CLI in an environment variable or role file, never in code.
- By contributing you agree your work is released under the MIT licence in LICENSE.
