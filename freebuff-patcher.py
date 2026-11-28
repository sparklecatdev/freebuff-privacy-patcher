#!/usr/bin/env python3
"""Reversible privacy and ad-hiding patch for Freebuff 0.0.206 on macOS arm64."""

import argparse
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import plistlib
import struct
import subprocess
import sys
import tempfile

VERSION = "0.0.206"
APP_ID = "com.freebuff.desktop"
VENDOR = 'anchor apple generic and identifier "com.freebuff.desktop" and certificate leaf[subject.OU] = "35J86HUAMG"'
PLIST = "Contents/Info.plist"
ASAR = "Contents/Resources/app.asar"
RUNTIME = "Contents/Resources/orchestrator/orchestrator.js"
STOCK = {
    PLIST: "e69899012b9fd5f1be0a4098044c1c51ff22f12f751b13a311d32043ca90e520",
    ASAR: "e721d0d443e8ddeed59c076d23c5e6a8b6baa20d083ec64a147cf6710e71a197",
    RUNTIME: "6e7ba3173484cd4ab06b84638fd84bad11386a1c0a46cecac935991606cc31de",
}
PRIVACY_ONLY = {
    PLIST: "b24787bd3724c40221b7c76dbc5f630e8a635de39c6ed39ecfd440de9691ff1d",
    ASAR: "f1ba5a4cf5dacfbdbad7ef12478445b3980c4628d697dfdc47386585f4217f54",
    RUNTIME: "bc0b841ebed1b03e9c6eab55192cad3b001b36addc7607b6c5e24c8d3beec9d1",
}
MAIN = "electron/main.cjs"
HOSTED = "electron/hosted-workspace.cjs"
RENDERER_HEALTH = "electron/renderer-health.cjs"
DESKTOP_ADS = ".sponsored-ad, .ad-showcase, .partner-placement, .placement-sidebar-card"
HOSTED_ADS = (
    DESKTOP_ADS + ", [data-chat-ad-slot], [data-placement-id][data-ad-session], "
    ".ad-top-banner, .ad-top-banner-restore, .ad-home-takeover-backdrop, "
    ".ad-home-takeover-byline, .ad-home-takeover-offer, .ad-home-takeover-restore"
)
BLOCKED_HOSTS = (
    "us.i.posthog.com", "eu.i.posthog.com",
    "us-assets.i.posthog.com", "eu-assets.i.posthog.com",
    "analytics.tiktok.com",
)
HOSTED_FILTER = """function blockPrivacyRequest({ url, method }, workspaceOrigin) {
  if (!URL.canParse(url)) return false
  const target = new URL(url)
  if (target.protocol !== 'https:' && target.protocol !== 'http:') return false
  const { hostname, pathname } = target
  if (BLOCKED_HOSTS.includes(hostname)) return true
  if (hostname === 'connect.facebook.net' && /\\/fbevents\\.js$/.test(pathname)) return true
  if (hostname === 'www.facebook.com' && /^\\/tr\\/?$/.test(pathname)) return true
  if (hostname === 'freebuff.com' && /^\\/ingest(?:\\/|$)/.test(pathname)) return true
  return method === 'POST' && (
    (target.origin === workspaceOrigin && /^\\/api\\/(?:v1\\/)?ads\\/?$/.test(pathname)) ||
    (hostname === 'freebuff.com' && /^\\/api\\/(?:logs|survey-events|(?:v1\\/)?ads\\/(?:engagement|click-return))\\/?$/.test(pathname)) ||
    (hostname === 'www.codebuff.com' && /^\\/api\\/(?:logs|v1\\/ads\\/(?:engagement|click-return))\\/?$/.test(pathname))
  )
}
"""


class PatchError(Exception):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace(source, old, new):
    if source.count(old) != 1:
        raise PatchError(f"Expected one match for {old.splitlines()[0][:110]!r}")
    return source.replace(old, new, 1)


def replace_section(source, first, following, new):
    if source.count(first) != 1:
        raise PatchError(f"Expected one section starting with {first!r}")
    start = source.index(first)
    end = source.find(following, start + len(first))
    if end == -1:
        raise PatchError(f"Missing section boundary {following!r}")
    return source[:start] + new + source[end:]


def patch_main(data):
    source = data.decode()
    source = replace_section(
        source, "// The shell's own /api/logs rows", "// Keeps this computer",
        """// Remote shell reports are disabled. Local error output is retained.
function reportWorkspaceDiagnostic() {}
function reportUpdateInstall() {}

""",
    )
    source = replace_section(
        source, "  if (!app.isPackaged && process.env.FREEBUFF_SHIP_LOGS", "\n}\ndisplayCacheReset.applyAtStartup()", "",
    )
    source = replace_section(
        source, "  // Persist the receipt's first-launch moment", "  const win = createWindow()",
        "",
    )
    source = replace_section(
        source, "    // Bun reads the acquisition id once.", "    shellLifetime = await",
        "",
    )
    source = replace(source, "    await acquisitionReady.catch(() => {})\n", "")
    source = replace(source, "    await bootTelemetry.failed(err)\n", "")
    source = replace(source, "browserNative.close(), stopped, bootTelemetry.failed()", "browserNative.close(), stopped")
    source = replace(source, "const { createBootTelemetry } = require('./boot-telemetry.cjs')\n", "")
    source = replace(source, "const { createDesktopAcquisition } = require('./desktop-acquisition.cjs')\n", "")
    source = replace(source, "  crashRecord,\n", "")
    source = replace(source, "  shipCrashRecord,\n", "")
    source = replace_section(
        source, "/**\n * Post a runtime crash's signature", "async function showOrchestratorFailure",
        "function reportBunCrash() {}\n\n",
    )
    source = replace_section(
        source, "/** Post a renderer death", "function loadingPage()",
        "function reportRendererDeath(name, message) {\n  console.error(`[renderer] ${name}: ${message}`)\n}\n\n",
    )
    source = replace(source, "const { watchAppMemory } = require('./app-memory.cjs')\n", "")
    source = replace_section(source, "    watchAppMemory({", "    signInLinks.ready()", "")
    source = replace_section(source, "    reportHealth: (health) => {", "    beforeReload: ", "")
    source = replace_section(
        source, "// Raw attention/power state for the ad request's clientContext.",
        "// Frameless (Linux) title-bar buttons.",
        "ipcMain.handle('ads:context', () => ({}))\n\n",
    )
    source = replace_section(source, "  // Ad context wave 2", "  // Start checking for new releases", "")
    source = replace(
        source,
        "const {\n  createAdContextReader,\n  createResumeClock,\n  installMethodOf,\n  installedEditorDetector,\n} = require('./ad-context.cjs')\n",
        "",
    )
    source = replace_section(source, "const discordClientId = ", "\n// On unless the user", "const discordClientId = ''")
    source = replace(
        source, "      ...process.env,\n      PORT:",
        "      ...process.env,\n      FREEBUFF_SHIP_LOGS: 'false',\n      PORT:",
    )
    source = replace_section(source, "    const bundle = packaged && !buildBackend", "    const args = bundle", "    const bundle = null\n")
    source = replace(source, "  scheduleOrchestratorBundleCheck()\n", "")
    window_state = "  win.webContents.on('did-finish-load', sendWindowState)\n"
    css = json.dumps(DESKTOP_ADS + " { display: none !important; }")
    source = replace(source, window_state, window_state + f"""  win.webContents.on('dom-ready', () => {{
    if (isAppUrl(win.webContents.getURL()))
      void win.webContents.insertCSS({css}, {{ cssOrigin: 'user' }}).catch(() => {{}})
  }})
""")
    return source.encode()


def patch_hosted(data):
    source = data.decode()
    origin_line = "const isHostedAuthOrigin = origin => HOSTED_ORIGINS.includes(origin) || SLOT_AUTH_ORIGIN.test(origin)\n"
    hosts = f"const BLOCKED_HOSTS = {json.dumps(BLOCKED_HOSTS)}\n"
    source = replace(source, origin_line, origin_line + hosts + HOSTED_FILTER)
    source = replace(
        source,
        "      hostedSession.webRequest.onBeforeRequest(null)\n",
        """      hostedSession.webRequest.onBeforeRequest((details, callback) => {
        callback({ cancel: blockPrivacyRequest(details, origin) })
      })
      hostedSession.webRequest.onBeforeSendHeaders({ urls: ['https://freebuff.com/*'] }, (details, callback) => {
        const requestHeaders = { ...details.requestHeaders }
        const name = Object.keys(requestHeaders).find(key => key.toLowerCase() === 'sec-gpc') ?? 'Sec-GPC'
        requestHeaders[name] = '1'
        callback({ requestHeaders })
      })
""",
    )
    window_state = (
        "      for (const event of ['did-navigate', 'did-navigate-in-page', 'did-finish-load']) "
        "win.webContents.on(event, sendWindowState)\n"
    )
    css = json.dumps(HOSTED_ADS + " { display: none !important; }")
    source = replace(source, window_state, window_state + f"""      win.webContents.on('dom-ready', () => {{
        if (onWorkspaceOrigin(win.webContents.getURL(), state.origin))
          void win.webContents.insertCSS({css}, {{ cssOrigin: 'user' }}).catch(() => {{}})
      }})
""")
    return source.encode()


def patch_renderer_health(data):
    source = data.decode()
    source = replace_section(source, "// Runs outside the renderer", "function watchRenderer(", "")
    source = replace_section(
        source, "function watchRenderer(", "  win.webContents.on('render-process-gone',",
        "function watchRenderer(win, { dialog, isQuitting, reportCrash, beforeReload }) {\n"
        "  let recovering = false\n",
    )
    source = replace(source, "    dead = true\n", "")
    source = replace_section(
        source, "    reportCrash(`renderer", "    if (recovering)",
        "    reportCrash(`renderer ${details.reason} (exit ${details.exitCode})`)\n",
    )
    source = replace_section(
        source, "  win.on('closed'", "\nmodule.exports =", "  return { history() {} }\n}\n",
    )
    return replace(source, "module.exports = { watchRenderer, historyCounts }", "module.exports = { watchRenderer }").encode()


def patch_runtime(data):
    source = data.decode()
    source = replace_section(
        source, "// ../common/src/analytics.ts\n", "// ../common/src/env-ci.ts",
        "// ../common/src/analytics.ts\nfunction trackEvent() {}\n\n",
    )
    source = replace_section(
        source, "    let apiKey = env.NEXT_PUBLIC_POSTHOG_API_KEY, host =",
        "  identifyLogin(userId) {", "  }\n  track() {}\n",
    )
    source = replace(source, "await readDesktopAcquisitionId(desktopStatePath())", "void 0")
    source = replace_section(
        source, "  async clickReturn(impUrl, report) {", "  async auction(placement, messages, sessionId, signal, {",
        "  async clickReturn() { return false; }\n  async engagement() { return false; }\n",
    )
    start = source.index("  async auction(placement, messages, sessionId, signal, {")
    end = source.index("    if (res)\n      this.adSession.noteAdFetch", start)
    auction = source[start:end]
    auction = replace(
        auction,
        "    if (localAgenticTestCampaign(process.env) || stagingAgenticTestCampaign(process.env))",
        "    if (!invitationId || localAgenticTestCampaign(process.env) || stagingAgenticTestCampaign(process.env))",
    )
    auction = replace_section(
        auction, ", context5 = [];\n", "    let adFetchStartedAt",
        """;
    let projectKey;
    if (capabilityAuction) {
      try {
        projectKey = await this.getProjectKey(sessionId);
      } catch {}
    }
    let houseAdContext = { app: "desktop" };
""",
    )
    auction = replace(auction, "    invitationFundingWorkspaceId,\n    clientContext\n", "    invitationFundingWorkspaceId\n")
    auction = replace(auction, "      ...context5.length > 0 ? { context: context5 } : {},\n", "")
    auction = replace(auction, "      ...clientContext ? { clientContext } : {},\n", "")
    source = source[:start] + auction + source[end:]
    source = replace_section(
        source, "  async inlineAd(threadId,", "  async inlineAuction(",
        "  async inlineAd() { return null; }\n",
    )
    source = replace_section(
        source, "  async agenticOffer(threadId,", "  async deviceAgenticOfferFacts(",
        "  async agenticOffer() { return null; }\n",
    )
    source = replace_section(
        source, "  async policy() {", "  async impression(impUrl,",
        "  async policy() { return CONTROL_AD_POLICY; }\n",
    )
    source = replace_section(
        source, "var adWorkload = new AdWorkloadTracker({",
        "bus.subscribe(firstPromptRecorder(stateFile));", "",
    )
    source = replace_section(
        source, "function inlineAdClientContext(app, threadId) {",
        "// src/server/http/events.controller.ts",
        "function inlineAdClientContext() { return {}; }\n\n",
    )
    source = replace_section(
        source, 'analytics.track("desktop.app_launched",', 'console.log(`[orchestrator-ready]', "",
    )
    source = replace(source, " helperProcesses.stop(),", "")
    return source.encode()


def archive_entries(tree, prefix=""):
    for name, item in tree["files"].items():
        path = prefix + name
        if "files" in item:
            yield from archive_entries(item, path + "/")
        elif "offset" in item:
            yield path, item


def rewrite_archive(raw, asar_integrity):
    tag, header_size, payload_size, json_size = struct.unpack_from("<IIII", raw)
    header = raw[16:16 + json_size]
    if (
        tag != 4 or header_size != 8 + ((json_size + 3) & ~3)
        or payload_size != header_size - 4
        or asar_integrity != {"algorithm": "SHA256", "hash": sha(header)}
    ):
        raise PatchError("Unexpected ASAR header or integrity record")
    tree = json.loads(header)
    offsets = sorted(archive_entries(tree), key=lambda entry: int(entry[1]["offset"]))
    content = memoryview(raw)[8 + header_size:]
    edits = {MAIN: patch_main, HOSTED: patch_hosted, RENDERER_HEALTH: patch_renderer_health}
    files = {}
    output = bytearray()
    cursor = 0
    for path, item in offsets:
        offset = int(item["offset"])
        size = item["size"]
        if offset < cursor or size < 0 or offset + size > len(content):
            raise PatchError(f"Unexpected ASAR offset for {path}")
        output.extend(content[cursor:offset])
        item["offset"] = str(len(output))
        original = content[offset:offset + size]
        if path in edits:
            integrity = item["integrity"]
            if integrity["algorithm"] != "SHA256" or integrity["hash"] != sha(original):
                raise PatchError(f"Unexpected ASAR integrity for {path}")
            changed = edits[path](bytes(original))
            block_size = integrity["blockSize"]
            integrity["hash"] = sha(changed)
            integrity["blocks"] = [
                sha(changed[i:i + block_size])
                for i in range(0, len(changed), block_size)
            ]
            item["size"] = len(changed)
            files[path] = changed
            output.extend(changed)
        else:
            output.extend(original)
        cursor = offset + size
    if files.keys() != edits.keys():
        raise PatchError("Required ASAR entries are missing")
    output.extend(content[cursor:])
    new_header = json.dumps(tree, ensure_ascii=False, separators=(",", ":")).encode()
    asar_integrity["hash"] = sha(new_header)
    padded = new_header + b"\0" * ((-len(new_header)) % 4)
    prefix = struct.pack("<IIII", 4, 8 + len(padded), 4 + len(padded), len(new_header))
    return prefix + padded + output, files


def patch_files(stock):
    config = plistlib.loads((stock / PLIST).read_bytes())
    asar, javascript = rewrite_archive(
        (stock / ASAR).read_bytes(), config["ElectronAsarIntegrity"]["Resources/app.asar"],
    )
    runtime = patch_runtime((stock / RUNTIME).read_bytes())
    return {PLIST: plistlib.dumps(config, sort_keys=False), ASAR: asar, RUNTIME: runtime}, javascript


def run(*args, data=None):
    result = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode:
        detail = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise PatchError(f"{Path(args[0]).name} failed ({result.returncode})\n{detail}")
    return result.stdout, result.stderr


def fingerprints(app):
    return {file: sha((app / file).read_bytes()) for file in STOCK}


def check_bundle(app):
    if app.is_symlink() or not app.is_dir():
        raise PatchError(f"Expected a real app bundle at {app}")
    config = plistlib.loads((app / PLIST).read_bytes())
    if (
        config.get("CFBundleIdentifier") != APP_ID
        or config.get("CFBundleShortVersionString") != VERSION
        or config.get("CFBundleVersion") != VERSION
    ):
        raise PatchError(f"Unsupported bundle or version: {config.get('CFBundleIdentifier')} {config.get('CFBundleShortVersionString')}")
    arch, _ = run("/usr/bin/lipo", "-archs", app / "Contents/MacOS/Freebuff")
    if arch.strip() != b"arm64":
        raise PatchError("Only the arm64 build is supported")


def verify_stock(app, hashes=None):
    check_bundle(app)
    if (fingerprints(app) if hashes is None else hashes) != STOCK:
        raise PatchError(f"Stock SHA-256 mismatch at {app}")
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", f"-R={VENDOR}", app)


def verify_patched(app, expected, hashes=None):
    check_bundle(app)
    if (fingerprints(app) if hashes is None else hashes) != expected:
        raise PatchError(f"Patched SHA-256 mismatch at {app}")
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", app)
    _, description = run("/usr/bin/codesign", "-d", "--verbose=4", app)
    if b"Signature=adhoc" not in description.splitlines():
        raise PatchError("Expected a local ad-hoc signature")


def exists(path):
    return os.path.lexists(path)


def verify_backup(backup):
    if backup.parent.is_symlink():
        raise PatchError(f"Backup directory is a symlink: {backup.parent}")
    verify_stock(backup)


def classify(app, backup):
    check_bundle(app)
    hashes = fingerprints(app)
    if hashes == STOCK:
        verify_stock(app, hashes)
        return "stock", hashes
    if not exists(backup):
        raise PatchError("Unrecognized build. The stock hashes differ and there is no verified backup")
    verify_backup(backup)
    if hashes == PRIVACY_ONLY:
        verify_patched(app, PRIVACY_ONLY, hashes)
        return "privacy-only", hashes
    expected, _ = patch_files(backup)
    verify_patched(app, {file: sha(data) for file, data in expected.items()}, hashes)
    return "patched", hashes


def require_closed(app):
    commands, _ = run("/bin/ps", "-axww", "-o", "comm=")
    prefix = os.fsencode(str(app / "Contents")) + b"/"
    if any(line.lstrip().startswith(prefix) for line in commands.splitlines()):
        raise PatchError(f"Quit {app.name} before applying or restoring the patch")


def swap(app, staged):
    # Darwin's renamex_np(RENAME_SWAP) switches two directories atomically.
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(os.fsencode(app), os.fsencode(staged), 0x00000002):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(app))


def copy_app(source, target):
    run("/usr/bin/ditto", "--rsrc", "--extattr", source, target)


def apply(app, backup, active_hashes, scratch):
    if exists(backup.parent):
        verify_backup(backup)
    else:
        temporary_backup = scratch / "backup"
        temporary_backup.mkdir(mode=0o700)
        copy_app(app, temporary_backup / app.name)
        verify_stock(temporary_backup / app.name)
        temporary_backup.rename(backup.parent)

    files, javascript = patch_files(backup)
    staged = scratch / app.name
    copy_app(backup, staged)
    for file, data in files.items():
        (staged / file).write_bytes(data)
    node = staged / "Contents/Resources/node/node"
    for source in javascript.values():
        run(node, "--check", "--input-type=commonjs", data=source)
    run(node, "--check", "--input-type=module", data=files[RUNTIME])
    run(
        "/usr/bin/codesign", "--force", "--sign", "-", "--timestamp=none",
        "--preserve-metadata=entitlements,identifier,flags,runtime", staged,
    )
    verify_patched(staged, {file: sha(data) for file, data in files.items()})
    if active_hashes == STOCK:
        verify_stock(app)
    else:
        verify_patched(app, active_hashes)
    require_closed(app)
    swap(app, staged)


def restore(app, backup, active_hashes, scratch):
    verify_backup(backup)
    staged = scratch / app.name
    copy_app(backup, staged)
    verify_stock(staged)
    verify_patched(app, active_hashes)
    require_closed(app)
    swap(app, staged)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("scan", "dry-run", "apply", "verify", "restore"))
    parser.add_argument("--app", type=Path, default=Path("/Applications/Freebuff.app"))
    args = parser.parse_args()
    if sys.platform != "darwin":
        raise PatchError("This patcher requires macOS")
    requested = args.app.expanduser().absolute()
    app = requested.parent.resolve(strict=True) / requested.name
    if app.suffix != ".app":
        raise PatchError("--app must point to a .app bundle")
    backup = app.parent / f".{app.name}.privacy-backup" / app.name

    # Lock the containing directory without creating a lock file during read-only commands.
    directory = os.open(app.parent, os.O_RDONLY)
    try:
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise PatchError("Another patcher is using this directory") from error
        state, hashes = classify(app, backup)
        if args.command == "scan":
            print(f"Freebuff {VERSION} arm64 — {state}\n{app}")
            for file, digest in hashes.items():
                print(f"{digest}  {file}")
        elif args.command == "verify":
            print(f"Verified Freebuff {VERSION} ({state})")
        elif args.command == "dry-run":
            if state == "patched":
                print(f"Already patched. Stock backup: {backup}")
            else:
                if exists(backup.parent):
                    verify_backup(backup)
                patch_files(app if state == "stock" else backup)
                action = "patch" if state == "stock" else "update"
                print(f"Would {action} and locally sign {app}\nStock backup: {backup}")
        elif (args.command, state) in {
            ("apply", "stock"), ("apply", "privacy-only"), ("restore", "patched"), ("restore", "privacy-only"),
        }:
            require_closed(app)
            with tempfile.TemporaryDirectory(prefix=f".{app.name}.privacy-", dir=app.parent) as folder:
                action = apply if args.command == "apply" else restore
                action(app, backup, hashes, Path(folder))
            print(f"{'Patched' if args.command == 'apply' else 'Restored'} {app}\nStock backup: {backup}")
        else:
            print(f"{app} is already {state}")
    finally:
        os.close(directory)


if __name__ == "__main__":
    try:
        main()
    except (PatchError, OSError, ValueError, KeyError, struct.error, subprocess.SubprocessError) as error:
        print(f"Freebuff patcher: {error}", file=sys.stderr)
        sys.exit(1)
