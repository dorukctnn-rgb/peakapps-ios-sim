# peakapps-ios-sim

Free iOS simulator tests for private Expo apps.

Standard macOS runners are free for public repositories, so the runner lives here. The app code stays in the
private app repo: the workflow checks it out with a token, builds it for the simulator, runs the app's Maestro flows
and pushes only screenshots and junit results back to the private repo. No app code is stored here.

## What a run does

1. Checks out this repo (workflow and shared flows) and the private app repo (`app_repo`, `ref`).
2. `npm ci`, `npx expo prebuild -p ios --no-install`, `pod install`.
3. `xcodebuild` Release for the iOS Simulator (`scheme`).
4. Installs Maestro and creates or reuses simulators: iPhone SE (3rd generation), iPhone 16 Pro Max (or the biggest
   Pro Max of the installed runtime), iPad Pro 11-inch and iPad Pro 13-inch.
5. For every device x language x text size ("cell"): sets `simctl ui content_size`, installs the app fresh and runs
   all flows in `<app>/.maestro/`.
6. Every `_common/shot.yaml` call also asks `scripts/collector.mjs` (runs next to Maestro, reads Maestro's own driver
   port) for a screenshot plus the view hierarchy: `<cell>/snaps/NNN-<name>.jpg` + `.json`. The overlap, overflow and
   safe-area report runs on Windows with peak-ios-sim `tools/report.mjs`.
7. Pushes the png, junit and snaps files of every cell (plus Maestro failure screenshots in `<cell>/debug/`) to the
   app repo, branch `evidence/sim/<date>-<time>` (orphan branch, nothing else in it).

## One-time setup

Secret `APP_REPO_PAT` in this repo: a fine-grained personal access token with **Contents: read and write**
(and Metadata: read) on each private app repo that will be tested.

```
gh secret set APP_REPO_PAT -R <owner>/peakapps-ios-sim < token.txt
```

## Start a run

```
gh workflow run sim-test.yml -R <owner>/peakapps-ios-sim \
  -f app_repo=<owner>/<app> -f ref=main -f scheme=<Scheme>
```

Optional inputs: `devices` (`se,max,ipad11,ipad13`), `langs` (`en` or a list or `all`), `sizes`
(`large,accessibility-extra-extra-extra-large`), `flows` (file name prefixes), `runner`, `max_minutes`.

## App flows

Each app keeps its flows in `.maestro/` (top-level `*.yaml` files, run in name order). Before the run the shared
flows from `maestro/common/` are copied to `.maestro/_common/`, so app flows can call them:

| File | Use |
|---|---|
| `_common/launch.yaml` | fresh install launch with the cell language, permissions granted |
| `_common/relaunch.yaml` | second launch without clearing data |
| `_common/dismiss-system.yaml` | closes rating, keyboard tip and sign-in dialogs |
| `_common/shot.yaml` | `runFlow` with `env: {SNAP_NAME: ...}` saves `<SNAP_NAME>.png` in the cell folder |
| `_common/sleep-2s.yaml`, `_common/sleep-5s.yaml` | fixed waits |

Environment passed to every flow: `APP_ID` (bundle id), `LANG_ARG` (for example `(de)`), `LOCALE_ARG`
(`de_DE`), `CELL` (`<device>_<lang>_<size>`).

## Rules

- Run logs of a public repo are world readable. The workflow writes build output to files and prints only error
  lines, cell names and pass/fail counts. Do not add `set -x`, do not print environment variables, do not upload
  the built `.app` or any artifact.
- Only `workflow_dispatch` is used. Never add `pull_request` triggers: forks must not reach the secret.
- Evidence contains screenshots of the app UI, so it goes to the private repo only.
