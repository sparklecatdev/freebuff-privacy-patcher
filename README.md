# Freebuff privacy patcher

Supports the vendor-signed Freebuff **0.0.206 for Apple silicon** installed at `/Applications/Freebuff.app`. Requires Python 3 and about 1.2 GB of free space. The patcher edits JavaScript in the app bundle and leaves your profile, settings, and workspaces in place.

## Apply or restore

Save [freebuff-patcher.py](./freebuff-patcher.py) and run these commands from its folder. Quit Freebuff before applying or restoring.

```sh
python3 freebuff-patcher.py scan
python3 freebuff-patcher.py dry-run
python3 freebuff-patcher.py apply
python3 freebuff-patcher.py verify
```

Run `python3 freebuff-patcher.py restore` to switch back to the original signed app. The backup stays at `/Applications/.Freebuff.app.privacy-backup/Freebuff.app`. Add `--app /path/to/Freebuff.app` to target a copy.

The patcher checks the bundle version, architecture, SHA-256 hashes, and code signature. It stages and validates each change before swapping bundles. If it reports a hash mismatch, it leaves both bundles in place. The verified backup is a complete copy of the original app.

## What the patch disables

| Area | Change |
| --- | --- |
| Desktop analytics | Disables PostHog event capture and install attribution at `/api/desktop/acquisition/launch`, including linking the install to sign-in. |
| Diagnostics and presence | Disables remote log and crash uploads to `/api/logs`, diagnostic memory and health sampling, and Discord Rich Presence. Local logs and renderer crash recovery remain available. |
| Ad activity | Disables standalone engagement and click-return reports at `/api/v1/ads/engagement` and `/api/v1/ads/click-return`. Removes retrospective activity, idle, power, installed-editor, and extra house-ad context from desktop ad requests. Omits the project key from ordinary desktop ad requests. |
| Hosted workspace | Blocks known PostHog traffic via `freebuff.com/ingest` and PostHog cloud hosts, the Meta and TikTok pixels, and known log, survey-event, ad-engagement, and click-return routes. Sends `Sec-GPC: 1` to `freebuff.com` from the hosted workspace. |

## What Freebuff can still receive

- Sign-in, inference, workspace, credit, and billing requests still go through the original service. Freebuff and its providers can still receive account and connection data, prompts, and code or tool output sent for inference. Server-side logging and retention are governed by the service. [Freebuff privacy policy](https://freebuff.com/privacy-policy)
- Ads still load, including Gravity ads. Ad requests can include recent conversation excerpts, session and device information, and trace metadata. Normal impressions, clicks, click dwell, sponsored-workspace identifiers, and ad accounting remain. Sponsored capability requests can still include a project key. Some ad-funded inference paths still send an attention header.
- The hosted-workspace filter covers the endpoints listed above. The standalone CLI and external browser tabs use their own network settings. Previously transmitted data and local logs remain.

## Tradeoffs and verification

The modified app uses a local macOS signature. macOS may prompt again for permissions or account access. If the patched build cannot open, quit it and run `restore`. The patch uses the bundled orchestrator and disables its separate in-app hot updates. Restore before installing a full Freebuff update. An updated build needs a new compatible patch.

Tested the patch on a copy of the installed bundle. The patched app launched, served its desktop interface, and rejected unauthenticated requests to its local API. Tests also checked which hosted URLs were blocked, ordinary and sponsored ad request payloads, refusal of modified files, and restoration of the vendor signature. Live signed-in inference and sponsored billing were outside the test.

The official public mirror documents the shared analytics and ad-event code. The desktop shell and the remaining behavior above were checked in the installed bundle and the published Freebuff web client. [Public mirror scope](https://github.com/CodebuffAI/freebuff/blob/8ba5d524eb13cfa6967bc7f2747382ad510a2a5a/CONTRIBUTING.md) · [PostHog source](https://github.com/CodebuffAI/freebuff/blob/8ba5d524eb13cfa6967bc7f2747382ad510a2a5a/common/src/analytics.ts) · [Ad engagement](https://github.com/CodebuffAI/freebuff/blob/8ba5d524eb13cfa6967bc7f2747382ad510a2a5a/cli/src/ads/use-ad-engagement.ts) · [Click-return signals](https://github.com/CodebuffAI/freebuff/blob/8ba5d524eb13cfa6967bc7f2747382ad510a2a5a/common/src/ads/click-return.ts)
