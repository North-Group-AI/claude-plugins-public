# Data layer / backend / data sync playbook

1. **Never point at production.** Use a local database (docker compose), a throwaway branch database (e.g. a Neon branch), or the repo's test database scripts. If the only way to check is against a live system, stop and ask.
2. **Prepare the database** with the repo's scripts: migrate, seed, reset.
3. **Run the tests that cover the change**, including integration tests that hit the database.
4. **Exercise the real path**:
   - API endpoint changed → start the server and call it (`curl` / the repo's smoke script) with realistic input; check status, body and what changed in the database.
   - Sync / import / data transformation changed → run it against fixture or sample data and compare row counts and a few known records with what you expect. Run it twice to show it's idempotent where it should be.
   - Migration changed → run it up on a copy with data, check the result, and check rollback if the repo supports it.
   - Scheduled job changed → run it once by hand.
5. **Check money and dates exactly**: totals to the cent, time zones, currency, off-by-one days.
6. **Check what must not happen**: no writes to systems the change shouldn't touch, no secrets or personal data in logs.
