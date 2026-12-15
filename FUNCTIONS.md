# Functions

## plugins/north-group-verify/scripts

### `verify_gate.py session-start | stop | pre-tool` (reads hook JSON on stdin) / `verify_gate.py approve [repo] [--runner TEMPLATE | --no-runner]`
- Location: `plugins/north-group-verify/scripts/verify_gate.py`
- Does: Claude Code hook entry point. `session-start` records the repo state, says when the check needs approval, and tells the user and Claude when a runner is set; `stop` runs the repo's approved check when there are new changes and blocks finishing while it fails (up to the retry limit; if the runner exits 255 it only warns); `pre-tool` blocks `git push` / `gh pr create` while the check fails, isn't approved or the runner can't reach its machine (not cached) and logs or blocks `git commit` without a `Verified:` line. `approve` asks the user in their terminal to approve the repo's check command on this machine, or with `--runner` / `--no-runner` to set or remove the command that runs the check in its place.
- Used in:
  - `plugins/north-group-verify/hooks/hooks.json`
