---
description: Switch on north-group-verify in this repo — a short VERIFY.md (check command + don't-run list) and the plugin in .claude/settings.json
---

Switch on north-group-verify for the repository in the current directory. Keep it small: the verify skill works out the rest as it goes and records it in VERIFY.md.

1. **Pick the `check:` command**: it is the pre-push check for working branches, so it covers everything the repo's CI would check, runs on a fresh clone after install, and needs no secrets, databases or network services. Include the build step (e.g. `npm run build`) if the repo has one, plus lint, typecheck and the tests that cover the code (unit tests; leave out slow or live-service suites and say so). Read `.github/workflows` and make sure `check:` covers what the build, lint, typecheck and test jobs run. Run it once and time it: the hook stops it after 840 seconds and runs it on Claude's finish as well as before push, so it has to finish well inside that (if it doesn't, tell the user). If part of it fails on untouched code, don't quietly drop it: tell the user which part fails and why, and let them decide whether to fix it first or leave it out for now (and if left out, note it under "How to test this project" so it gets added back).

2. **Check the CI triggers** against the policy: build, lint, typecheck and test jobs run only on pull requests into `main`, not on push to `main`, not on PRs into `dev` or other working branches, and not behind path filters that skip PRs into `main`. Deploy, Claude review and other non-test workflows are out of scope. The shared Main CI (`North-Group-AI/.github`, `main-ci.yml`) is a test workflow and is covered by the policy, not an exception: it has no triggers of its own, so check the `on:` block of the repo workflow that calls it. Look at the `on:` block of each workflow in `.github/workflows`, and at any reusable workflows it calls to see what they run. If any build/lint/typecheck/test workflow runs anywhere else, tell the user which workflows and triggers, and offer to change them to `pull_request` with `branches: [main]` only. Offer only: make no workflow change unless the user says yes, because workflow changes need their OK.

3. **Find what must not run to verify**: scripts that call a live model (evals, anything using OpenRouter/Anthropic/OpenAI keys), paid or metered APIs, real messages (Slack, email, SMS), deploys, production or hosted shared services. Look at package.json / Makefile / pyproject scripts, `scripts/`, `.env.example` and workflows.

4. **Write `VERIFY.md`** at the repo root:

   ```
   check: <command: build + lint + typecheck + tests>

   ## Don't run to verify
   Don't run these unless the issue you're working on approves them (its Approvals section) or the user says so:
   - <paid / live-model scripts>
   Never: <deploys, production, hosted shared services>

   ## How to test this project
   - <anything you already know that would save the next session time; can be empty>
   ```

   Never put secrets in it (passwords, tokens, keys, real account emails); say where a login comes from instead.

5. **Switch the plugin on** for everyone who works in the repo by merging this into `.claude/settings.json` (keep what's there):

   ```json
   {
     "extraKnownMarketplaces": {
       "north-group": { "source": { "source": "github", "repo": "North-Group-AI/claude-plugins-public" } }
     },
     "enabledPlugins": { "north-group-verify@north-group": true }
   }
   ```

6. **One line in CLAUDE.md (or AGENTS.md)**: "Before committing or opening a PR, verify the change with the north-group-verify `verify` skill, record how to test this project in VERIFY.md, and end the commit message with a `Verified:` line."

7. **Approval.** Tell the user the hook won't run the check until they approve it once on their machine, by running this themselves in a terminal (never run it for them):
   `python3 <plugin dir>/scripts/verify_gate.py approve <repo path>`
   The gate prints the exact command the first time a session starts in the repo.

   **Run the check on another machine:** if this one shouldn't run the project's tests, the user can also set a runner, again by running it themselves:
   `python3 <plugin dir>/scripts/verify_gate.py approve <repo path> --runner 'ssh box "$(printf "cd %q && bash -lc %q" {root} {check})"'`
   `{root}` and `{check}` are filled in shell-quoted, so don't put quotes directly around them. The runner must sync the remote copy before running.

8. Show the user the result. Commit on a new branch with a `Verified:` line and open a PR only if the user asked for that.
