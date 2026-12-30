# Android testing (Appium + UiAutomator2)

qa-agent's Android driver is implemented and unit-tested against recorded UI fixtures. Running it end to end needs the user's own emulator or device. Say so if the user has not run it before.

## 1. Prerequisites (user's machine)

1. Android SDK platform-tools (`adb` on PATH) and an emulator, or a device with USB debugging on.
2. Appium 2 and the UiAutomator2 driver (ask before installing global npm packages):
   ```bash
   npm install -g appium
   appium driver install uiautomator2
   ```
3. Start the emulator (`emulator -avd <name>`) and the Appium server (`appium`, default http://127.0.0.1:4723) in their own terminals. Do not start them yourself without asking; they keep running.
4. Check:
   ```bash
   adb devices                 # the device must show state "device"
   cd <qa-agent>/backend && uv run qa doctor   # "Appium server" and "adb / emulator" should be ✓
   ```

A different Appium address goes in `QA_AGENT_APPIUM_URL` or the config's `android.appium_url`.

## 2. App config

Start from `configs/example-android.yaml`:

```yaml
name: Shop (Android, staging)
platforms: [android]
android:
  apk_path: ./apps/shop-debug.apk    # optional; installed at session start
  package: com.example.shop          # the agent stays inside this package
  activity: .MainActivity
  device_name: emulator-5554         # from `adb devices`
  platform_version: "14"
  no_reset: false                    # false clears app data at session start
  slow_transition_ms: 2500
test_accounts:
  - name: shopper
    username_env: QA_ANDROID_USER
    password_env: QA_ANDROID_PASSWORD
destructive:
  mode: ask
  keywords: [delete, pay, purchase, buy now, confirm order, place order, transfer, unsubscribe, deactivate]
budgets: { max_steps: 20, max_minutes: 15, max_cost_usd: 2.0 }
```

Validate inputs: `package` looks like `com.company.app`; `apk_path` must point to an existing `.apk` the user named. `no_reset: false` wipes the app's data on the device: confirm with the user if the device is not a throwaway emulator.

Quick registration without YAML: `uv run qa apps add --name "Shop" --package com.example.shop --activity .MainActivity --apk <path>`.

## 3. Run

```bash
uv run qa run --app ../configs/<app-slug>.yaml --platform android --mode explore \
  --charter "Walk through onboarding and settings" \
  --max-steps 20 --max-minutes 10 --headless --report bug:md
```

Scripted cases work the same way as on web (`--mode scripted --cases ...` with `platforms: [android]` in the case).

## 4. What it checks

Android oracles: app crashes (logcat exceptions and crash dialogs), ANRs, the app process dying, missing content descriptions on clickable elements, and slow screen transitions (above `slow_transition_ms`). Shared oracles also run: dead ends, stuck loading, no-op actions, error text on screen, and (with an LLM key) visual and semantic judgment. Each step saves a screenshot (`steps/NNNN.png`) and the UI hierarchy (`steps/NNNN.tree.json`) in `<qa-agent>/runs/<run-id>/`.
