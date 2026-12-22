# Product notes

Live Download has a local-first layout. The Linux PC owns the Steam bridge and direct-link queue; Android connects to that PC over the same Wi-Fi. The dashboard uses a dark blue-gray surface, cool blue action color, clear live status, and compact progress rows that fit on a phone.

The Android app adds native pairing, notification controls, and a foreground status watcher. Completion sounds use Android notification channels so the phone's sound picker controls them. The Linux page stays a lightweight static HTML, CSS, and JavaScript client served by a Python standard-library server.

Steam game search uses the public Steam Store search endpoint. Installation is handed to Steam on the Linux PC with its `steam://install/<appid>` link. Steam remains responsible for ownership checks, library selection, and its normal install confirmation.

The private LAN token is generated on the Linux PC and never sent to a cloud service. There is no public relay; phone pairing requires a local network route to the PC.
