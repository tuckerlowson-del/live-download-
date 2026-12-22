# Live Download

Live Download is a Linux download dashboard with an Android companion. The Linux app runs locally on the PC and can share a private, same-network link with the Android app.

## What it can do

- Show Steam download and install progress, speed, ETA, and Steam library disk use.
- Pause and resume the Steam queue.
- Search Steam games and send an install request to Steam on the Linux PC.
- Download direct HTTP and HTTPS links to `~/Downloads`, with pause, resume, and retry.
- Show total network transfer speed and live disk write speed.
- Pair an Android phone on the same Wi-Fi and receive completion notifications with a chosen Android notification sound.

The dashboard reports Steam activity and downloads started in Live Download. Linux does not expose one shared progress feed for downloads owned by unrelated browsers or programs, so those transfers are not included.

## Install on Linux

Download the latest `.deb` from the **Build packages** GitHub Actions workflow artifact, then install it:

```sh
sudo apt install ./live-download_0.1.0_all.deb
```

Open **Live Download** from the desktop app menu. The package needs Python 3, `xdg-utils`, and Steam for Steam controls.

## Pair Android

1. Start Live Download on Linux and open **Share**.
2. Copy a private pairing link shown there.
3. Open the Android app, paste the link, and tap **Connect to downloads**. Android can also receive the link through the system share menu.
4. Allow notifications and choose a completion sound with **Sound**.

Both devices must be on the same local network, and Live Download must remain open on Linux. The pairing link is a private access key. Share it only with devices you trust.

## Steam controls

Steam needs to be running. The first launch of Live Download enables Steam's local CEF debugging marker. Quit and restart Steam once after installing the app; then queue controls become available. The marker only listens on the Linux PC, not on the network.

Choosing **Install** opens Steam's local install flow for that game. Steam may show its normal install confirmation before downloading. Search and install are sent to Steam on the Linux PC even when the button is clicked from Android.

## Build artifacts

Every push to `main` runs `.github/workflows/build.yml`. It builds:

- `live-download_0.1.0_all.deb` for Linux
- `live-download-android-debug.apk` for Android 8.0 and later

Both are uploaded as downloadable workflow artifacts. The APK is signed with the Android debug key for direct installation; it is not a Play Store release.

Build the Linux package locally with:

```sh
./packaging/build-deb.sh
```

## Local run

```sh
python3 server.py --open
```

The dashboard uses `http://127.0.0.1:8765`. Its network listener and private token are configured for local Wi-Fi access. The token is stored in `~/.config/live-download/lan-access-token` with owner-only permissions.
