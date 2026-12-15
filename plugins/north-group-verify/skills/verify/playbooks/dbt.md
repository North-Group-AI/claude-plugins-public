# dbt playbook

1. **Use the dev target**, never prod. Check `profiles.yml` / VERIFY.md for the target name.
2. **Compile first**: `dbt compile --select <changed models>` catches Jinja and ref errors fast.
3. **Build and test what changed and everything downstream**:
   - with a prod manifest for state: `dbt build --select state:modified+ --state <path-to-prod-artifacts>`
   - without one: `dbt build --select <model>+` for each changed model
4. **Look at the data, not just the pass**: query the changed model on the dev target and check row counts, a few known rows, null rates and totals against the source or the previous version of the model.
5. **Add or update tests** (`unique`, `not_null`, `relationships`, accepted values, or a singular test) for any new column or rule.
6. Run the linter if the repo has one (`sqlfluff lint`).
7. Note in the `Verified:` line which models were built and how many tests ran.
