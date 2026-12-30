# Web app playbook

1. **Start it** with the command in VERIFY.md (usually `npm run dev` / `pnpm dev`), in the background. Start its database or other services first if VERIFY.md says so. Wait until the URL answers.
2. **Sign in** with the local or seed test account named in VERIFY.md, the repo's seed scripts, or `.env.example`. Never use a real person's account or production credentials. If the screen needs a login you don't have, say so.
3. **Open the changed screens** in a browser you can drive: the Claude in Chrome extension, the app's built-in browser, or Playwright (`npx playwright` if the repo has it). Check each one at two sizes:
   - desktop, about 1440×900
   - phone, about 390×844
4. **Click through the flow the change affects**, not just the landing page: fill the form, submit it, see the result, go back. Try the obvious edge: empty input, a long value, an error from the server.
5. **Watch for**: console errors, failed network requests, layout broken or overflowing at phone width, text cut off, loading states that never end, wrong numbers.
6. **Take screenshots** of the changed screen at both sizes and mention them in the pull request.
7. **Run the e2e suite** (`npm run e2e`, Playwright) if the change touches a flow it covers.
8. Stop the dev server when done.
