#!/usr/bin/env python3
"""north-group-verify gate. Claude Code runs this from the plugin's hooks.

  verify_gate.py session-start   remember the repo state; say if the check needs approval
  verify_gate.py stop            run the repo's check when Claude finishes with changes
  verify_gate.py pre-tool        the pre-push check for working branches: before `git push` /
                                 `gh pr create` the check must pass;
                                 before `git commit`: the message needs a `Verified:` line
  verify_gate.py approve [dir]   YOU run this in your own terminal to approve the repo's
                                 check command on this machine (Claude can't)
  verify_gate.py approve [dir] --runner '<template>' | --no-runner
                                 YOU set or remove how the approved check is run on this machine,
                                 e.g. on another one; {root} and {check} are filled in shell-quoted

The check command comes from `check:` in VERIFY.md at the repo root. Repos without one are not
gated. Because VERIFY.md comes from the repo (and any branch can change it), the gate only runs a
check command you approved on this machine; approvals live outside the repo in
~/.claude/north-group-verify/trusted.json, keyed by repo, and a changed command needs approving again.
A runner is stored in the same file under "runners"; it never comes from the repo.

VERIFY.md settings (optional, one per line):
  check: <shell command>          the check every change must pass before it is pushed
  stamp: observe | enforce | off  `Verified:` line on commits (default observe: only logged)
  max-stop-retries: <n>           how many times finishing is blocked on a failing check (default 10)

State lives in <git dir>/north-group-verify/ and is never committed. A `skip-once` file there
(created only when the user tells Claude to skip or push anyway) lets the next gated action through.
Any error inside this script allows the action, so a broken gate can't wedge a session.
"""

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

CHECK_TIMEOUT = 840  # seconds; hooks.json allows 900
TAIL_LINES = 60
TAIL_CHARS = 6000
TRUST_FILE = os.path.join(os.path.expanduser("~"), ".claude", "north-group-verify", "trusted.json")

PUSH_RE = re.compile(r"(^|[;&|(\s])git\s+(-[^\s]+\s+)*push\b")
PR_RE = re.compile(r"(^|[;&|(\s])gh\s+pr\s+create\b")
COMMIT_RE = re.compile(r"(^|[;&|(\s])git\s+(-[^\s]+\s+)*commit\b")


def git(root, *args, binary=False, env=None):
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, check=True, env=env)
    return out.stdout if binary else out.stdout.decode("utf-8", "replace").strip()


def repo_root(cwd):
    try:
        return git(cwd, "rev-parse", "--show-toplevel")
    except Exception:
        return None


def state_dir(root):
    d = git(root, "rev-parse", "--absolute-git-dir")
    path = os.path.join(d, "north-group-verify")
    os.makedirs(path, exist_ok=True)
    return path


STATE_FILE = "state-v2.json"


def load_state(root):
    try:
        with open(os.path.join(state_dir(root), STATE_FILE)) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(root, state):
    path = os.path.join(state_dir(root), STATE_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, path)


def log(root, event, **fields):
    try:
        with open(os.path.join(state_dir(root), "log.jsonl"), "a") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, **fields}) + "\n")
    except Exception:
        pass


def fingerprint(root):
    """Hash of the working tree's content (tracked + untracked, minus ignored files).

    Built with `git add -A` into a throwaway index and `git write-tree`, so it doesn't change
    when that same content is committed.
    """
    index = git(root, "rev-parse", "--git-path", "index")
    index = index if os.path.isabs(index) else os.path.join(root, index)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_index = os.path.join(tmp, "index")
        if os.path.exists(index):
            shutil.copyfile(index, tmp_index)
        env = {**os.environ, "GIT_INDEX_FILE": tmp_index}
        git(root, "add", "-A", env=env)
        return git(root, "write-tree", env=env)


# ---------- approval of check commands (outside the repo) ----------

def repo_key(root):
    try:
        url = git(root, "config", "--get", "remote.origin.url")
    except Exception:
        url = ""
    m = re.search(r"github\.com[:/](.+?)(\.git)?/?$", url)
    return m.group(1).lower() if m else os.path.realpath(root)


def command_hash(check):
    return hashlib.sha256(check.encode("utf-8")).hexdigest()


def load_trust():
    try:
        with open(TRUST_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def is_approved(root, check):
    return command_hash(check) in load_trust().get(repo_key(root), [])


def runners_in(trust):
    runners = trust.get("runners")
    return runners if isinstance(runners, dict) else {}


def runner_for(root):
    return runners_in(load_trust()).get(repo_key(root))


def runner_note(runner):
    return (f"The check runs through the user's runner on another machine: {runner}\n"
            "Don't install or run this project's tests on this machine.")


def save_trust(trust):
    os.makedirs(os.path.dirname(TRUST_FILE), exist_ok=True)
    with open(TRUST_FILE + ".tmp", "w") as f:
        json.dump(trust, f, indent=1)
    os.replace(TRUST_FILE + ".tmp", TRUST_FILE)


def approve_hint(root):
    return f'python3 "{os.path.abspath(__file__)}" approve "{root}"'


def approve(argv):
    """Interactive approval. Needs a real terminal, so Claude's tools can't do it."""
    parser = argparse.ArgumentParser(prog="verify_gate.py approve")
    parser.add_argument("dir", nargs="?")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--runner")
    group.add_argument("--no-runner", action="store_true")
    args = parser.parse_args(argv)
    target = args.dir or os.getcwd()
    root = repo_root(target)
    if not root:
        print(f"Not a git repository: {target}")
        return 2
    if os.environ.get("CLAUDECODE"):
        print("Refusing: run this yourself in your own terminal, not through Claude.")
        return 2
    try:
        tty_in = open("/dev/tty", "r")
        tty_out = open("/dev/tty", "w")
    except OSError:
        print("Refusing: no terminal to ask you in. Run this yourself in your own terminal.")
        return 2
    check = None
    if args.runner is not None:
        if "{check}" not in args.runner:
            print("The runner template needs a {check} placeholder.")
            return 2
        question = (f"Runner: {args.runner}\n\nnorth-group-verify will run this on this machine, in place "
                    "of the check, with {root}\nand {check} filled in. Use it? [y/N] ")
    elif args.no_runner:
        question = "\nRemove the runner, so the check runs on this machine again? [y/N] "
    else:
        check = read_config(root)["check"]
        if not check:
            print(f"{root} has no `check:` line in VERIFY.md; nothing to approve.")
            return 0
        question = (f"Check: {check}\n\n"
                    "north-group-verify will run this command automatically on this machine when\n"
                    "Claude finishes or pushes in this repo. Approve it? [y/N] ")
    with tty_in, tty_out:
        tty_out.write(f"\nRepo:  {repo_key(root)}  ({root})\n{question}")
        tty_out.flush()
        answer = tty_in.readline().strip().lower()
    if answer not in ("y", "yes"):
        print("Not approved.")
        return 1
    trust = load_trust()
    key = repo_key(root)
    if args.runner is not None:
        trust["runners"] = {**runners_in(trust), key: args.runner}
        done = "Runner set."
    elif args.no_runner:
        trust["runners"] = runners_in(trust)
        trust["runners"].pop(key, None)
        done = "Runner removed."
    else:
        hashes = trust.setdefault(key, [])
        h = command_hash(check)
        if h not in hashes:
            hashes.append(h)
            trust[key] = hashes[-20:]
        done = "Approved."
    save_trust(trust)
    print(done)
    return 0


# ---------- config and running the check ----------

def read_config(root):
    cfg = {"check": None, "stamp": "observe", "max-stop-retries": 10}
    seen = set()
    path = os.path.join(root, "VERIFY.md")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^\s*(check|stamp|max-stop-retries)\s*:\s*(.+?)\s*$", line)
                if m and m.group(1) not in seen:
                    seen.add(m.group(1))
                    cfg[m.group(1)] = re.sub(r"\s+(#|←).*$", "", m.group(2)).strip().strip("`")
    try:
        cfg["max-stop-retries"] = int(cfg["max-stop-retries"])
    except ValueError:
        cfg["max-stop-retries"] = 10
    cfg["stamp"] = str(cfg["stamp"]).lower()
    return cfg


def run_check(root, check, runner=None, timeout=CHECK_TIMEOUT):
    """Returns (ok, tail, seconds, unreachable)."""
    unreachable = False
    command = check
    if runner:
        values = {"root": root, "check": check}
        command = re.sub(r"\{(root|check)\}", lambda m: shlex.quote(values[m.group(1)]), runner)
    started = time.time()
    try:
        out = subprocess.run(command, shell=True, cwd=root, capture_output=True, timeout=timeout,
                             executable="/bin/bash")
        ok = out.returncode == 0
        unreachable = bool(runner) and out.returncode == 255  # ssh's own "couldn't connect" code
        text = (out.stdout + out.stderr).decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        ok = False
        text = ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace")
        text += f"\n[north-group-verify] verification exceeded the {CHECK_TIMEOUT}s budget and was stopped"
    lines = text.rstrip().splitlines()[-TAIL_LINES:]
    tail = "\n".join(lines)[-TAIL_CHARS:]
    return ok, tail, round(time.time() - started, 1), unreachable


def checked(root, state, check, fp, trigger, stop_session=None):
    """Run the check unless this exact content already passed or failed. Returns (ok, tail, unreachable)."""
    if fp in state.get("passed", []):
        return True, "", False
    failed = state.get("failed") or {}
    runner = runner_for(root)
    if failed.get("fp") == fp and failed.get("check") == check and failed.get("runner") == runner:
        return False, failed.get("tail", ""), False
    # Allow one retry for generated files that settle after the first run.
    deadline = time.monotonic() + CHECK_TIMEOUT
    for attempt in range(2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False, "No time left to retest changed files. Retry verification.", False
        ok, tail, secs, unreachable = run_check(root, check, runner, timeout=remaining)
        if unreachable:
            log(root, "runner-unreachable", trigger=trigger, seconds=secs)
            return False, tail, True
        after = fingerprint(root)
        if after == fp:
            break
        log(root, "check-input-changed", trigger=trigger, seconds=secs)
        if not ok or attempt or read_config(root)["check"] != check:
            if stop_session is not None:
                state.setdefault("unstable_stops", {})[stop_session] = [after, check, runner]
            return False, ("Files changed during verification. No result was cached. "
                           "Let edits finish and retry.\n" + tail), False
        fp = after
    if ok:
        state["passed"] = list(dict.fromkeys([fp] + state.get("passed", [])))[:6]
        state.pop("failed", None)
    else:
        state["failed"] = {"fp": fp, "check": check, "runner": runner, "tail": tail}
    log(root, "check-pass" if ok else "check-fail", trigger=trigger, seconds=secs,
        **({"runner": True} if runner else {}))
    return ok, tail, False


def user_skip(root, trigger):
    """The user told Claude to skip the gate once: Claude touched skip-once. Consume it."""
    path = os.path.join(state_dir(root), "skip-once")
    if os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass
        log(root, "skipped-by-user", trigger=trigger)
        return True
    return False


def emit(obj):
    print(json.dumps(obj))
    sys.exit(0)


def unapproved_message(root, check):
    return (
        "north-group-verify: this repo's check command isn't approved on this machine yet, so it "
        f"hasn't been run.\n  check: {check}\nIf that command looks right, approve it once by "
        f"running this yourself in a terminal:\n  {approve_hint(root)}"
    )


# ---------- hooks ----------

def session_start(data):
    root = repo_root(data.get("cwd") or os.getcwd())
    if not root:
        return
    state = load_state(root)
    sid = data.get("session_id", "unknown")
    baselines = state.setdefault("baseline", {})
    if sid not in baselines:
        baselines[sid] = fingerprint(root)
        state.setdefault("dirty_at_start", {})[sid] = bool(git(root, "status", "--porcelain"))
        for key in ("baseline", "dirty_at_start", "attempts", "unstable_stops"):
            d = state.get(key, {})
            for k in list(d)[:-50]:
                d.pop(k)
        save_state(root, state)
    check = read_config(root)["check"]
    if not check:
        return
    notes = []
    if not is_approved(root, check):
        notes.append(unapproved_message(root, check))
    runner = runner_for(root)
    if runner:
        notes.append(f"north-group-verify: the check runs through your runner: {runner}")
    if notes:
        out = {"systemMessage": "\n".join(notes)}
        if runner:
            out["hookSpecificOutput"] = {"hookEventName": "SessionStart",
                                         "additionalContext": f"north-group-verify: {runner_note(runner)}"}
        emit(out)


def stop(data):
    root = repo_root(data.get("cwd") or os.getcwd())
    if not root:
        return
    cfg = read_config(root)
    if not cfg["check"]:
        return
    sid = data.get("session_id", "unknown")
    state = load_state(root)
    fp = fingerprint(root)
    if fp in state.get("passed", []) or fp == state.get("baseline", {}).get(sid):
        return  # nothing new since the last pass, or since this session began
    if not is_approved(root, cfg["check"]):
        return  # never run an unapproved command; session-start and push say how to approve
    if user_skip(root, "stop"):
        return
    attempts = state.setdefault("attempts", {})
    limit = cfg["max-stop-retries"]
    preexisting = state.get("dirty_at_start", {}).get(sid, False)
    if preexisting:
        # The folder already had uncommitted changes when the session began, so the failure may
        # not be this session's. Say so once instead of looping on someone else's edits.
        limit = 1
    if attempts.get(sid, 0) > limit and (state.get("failed") or {}).get("fp") == fp:
        return  # already reported this exact failure; don't rerun it on every later turn
    unstable = state.setdefault("unstable_stops", {})
    previous = unstable.pop(sid, None)
    if previous and attempts.get(sid, 0) > limit and previous == [fp, cfg["check"], runner_for(root)]:
        return
    ok, tail, unreachable = checked(root, state, cfg["check"], fp, "stop", stop_session=sid)
    if unreachable:
        emit({"systemMessage": (
            "north-group-verify: the runner could not reach its machine, so the check hasn't run. "
            f"`git push` and `gh pr create` stay blocked until it passes.\n{tail}"
        )})
    if ok:
        attempts[sid] = 0
        save_state(root, state)
        return
    runner = runner_for(root)
    n = attempts.get(sid, 0) + 1
    attempts[sid] = n
    save_state(root, state)
    if sid in unstable:
        message = f"north-group-verify: {tail}\nCheck for generated files or concurrent edits."
        if n <= limit:
            emit({"decision": "block", "reason": message})
        emit({"systemMessage": message + " Finishing is allowed. Push and PR checks remain active."})
    if n <= limit:
        emit({
            "decision": "block",
            "reason": (
                f"north-group-verify: the repo's check failed (attempt {n} of {limit}).\n"
                f"Command: {cfg['check']}\n"
                + (f"{runner_note(runner)}\n" if runner else "")
                + f"\n{tail}\n\n"
                "Fix the cause and finish again. Do not skip, disable or loosen tests, add sleeps, "
                "or rerun until it passes; if a test is genuinely wrong, fix the test and say why."
                + ("\n\nThis folder already had uncommitted changes when the session started. If the failure "
                   "is only in changes you didn't make, leave them alone, tell the user which files fail, "
                   "and finish." if preexisting else "")
            ),
        })
    emit({"systemMessage": (
        f"north-group-verify: the check is still failing after {limit} attempts. "
        "Finishing is allowed, but `git push` and `gh pr create` stay blocked until it passes."
        if not preexisting else
        "north-group-verify: the check still fails, possibly from changes that were already in this folder. "
        "`git push` and `gh pr create` stay blocked until it passes."
    )})


def commit_message_text(command, root, cwd):
    """The commit message as far as it can be known before the commit runs, or None if it's reused."""
    text = command
    try:
        parts = shlex.split(command)
    except ValueError:
        return text
    for i, p in enumerate(parts):
        f = None
        if p in ("-F", "--file") and i + 1 < len(parts):
            f = parts[i + 1]
        elif p.startswith("--file="):
            f = p.split("=", 1)[1]
        if f and f != "-":
            try:
                with open(os.path.join(cwd or root, f), encoding="utf-8") as fh:
                    text += "\n" + fh.read()
            except OSError:
                pass
        ref = None
        if p in ("-C", "-c", "--reuse-message", "--reedit-message") and i + 1 < len(parts):
            ref = parts[i + 1]
        elif p.startswith(("--reuse-message=", "--reedit-message=")):
            ref = p.split("=", 1)[1]
        if ref:
            try:
                text += "\n" + git(root, "log", "-1", "--format=%B", ref)
            except Exception:
                return None
    if "--amend" in parts and "--no-edit" in parts:
        try:
            text += "\n" + git(root, "log", "-1", "--format=%B")
        except Exception:
            return None
    return text


def deny(reason):
    emit({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }})


def pre_tool(data):
    if data.get("tool_name") != "Bash":
        return
    command = (data.get("tool_input") or {}).get("command") or ""
    cwd = data.get("cwd") or os.getcwd()
    root = repo_root(cwd)
    if not root:
        return
    cfg = read_config(root)

    if COMMIT_RE.search(command) and cfg["stamp"] in ("observe", "enforce"):
        message = commit_message_text(command, root, cwd)
        if message is not None and not re.search(r"^\s*Verified:", message, re.M) and "Verified:" not in message:
            log(root, "stamp-missing", mode=cfg["stamp"], command=command[:300])
            if cfg["stamp"] == "enforce":
                deny(
                    "north-group-verify: every commit message needs a `Verified:` line saying how this change "
                    "was checked, e.g.\n  Verified: npm run lint && npm run typecheck ✓; test:auth ✓; "
                    "browser: /bookmarks desktop+phone ✓\nUse `Verified: none (<reason>)` for changes that need no check."
                )

    if PUSH_RE.search(command) or PR_RE.search(command):
        if not cfg["check"]:
            return
        state = load_state(root)
        fp = fingerprint(root)
        if fp in state.get("passed", []):
            return
        if user_skip(root, "push"):
            return
        if not is_approved(root, cfg["check"]):
            deny(unapproved_message(root, cfg["check"]) +
                 "\nTell the user this; don't approve it yourself. Push once it's approved and passing, "
                 "or if the user says to push anyway.")
        ok, tail, unreachable = checked(root, state, cfg["check"], fp, "push")
        save_state(root, state)
        runner = runner_for(root)
        if unreachable:
            deny(
                "north-group-verify: push/PR blocked, the runner could not reach its machine, so the check "
                f"hasn't run.\n{runner_note(runner)}\n\n{tail}\n\n"
                "Tell the user; retry once that machine is reachable."
            )
        if not ok:
            deny(
                f"north-group-verify: push/PR blocked, the repo's check fails.\nCommand: {cfg['check']}\n"
                + (f"{runner_note(runner)}\n" if runner else "")
                + f"\n{tail}\n\nFix it, run the verify skill again, then retry."
            )


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "approve":
        sys.exit(approve(sys.argv[2:]))
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    try:
        {"session-start": session_start, "stop": stop, "pre-tool": pre_tool}[mode](data)
    except SystemExit:
        raise
    except Exception as e:  # never wedge a session on a gate bug
        print(json.dumps({"systemMessage": f"north-group-verify gate error (allowed): {e}"}))
    sys.exit(0)


if __name__ == "__main__":
    main()
