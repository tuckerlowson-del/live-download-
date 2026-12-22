# Live Download

Live Download is a native Linux desktop app with an Android companion. The Linux app opens its own desktop window and does not launch a browser. A small local service lets the phone read download progress and control downloads over the same Wi-Fi network.

## Features

- Monitor Steam downloads, install progress, transfer speed, ETA, and library disk use.
- Pause and resume the Steam queue.
- Search Steam games and send an install request to Steam on the Linux PC.
- Download direct HTTP and HTTPS links to `~/Downloads`, with pause, resume, and retry.
- Show network speed, disk usage, and live disk write speed.
- Pair an Android phone with a four-digit code and receive completion notifications with a custom sound.

The app reports Steam downloads and downloads started in Live Download. Linux does not provide one shared progress feed for transfers owned by unrelated browsers and programs.

## Install on Linux

Download `live-download_0.2.0_all.deb` from the [GitHub Releases page](https://github.com/tuckerlowson-del/live-download-/releases/latest), then install it:

```sh
sudo apt install ./live-download_0.2.0_all.deb
```

Open **Live Download** from the desktop app menu. It opens a native window. The package installs Python 3, Tk, and `xdg-utils` dependencies. Steam needs to be running for Steam controls.

## Pair Android

1. Open Live Download on Linux and select **Pair phone**.
2. On Android, enter one network address and the four-digit access code shown on Linux.
3. Allow notifications and choose a sound with **Sound**.

Both devices need to be on the same Wi-Fi network, and Live Download must stay open on Linux. The code changes when Live Download restarts; the Android app saves its paired connection.

## Steam controls

Steam needs to be running. The first launch enables Steam's local CEF debugging marker. Quit and restart Steam once after installing Live Download; then queue controls become available. This marker only listens on the Linux PC.

Choosing **Install** sends the game to Steam on the PC. Steam may show its normal install confirmation first.

## Build

Every push to `main` builds the Linux `.deb` and Android debug APK. The `v0.2.0` release contains both packages. The APK is signed with the Android debug key for sideloading; it is not a Play Store release.

Build the Linux package locally with:

```sh
./packaging/build-deb.sh
```

Run the native desktop app from source with:

```sh
python3 desktop.py
```
