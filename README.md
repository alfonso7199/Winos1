# Winos for Windows

**Send photos, videos, files and your clipboard between your iPhone and your Windows PC, over your own Wi‑Fi.**
No cables, no cloud, no accounts, and photos are never re‑compressed.

- **iPhone → PC:** Share → **Winos**. The file lands in `Downloads\iPhone` with a notification.
- **PC → iPhone:** right‑click a file → **Send to iPhone**, or drop it on the Winos window.
- **Clipboard:** copy on one, paste on the other.

This repository is the free, open‑source **Windows app**. The iPhone app is available on the [App Store](https://apps.apple.com/app/id6847232577).
Website: **https://winos-silk.vercel.app/en/**

## Download

**[Download the latest installer](https://github.com/alfonso7199/Winos1/releases/latest/download/Winos-Setup.exe)** · [all releases](https://github.com/alfonso7199/Winos1/releases)

Requires 64‑bit Windows 10 (version 1809 or later) or Windows 11. Each release includes SHA‑256 checksums in `SHA256SUMS.txt`.

The installer is a standard wizard and asks for administrator permission once, to create the Firewall rule. Before installing, it explains every change it makes:

- a Windows Firewall rule for Winos, limited to your local subnet;
- **Send to iPhone** in the right‑click menu (on Windows 11, under *Show more options*) and in *Send to*;
- starting with Windows (optional, can be unchecked).

To uninstall: **Settings → Apps → Installed apps → Winos → Uninstall**. This removes the program, the Firewall rule, the right‑click option and the startup entry.

Until the installer is signed (see [Code signing](#code-signing)), Windows SmartScreen may warn the first time: *More info → Run anyway*.

## How it works

| | |
|---|---|
| **Pairing** | Once. On the PC, click **Pair an iPhone** and scan the QR code with Winos on the iPhone (or with the Camera app). |
| **Reconnecting** | Automatic. The PC is identified by its key, not its IP address. The iPhone tries the last known address and, at the same time, looks for the PC with Bonjour. |
| **iPhone → PC** | Share → Winos. With a single PC it sends straight away. HEIC photos can arrive as JPG (optional). |
| **PC → iPhone** | Right‑click → Send to iPhone, or drag onto the window. Files arrive when Winos is opened on the iPhone: photos and videos go to Photos, everything else to Files › Winos. Pending files wait on the PC for up to 7 days. |
| **Clipboard** | Syncs when Winos is opened on the iPhone, or with one tap from Control Center, Back Tap or the Action button. iOS doesn't let any app read the clipboard in the background. |
| **Battery** | The iPhone does nothing in the background. On Windows, Winos sleeps until the system wakes it (clipboard change, network change or incoming connection). At rest it uses about 2.6 ms of CPU per second. |

## Security

- **Everything is encrypted (TLS 1.2+).** The PC creates its own key on first run (ECDSA P‑256, in `%LOCALAPPDATA%\Winos\tls`). The iPhone pins its SHA‑256 fingerprint when pairing and rejects any other key, so an impostor on your Wi‑Fi can't read the traffic or pretend to be your PC, even by copying its IP address, name or id.
- **QR pairing.** The QR code carries the key fingerprint and a 192‑bit one‑time secret that expires after 5 minutes. Without an active QR code on the PC's screen, every pairing attempt is rejected.
- **Rate limits:** 5 failed pairing attempts block a device for 15 minutes; 20 failures on the network close pairing for 15 minutes and the PC shows a warning; 20 requests with an invalid token block the device for 15 minutes; a QR code stops working after 5 failures.
- **The iPhone doesn't listen** on any port. The Windows window talks to a separate server that only exists on `127.0.0.1` and isn't reachable from the network.

## Privacy

Winos collects no data: no analytics, no ads, no servers. Files only travel between your own devices on your local network. See the [privacy policy](https://winos-silk.vercel.app/en/privacy.html).

## Code signing

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org) — *application in progress; releases up to v2.0.0 are not signed yet.*

Releases are built only by [GitHub Actions](.github/workflows/release.yml) on GitHub‑hosted runners, from the tagged commit of this repository. See the [code signing policy](https://winos-silk.vercel.app/code-signing.html) for team roles and details.

## Building from source

Requires Python 3.12 or later (releases are built with 3.14) and [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
.\build.ps1                  # Winos.exe (PyInstaller) and the installer (Inno Setup) in dist\
.\build.ps1 -SkipInstaller   # only dist\Winos\Winos.exe
```

For development: `python Winos.pyw` (with `--background` it starts in the system tray only).

### Releasing a new version

1. Bump `AppVersion` in `installer/Winos.iss` and the version in `version.txt`.
2. Commit, then tag and push: `git tag v2.0.1 && git push origin v2.0.1`.
3. GitHub Actions builds the installer and publishes the Release. The workflow stops if the tag doesn't match `AppVersion`.

The latest installer is always at `https://github.com/alfonso7199/Winos1/releases/latest/download/Winos-Setup.exe`.

## Languages

English, Spanish, French, German, Italian, Portuguese, Dutch, Polish and Turkish.

## License

[GNU General Public License v3.0](LICENSE).

Winos is an independent project. It is not affiliated with, endorsed or sponsored by Apple Inc. or Microsoft Corporation. iPhone is a trademark of Apple Inc. Windows is a trademark of Microsoft Corporation.

---

### En español

Winos lleva fotos, vídeos, archivos y el portapapeles entre tu iPhone y tu PC con Windows, por tu Wi‑Fi, cifrado y sin cuentas ni nube. Este repositorio es la app de Windows, gratuita y de código abierto (GPL‑3.0); la del iPhone está en la [App Store](https://apps.apple.com/app/id6847232577). **[Descargar el instalador](https://github.com/alfonso7199/Winos1/releases/latest/download/Winos-Setup.exe)** · Web y ayuda en español: **https://winos-silk.vercel.app**
