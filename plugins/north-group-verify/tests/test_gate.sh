#!/usr/bin/env bash
# Exercises verify_gate.py against a throwaway git repo. Run: bash tests/test_gate.sh
set -uo pipefail
GATE="$(cd "$(dirname "$0")/.." && pwd)/scripts/verify_gate.py"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export HOME="$T/home"; mkdir -p "$HOME"          # approvals go to a throwaway ~/.claude
R="$T/repo"; mkdir -p "$R"; cd "$R" && git init -q && git config user.email t@t && git config user.name t
printf 'check: test ! -f broken && echo ran >> %s/runs\nmax-stop-retries: 2\n' "$T" > VERIFY.md
git add . && git commit -qm init

pass=0 fail=0
run() { printf '%s' "$2" | python3 "$GATE" "$1"; }
ok_() { pass=$((pass+1)); echo "ok   $1"; }
bad() { fail=$((fail+1)); echo "FAIL $1"; [ -n "${2:-}" ] && echo "     got: $2"; }
expect() { # name, output, regex (empty = expect no output)
  if { [ -z "$3" ] && [ -z "$2" ]; } || { [ -n "$3" ] && grep -qE "$3" <<<"$2"; }; then ok_ "$1"; else bad "$1" "$2"; fi
}
runs() { [ -f "$T/runs" ] && wc -l < "$T/runs" | tr -d ' ' || echo 0; }
J() { printf '{"session_id":"%s","cwd":"%s"%s}' "${SID:-s1}" "${CWD:-$R}" "${1:-}"; }
BASH_IN() { J ",\"tool_name\":\"Bash\",\"tool_input\":{\"command\":$(python3 -c 'import json,sys;print(json.dumps(sys.argv[1]))' "$1")}"; }
trust() { python3 - "$R" "$(sed -n 's/^check: //p' VERIFY.md | head -1)" <<'PY'
import hashlib, json, os, sys
root, check = sys.argv[1], sys.argv[2]
p = os.path.expanduser("~/.claude/north-group-verify/trusted.json"); os.makedirs(os.path.dirname(p), exist_ok=True)
t = json.load(open(p)) if os.path.exists(p) else {}
t.setdefault(os.path.realpath(root), []).append(hashlib.sha256(check.encode()).hexdigest())
json.dump(t, open(p, "w"))
PY
}

# --- approval: a check command from the repo never runs until approved on this machine ---
expect "unapproved: session start says how to approve" "$(run session-start "$(J)")" 'approve'
echo hi > a.txt
expect "unapproved: stop runs nothing"      "$(run stop "$(J)")" ""
[ "$(runs)" = 0 ] && ok_ "unapproved: check was not executed" || bad "unapproved: check was not executed"
expect "unapproved: push denied with hint"  "$(run pre-tool "$(BASH_IN 'git push')")" 'deny.*approve'
expect "approve refuses inside Claude Code" "$(CLAUDECODE=1 python3 "$GATE" approve "$R" </dev/null)" 'yourself'
trust
expect "approved: session start is silent"  "$(SID=s0 run session-start "$(SID=s0 J)")" ""

# --- normal flow ---
expect "stop with passing change allows"    "$(run stop "$(J)")" ""
before=$(runs); expect "stop again, nothing new, skips" "$(run stop "$(J)")" ""
git add a.txt && git commit -qm "a"
expect "commit of passed content: push allowed" "$(run pre-tool "$(BASH_IN 'git push')")" ""
[ "$(runs)" = "$before" ] && ok_ "commit doesn't force a rerun" || bad "commit doesn't force a rerun" "runs $before -> $(runs)"
touch broken
expect "failing check blocks stop (1)"      "$(run stop "$(J)")" '"decision": "block".*attempt 1 of 2'
before=$(runs)
expect "failing check blocks stop (2)"      "$(run stop "$(J)")" 'attempt 2 of 2'
[ "$(runs)" = "$before" ] && ok_ "unchanged failure isn't rerun" || bad "unchanged failure isn't rerun"
expect "after the limit, stop is allowed"   "$(run stop "$(J)")" 'still failing after 2'
expect "then later stops are quiet"         "$(run stop "$(J)")" ""
[ "$(runs)" = "$before" ] && ok_ "no reruns after the limit" || bad "no reruns after the limit"
expect "push blocked while failing"         "$(run pre-tool "$(BASH_IN 'git push origin HEAD')")" '"permissionDecision": "deny"'
expect "gh pr create blocked while failing" "$(run pre-tool "$(BASH_IN 'cd x && gh pr create --fill')")" 'deny'
expect "unrelated command allowed"          "$(run pre-tool "$(BASH_IN 'git status')")" ""
expect "other tools ignored"                "$(run pre-tool "$(J ',"tool_name":"Read","tool_input":{}')")" ""
rm broken
expect "push allowed once check passes"     "$(run pre-tool "$(BASH_IN 'git push')")" ""

# --- a changed check command needs approving again ---
sed -i 's/^check: /check: true; /' VERIFY.md; echo x > c.txt
expect "changed check: push denied"         "$(run pre-tool "$(BASH_IN 'git push')")" 'approve'
trust; rm c.txt; git checkout -q VERIFY.md

# --- Verified: stamps ---
expect "commit without stamp: observe only" "$(run pre-tool "$(BASH_IN 'git commit -m "fix"')")" ""
grep -q stamp-missing "$(git rev-parse --absolute-git-dir)/north-group-verify/log.jsonl" && ok_ "missing stamp is logged" || bad "missing stamp is logged"
printf 'stamp: enforce\n' >> VERIFY.md
expect "enforce: commit without stamp denied" "$(run pre-tool "$(BASH_IN 'git commit -m "fix"')")" 'Verified:'
expect "enforce: commit with stamp allowed"   "$(run pre-tool "$(BASH_IN $'git commit -m "fix\n\nVerified: check ✓"')")" ""
mkdir -p sub && printf 'x\n\nVerified: none (docs only)\n' > sub/msg.txt
expect "enforce: -F is relative to cwd"       "$(CWD=$R/sub run pre-tool "$(CWD=$R/sub BASH_IN 'git commit -F msg.txt')")" ""
git commit -qm $'stamped\n\nVerified: check ✓' --allow-empty
expect "enforce: --amend --no-edit keeps stamp" "$(run pre-tool "$(BASH_IN 'git commit --amend --no-edit')")" ""
expect "enforce: -C reuses a stamped message"   "$(run pre-tool "$(BASH_IN 'git commit -C HEAD')")" ""
git checkout -q VERIFY.md; rm -rf sub

# --- the user said "push anyway": one skip, logged, then the gate is back ---
touch broken; GD="$(git rev-parse --absolute-git-dir)/north-group-verify"
touch "$GD/skip-once"
expect "skip-once lets one push through"    "$(run pre-tool "$(BASH_IN 'git push')")" ""
expect "skip-once is used up"               "$(run pre-tool "$(BASH_IN 'git push')")" 'deny'
grep -q skipped-by-user "$GD/log.jsonl" && ok_ "user skip is logged" || bad "user skip is logged"
rm broken

# --- a session that starts with someone else's failing edit only gets one nudge ---
touch broken; SID=s2 run session-start "$(SID=s2 J)" >/dev/null
echo more > b.txt
expect "dirty at start: one nudge"          "$(SID=s2 run stop "$(SID=s2 J)")" 'already had uncommitted changes'
expect "dirty at start: then allowed"       "$(SID=s2 run stop "$(SID=s2 J)")" 'possibly from changes that were already'
rm broken b.txt

# --- runner: the approved check runs somewhere else ---
ask() { # approve args, answered "y" on a pseudo-terminal, against the throwaway HOME
  env -u CLAUDECODE python3 - "$GATE" "$@" <<'PY'
import os, pty, sys
pid, fd = pty.fork()
if pid == 0:
    os.execv(sys.executable, [sys.executable, sys.argv[1], "approve", *sys.argv[2:]])
out, sent = b"", False
while True:
    try:
        chunk = os.read(fd, 1024)
    except OSError:
        break
    if not chunk:
        break
    out += chunk
    if not sent and b"[y/N]" in out:
        os.write(fd, b"y\n")
        sent = True
print(out.decode("utf-8", "replace"))
sys.exit(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
PY
}
TF="$HOME/.claude/north-group-verify/trusted.json"
cat > "$T/runner" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$(dirname "$0")/args"
exit "$(cat "$(dirname "$0")/code")"
SH
chmod +x "$T/runner"; echo 0 > "$T/code"
LOG="$(git rev-parse --absolute-git-dir)/north-group-verify/log.jsonl"
expect "runner: refused inside Claude Code" "$(CLAUDECODE=1 python3 "$GATE" approve "$R" --runner "$T/runner {root} {check}" </dev/null)" 'yourself'
grep -q runners "$TF" && bad "runner: nothing stored on refusal" || ok_ "runner: nothing stored on refusal"
expect "runner: template needs {check}"     "$(ask "$R" --runner "$T/runner {root}")" 'needs a \{check\}'
expect "runner: set from a terminal"        "$(ask "$R" --runner "$T/runner {root} {check}")" 'Runner set'
out=$(SID=s3 run session-start "$(SID=s3 J)")
expect "runner: session start tells the user"  "$out" '"systemMessage": "[^"]*through your runner'
expect "runner: session start tells Claude"    "$out" '"hookEventName": "SessionStart", "additionalContext": "[^"]*another machine.*install or run'
echo r1 > r.txt; before=$(runs)
expect "runner: exit 0 lets push through"   "$(run pre-tool "$(BASH_IN 'git push')")" ""
[ "$(runs)" = "$before" ] && ok_ "runner: check not run locally" || bad "runner: check not run locally"
[ "$(cat "$T/args")" = "$(printf '%s\n%s' "$R" "$(sed -n 's/^check: //p' VERIFY.md)")" ] && ok_ "runner: got root and check" || bad "runner: got root and check" "$(cat "$T/args")"
tail -1 "$LOG" | grep -q '"check-pass".*"runner": true' && ok_ "runner: logged" || bad "runner: logged" "$(tail -1 "$LOG")"
echo r2 > r.txt; echo 1 > "$T/code"
expect "runner: exit 1 push reason names it" "$(run pre-tool "$(BASH_IN 'git push')")" 'deny.*check fails.*another machine: [^"]*runner'
expect "runner: stop reason names it"        "$(SID=s4 run stop "$(SID=s4 J)")" '"decision": "block".*another machine: [^"]*runner'
echo r2b > r.txt; echo 255 > "$T/code"
expect "unreachable: push denied"            "$(run pre-tool "$(BASH_IN 'git push')")" 'deny.*could not reach its machine'
expect "unreachable: stop doesn't block"     "$(SID=s5 run stop "$(SID=s5 J)")" '^\{"systemMessage": "[^"]*could not reach its machine'
rm "$T/args"; echo 0 > "$T/code"
expect "unreachable: not cached, push retries" "$(run pre-tool "$(BASH_IN 'git push')")" ""
[ -f "$T/args" ] && ok_ "unreachable: runner ran again" || bad "unreachable: runner ran again"
sed -i 's/^check: /check: false || /' VERIFY.md; rm "$T/args"; echo 0 > "$T/code"
expect "runner: unapproved check denied"    "$(run pre-tool "$(BASH_IN 'git push')")" 'approve'
run stop "$(J)" >/dev/null
[ ! -f "$T/args" ] && ok_ "runner: unapproved check never reaches it" || bad "runner: unapproved check never reaches it"
git checkout -q VERIFY.md
expect "runner: removed from a terminal"    "$(ask "$R" --no-runner)" 'Runner removed'
echo r2c > r.txt
before=$(runs)
expect "no runner: push passes locally"     "$(run pre-tool "$(BASH_IN 'git push')")" ""
[ "$(runs)" -gt "$before" ] && ok_ "no runner: check ran locally" || bad "no runner: check ran locally"
python3 -c 'import json,sys; t=json.load(open(sys.argv[1])); t.pop("runners"); json.dump(t,open(sys.argv[1],"w"))' "$TF"
echo r3 > r.txt; before=$(runs)
expect "old trusted.json without runners"   "$(run pre-tool "$(BASH_IN 'git push')")" ""
[ "$(runs)" -gt "$before" ] && ok_ "old file: check ran locally" || bad "old file: check ran locally"
rm r.txt
for value in null '"x"'; do
  for args in --no-runner --runner; do
    python3 -c 'import json,sys; t=json.load(open(sys.argv[1])); t["runners"]=json.loads(sys.argv[2]); json.dump(t,open(sys.argv[1],"w"))' "$TF" "$value"
    if [ "$args" = --runner ]; then out=$(ask "$R" --runner "$T/runner {check}"); want='Runner set'
    else out=$(ask "$R" --no-runner); want='Runner removed'; fi
    expect "runners: $value, $args" "$out" "$want"
  done
done
ask "$R" --no-runner >/dev/null

Q="$T/it's a repo"; git init -q "$Q"; qcheck="test -f \"it's here\" && echo 'a b'  > \"out file\""
printf 'check: %s\n' "$qcheck" > "$Q/VERIFY.md"; touch "$Q/it's here"
python3 - "$Q" "$qcheck" "$TF" <<'PY'
import hashlib, json, os, sys
root, check, p = sys.argv[1:]
t = json.load(open(p)); t[os.path.realpath(root)] = [hashlib.sha256(check.encode()).hexdigest()]
json.dump(t, open(p, "w"))
PY
echo 0 > "$T/code"; ask "$Q" --runner "$T/runner {root} {check}" >/dev/null
CWD="$Q" run pre-tool "$(CWD="$Q" BASH_IN 'git push')" >/dev/null
[ "$(cat "$T/args")" = "$(printf '%s\n%s' "$Q" "$qcheck")" ] && ok_ "quoting: spaces and ' survive" || bad "quoting: spaces and ' survive" "$(cat "$T/args")"

mkdir "$T/bin"; printf '#!/usr/bin/env bash\nshift; cd / && exec bash -c "$*"\n' > "$T/bin/ssh"; chmod +x "$T/bin/ssh"
ask "$Q" --runner 'ssh runner.example.org "$(printf "cd %q && bash -c %q" {root} {check})"' >/dev/null
echo new > "$Q/n.txt"
expect "documented ssh template works"      "$(PATH="$T/bin:$PATH" CWD="$Q" run pre-tool "$(CWD="$Q" BASH_IN 'git push')")" ""
[ "$(cat "$Q/out file" 2>/dev/null)" = "a b" ] && ok_ "ssh template: check ran in the repo" || bad "ssh template: check ran in the repo"

# --- a passing check must cover the content that will be pushed ---
# Change the input after reading it to simulate a concurrent edit without timing races.
echo good > source.txt
printf 'check: echo ran >> "%s/edits"; grep -qx good source.txt && echo bad > source.txt\n' "$T" > VERIFY.md
trust
expect "mid-check edit: original push denied" "$(run pre-tool "$(BASH_IN 'git push')")" '"permissionDecision": "deny"'
expect "mid-check edit: changed content still blocked" "$(run pre-tool "$(BASH_IN 'gh pr create')")" '"permissionDecision": "deny"'
expect "mid-check edit: changed input was retested" "$(wc -l < "$T/edits")" '^ *2$'

# Generated output can settle after one write. Only the stable run can be reused.
printf 'check: echo ran >> "%s/stable"; echo result > generated.txt\n' "$T" > VERIFY.md
trust
expect "generated output: stable retry passes" "$(run pre-tool "$(BASH_IN 'git push')")" ""
expect "generated output: unchanged push reuses pass" "$(run pre-tool "$(BASH_IN 'git push')")" ""
expect "generated output: exactly two checks" "$(wc -l < "$T/stable")" '^ *2$'

SID=unstable
printf 'check: echo changing >> generated.txt\nmax-stop-retries: 2\n' > VERIFY.md
trust
expect "continuous edits: stop blocks after bounded retry" "$(run stop "$(J)")" '"decision": "block".*changed during verification'
expect "continuous edits: explain instability" "$(run stop "$(J)")" 'changed during verification'
# The same session must eventually stop retrying, even if the check writes a log.
expect "continuous edits: limit reached" "$(run stop "$(J)")" 'Finishing is allowed'
before=$(wc -l < generated.txt)
expect "continuous edits: exhausted stop stays quiet" "$(run stop "$(J)")" ""
expect "continuous edits: no further checks" "$(wc -l < generated.txt)" "^ *$before$"
expect "continuous edits: never approve new content" "$(run pre-tool "$(BASH_IN 'git push')")" 'deny.*changed during verification'
printf 'check: echo resumed >> "%s/resumed"\n' "$T" > VERIFY.md
trust
expect "continuous edits: corrected check resumes" "$(run stop "$(J)")" ""
expect "continuous edits: corrected check ran" "$(cat "$T/resumed")" '^resumed$'
unset SID
git checkout -q VERIFY.md
rm source.txt generated.txt

# Existing installs may have cached a false pass under the old format.
printf 'check: false\n' > VERIFY.md
trust
git add -A
printf '{"passed":["%s"]}\n' "$(git write-tree)" > "$(git rev-parse --absolute-git-dir)/north-group-verify/state.json"
expect "legacy cached pass is ignored" "$(run pre-tool "$(BASH_IN 'git push')")" 'deny.*check fails'
git reset -q HEAD -- .
git checkout -q VERIFY.md

printf 'check: echo "check: false" > VERIFY.md\n' > VERIFY.md
trust
expect "changed check command cannot reuse the old command" "$(run pre-tool "$(BASH_IN 'git push')")" 'deny.*changed during verification'
git checkout -q VERIFY.md

# --- never blocks when it shouldn't ---
mv VERIFY.md /tmp/.v.$$; expect "repo without VERIFY.md is not gated" "$(echo z > z.txt; run stop "$(J)")" ""; mv /tmp/.v.$$ VERIFY.md; rm -f z.txt
expect "bad input never blocks"             "$(printf 'not json' | python3 "$GATE" stop)" ""
cd / && expect "outside a git repo allowed" "$(printf '{"cwd":"/"}' | python3 "$GATE" pre-tool)" ""

echo "$pass passed, $fail failed"; [ "$fail" -eq 0 ]
