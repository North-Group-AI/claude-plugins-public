# North Group Claude Code plugins

Verify 0.4.2 runs project checks before a push. This public edition requires local approval of the check command and asks again if it changes. Only approve commands in trusted repositories. Review the scripts they invoke, too.

## Install in Claude Code

```text
/plugin marketplace add North-Group-AI/claude-plugins-public
/plugin install north-group-verify@north-group
```

Run `/reload-plugins`, then `/north-group-verify:verify-setup` in your project. Review the proposed check and follow the terminal approval instructions below.

## Changes in 0.4.2

The hook checks whether files changed while tests ran. It allows one retry within the original time limit and refuses to cache unstable results. Repeated edits stop triggering automatic retries after the configured limit. Pushes still require a stable result. Older cached passes are ignored.

## north-group-verify

Claude proves each change works on your machine before it commits, pushes or opens a pull request.

1. You ask Claude for a change.
2. Claude works out how to test the project (from `VERIFY.md` and the repo itself), runs the tests that cover what it changed, and uses what it touched: websites at desktop **and** phone width, mobile apps on a phone, desktop apps in a window; APIs, MCP tools, jobs and dbt models are called or built for real. Nothing that costs money unless you approved it.
3. If something fails, Claude fixes it and goes again.
4. Claude records how to test the project in `VERIFY.md` when it learns something new, so each repo's guide builds itself.
5. Every commit ends with a `Verified:` line saying what was run and seen.
6. The hook runs the repo's `check:` command when Claude finishes and before `git push` / `gh pr create`, and blocks while it fails. This is the pre-push check for working branches.

The example workflow keeps hosted checks on pull requests into `main`.

### Continuous integration policy

- Hosted build, lint, typecheck and test jobs run only on pull requests into `main`. They don't run on push to `main`, on pull requests into `dev` or other working branches, or behind path filters that skip pull requests into `main`. Deploy, Claude review and other non-test workflows are separate and untouched.
- Before every push to `dev` or any working branch, everything the hosted workflow would check is verified locally through VERIFY.md's `check:` line, which the plugin runs as a push gate. The `check:` line includes the build step (e.g. `npm run build`) where the repo has one, as well as lint, typecheck and the tests that cover the code.
- Nothing gets merged without being checked first: locally before pushes to working branches, by continuous integration before merging into `main`.

`/north-group-verify:verify-setup` writes the `check:` line to cover the hosted checks, reads `.github/workflows`, and offers (never silently) to change build/lint/typecheck/test triggers to `pull_request` into `main` only.

### Switch it on in a repo

Run `/north-group-verify:verify-setup` in the repo, or by hand:

1. Add a short `VERIFY.md` at the repo root (see below).
2. Add to `.claude/settings.json`:
   ```json
   {
     "extraKnownMarketplaces": {
       "north-group": { "source": { "source": "github", "repo": "North-Group-AI/claude-plugins-public" } }
     },
     "enabledPlugins": { "north-group-verify@north-group": true }
   }
   ```
3. Add one line to CLAUDE.md / AGENTS.md pointing at it.

### VERIFY.md

You only own two parts; Claude writes and maintains the rest.

```
check: npm run lint && npm run typecheck

## Don't run to verify
Don't run these unless the user explicitly approves them:
- npm run eval:*   (live model)
Never: deploys, production

## How to test this project
- (Claude adds what it learns here)
```

- `check:` is the only line the hook runs. It is the pre-push check for working branches: build (if the repo has one), lint, typecheck and the tests that cover the code. Keep it runnable on a fresh clone without secrets.
- No secrets in VERIFY.md: it's committed. Say where a login comes from (env var names, seed script), never the value.
- `stamp: observe | enforce | off` (optional, default observe) for the `Verified:` line; `max-stop-retries:` (default 10).

### Approving the check on your machine

`VERIFY.md` comes from the repo, and any branch can change it, so the gate only runs a `check:` command you've approved on your machine. The first time you open a repo (and whenever its `check:` changes), Claude Code shows a message with the command to run **yourself in a terminal**:

```
python3 ~/.claude/plugins/…/north-group-verify/scripts/verify_gate.py approve /path/to/repo
```

It shows the command and asks y/N. Approvals are stored in `~/.claude/north-group-verify/trusted.json`, outside every repo. Until then, nothing runs automatically and `git push` / `gh pr create` are blocked in that repo (say "push anyway" to get one through). Claude can't approve for you: the approve step needs your terminal and refuses to run inside Claude Code.

Repos with no `VERIFY.md` are not gated.

### Run the check on another machine

If this machine shouldn't install or run project tests, set a runner. Like approval, you do it **yourself in a terminal**, per repo:

```
python3 …/verify_gate.py approve /path/to/repo --runner 'ssh runner.example.org "$(printf "cd %q && bash -lc %q" {root} {check})"'
```

The gate then runs that command instead of the check, with `{root}` (the repo folder) and `{check}` (the approved command) filled in shell-quoted. Its exit code decides pass or fail; 255 (ssh couldn't connect) means the check didn't run, so the push is blocked and the next try runs it again. ssh also passes on a remote exit code of 255, so a runner should turn a check that exits 255 into another failure code (for example `bash -c {check}; rc=$?; [ $rc = 255 ] && rc=1; exit $rc` on the remote side); otherwise a real failure reads as "couldn't connect". `approve /path/to/repo --no-runner` goes back to running locally.

- Don't put quotes of your own directly around `{root}` or `{check}`. `ssh runner.example.org 'cd {root} && bash -lc {check}'` looks right but breaks: the quotes cancel out and part of the check runs on this machine. The `printf %q` above re-quotes the values for the other machine's shell.
- The runner must make sure the remote copy is current (sync it) before running, or you are checking old code. For anything longer than one line, point it at your own script: `--runner '~/bin/verify-remote.sh {root} {check}'`.
- The check still has to be approved. The runner is stored in `trusted.json`, never read from the repo.

### What's where

| Path | What |
|---|---|
| `plugins/north-group-verify/skills/verify/SKILL.md` | the verify skill |
| `plugins/north-group-verify/skills/verify/playbooks/` | how to verify web, mobile, MCP, data layer, dbt |
| `plugins/north-group-verify/hooks/hooks.json` | when the gate runs |
| `plugins/north-group-verify/scripts/verify_gate.py` | the gate (Python 3, stdlib only) |
| `plugins/north-group-verify/commands/verify-setup.md` | `/north-group-verify:verify-setup` |
| `plugins/north-group-verify/tests/test_gate.sh` | gate tests: `bash plugins/north-group-verify/tests/test_gate.sh` |

**You come first.** What you explicitly request in chat overrides VERIFY.md and the skill. To get past the gate when you say "push anyway", Claude creates a one-time `skip-once` file; it's used up by the next push/pull request/finish and logged.

Gate state and a log of passes, failures and missing stamps live in `.git/north-group-verify/` in each clone (never committed).
