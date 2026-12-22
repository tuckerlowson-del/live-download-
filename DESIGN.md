# Live Download design notes

The Linux app is a native desktop window built with Tk. It shows Steam and HTTP download progress, transfer speed, disk use, and controls without opening a browser. Its small local HTTP service provides the same status and control data to the Android companion.

Android pairing uses a four-digit code for initial access. The service throttles repeated incorrect guesses; after pairing, Android stores the private connection token for its normal status requests.

The interface uses a dark blue-gray surface, cool blue action color, clear live status, and compact progress rows that fit in a desktop window and on a phone.
