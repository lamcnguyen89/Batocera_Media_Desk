# Media Desk chiptunes

Open Batocera → Music. The File manager button switches back to the existing folder tools. Search looks through titles, filenames, groups and embedded composer names. Groups are the first folder below /userdata/music. Select tracks across searches, then use Save selection to create or extend a playlist. Playlists, favorites and history are shared by everyone signed into this Media Desk instance.

This browser plays a WAV locally. Batocera · Kodi opens a WAV through Kodi JSON-RPC and can replace what is currently playing. Keep the page open for automatic track changes. Play all and the queue use browser memory. Save a queue as a playlist to keep it. Browser audio drives the spectrum display. Kodi does not provide live spectrum data.

## Storage and moving

* The application directory is /userdata/system/media-desk. Keep web/, media_engine/, vendor/ and db/ together. When upgrading an installation with databases in the project root, stop MediaDesk and move the database files and any SQLite sidecar files into db/ before starting the updated service. Keep the TLS key and local .env file private. The service launcher /userdata/system/services/MediaDesk contains the installation path. Update its cd, Python command and process check together when moving the project.
* db/chiptunes.db contains metadata and user state. The index refreshes every 30 minutes, after changes through the file manager, or with Rescan. A new database is indexed on service startup. Files are identified by relative path. Renaming a file gives it a new identity. Restoring a trashed track at its old path restores references to it.
* config/chip-cache/ contains disposable WAVs with roughly 1 GiB of managed space. Kodi authorizes its configured music source. /userdata/kodi/music/.media-desk contains a .nomedia marker and up to two staged WAVs, normally hard links. Do not move this folder outside a Kodi-approved source. Chiptune playlists live in Media Desk, separate from the regular Kodi M3U playlists.
* web/app.py defines the media roots and network allowlist. media_engine/chip.py defines the Kodi staging path. media_engine/kodi.py defines the Kodi profile and RPC address. Native decoders target Linux ARM64. Changing architecture requires compatible replacements. The existing Batocera service runs as root. Decoder subprocesses run as UID 65534 with CPU, memory, time and output limits. Keep access restricted to trusted devices on the home network.
* A scan adds playable candidates based on extension. Some modules lack title, author or length. Unknown lengths are filled on first render. Playback uses one subsong per file. Render limits are 64 MiB input, about 15 minutes of stereo output and 45 seconds of wall time. A module can still fail or render differently from its original player.

## Decoder inventory

Batocera supplies libopenmpt, FFmpeg, FluidSynth with the Roland SC-55 soundfont, and Game Music Emu through libSDL2_mixer_ext. Additional programs and libraries are installed locally, not system-wide.

* ZXTune r5112 linux_arm64 from https://github.com/vitamin-caig/zxtune/releases/tag/r5112. Archive SHA256 de3a4ba0b6fc2f5d8631b92ac1ff9522cc3841cda341d2f47d0698c2f00b2ecb.
* AdPlay and dependencies from Debian trixie ARM64. See media_engine/decoders/ad/usr/share/doc for package copyright information.
* HivelyTracker hvl2wav 1.9+git20221114+ds from Debian. Compiled with Zig 0.13.0 cc targeting aarch64-linux-gnu.2.35 with -O2 -D_BIG_ENDIAN_ -fcommon and -lm as specified for the Linux renderer.
* SC68 from https://github.com/DeaDBeeF-Player/deadbeef/tree/master/plugins/sc68. The Python wrapper loads the library and its Replay/ resources from the decoder working directory.
* SoundMon based on https://github.com/arnaud-neny/rePlayer/tree/main/source/Replays/SoundMon/BSPlay with local compatibility headers and a PCM renderer. Local source archives and the build scripts for these native builds are in media_engine/decoder-sources/. The scripts reference temporary compiler and header locations from the build and are not needed at runtime.

Run python3 tests/test_chips.py from this directory for isolated database, rendering, access checks, playlist, seek and simulated Kodi tests. The tests expect Batocera music with at least one XM file.
