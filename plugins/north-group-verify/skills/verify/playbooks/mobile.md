# Mobile app playbook (Expo / React Native)

Native builds are slow and expensive in continuous integration, so this is where mobile changes get proven: on this machine.

1. **JavaScript-only change** (screens, logic, styles): run the app in the iOS simulator (macOS) or Android emulator with the dev client or Expo Go (`npx expo start`, then `i` / `a`). Use the scripts named in VERIFY.md if there are any.
2. **Native change** (app.config, native modules, permissions, `ios/` / `android/`, new native dependency): do a full build for the simulator/emulator with the repo's scripts (e.g. `npx expo run:ios` / `run:android`, or the repo's e2e build script).
3. **Drive the changed flow**: tap through it the way a user would. If the repo has Maestro flows (`e2e/*.yaml`), run the ones that cover the change (`maestro test <flow>`), and add or update a flow when you add a screen.
4. **Check both platforms** when the change is native or platform-specific. A JavaScript-only change can be checked on one.
5. **Watch for**: red/yellow error boxes, Metro errors, permission prompts that block the flow, layout broken on small phones or iPad, keyboard covering inputs, background behaviour (location, notifications) if it was touched.
6. **Take screenshots** of the changed screens (`xcrun simctl io booted screenshot` / `adb exec-out screencap -p`).
7. If no simulator/emulator is available on this machine (e.g. iOS on Linux), say so in the `Verified:` line and verify on the other platform.
