# Batocera_Media_Desk
A Flask web interface for browsing Batocera media, managing playlists and playing music, audiobooks, movies and chiptunes through Kodi. Chiptunes can also play directly in the browser.

See [Code flow](documents/code_flow.md) for the application lifecycle, browser routes, storage and Batocera/Kodi integration. See [Chiptunes](documents/CHiPTUNES.md) for decoder and playback details.

## Project layout

- `web/app.py` starts Flask. The Batocera service runs this file from the installed project.
- `web/index.html` and `web/static/` contain the interface served at `/` and `/static/`.
- `media_engine/` contains `chip.py`, `songs.py`, `kodi.py`, the native decoders and their source archives.
- `db/` holds the SQLite library snapshots and chiptune index.
- `config/` stores local settings, audio tag caches, and the rendered chiptune cache.
- `logs/server.log` receives Media Desk service output.
- `file_manager/` is reserved for future work.
- `tests/` contains the standalone test scripts.
- `services/MediaDesk` is the Batocera launcher.
- `scripts/install_media_desk.sh` installs the launcher in `/userdata/system/services/`.

## Run on Batocera

The launcher expects the project at `/userdata/system/media-desk-repo`. If you install it elsewhere, update `project_dir` in `services/MediaDesk` before installing the launcher. Configure `.env` and run these commands from the project root.

```bash
./scripts/install_media_desk.sh
batocera-services enable MediaDesk
batocera-services start MediaDesk
```

Use `batocera-services restart MediaDesk` to restart a running service and check `logs/server.log` if startup fails. Kodi playback uses Kodi’s web server and its configured media sources.

## Configuration

The installer copies `.env.example` to `.env` in the project root if `.env` is missing. Edit `.env` for your installation. The app reads it on startup, and process environment variables take precedence. Use quotes around paths with spaces. Restart Media Desk after changing the file.

Set `Project_Title="Media Desk"` in `.env` to customize the browser tab title and page header. The default title is Media Desk.

Set `MEDIA_DESK_PASSWORD` in your local `.env` to require sign-in. For example, `MEDIA_DESK_PASSWORD='your chosen password'`. Leave it blank to open Media Desk directly from an allowed network.

When sign-in is enabled, the power button next to **Sign out** offers **Exit to Batocera**, **Power off System**, and **Restart System**. Each action requires your sign-in password again and uses the running Kodi instance to carry out the request.

Open [http://batocera.local:8743](http://batocera.local:8743) on a client that resolves Batocera's local hostname. Set `MEDIA_DESK_PUBLIC_URL` to the HTTP address your users will open. It appears in the startup log and the home page's canonical link. For a custom hostname, add a local DNS record. `MEDIA_DESK_BIND_HOST` and `MEDIA_DESK_PORT` configure the server listener separately.

When upgrading from HTTPS, change `MEDIA_DESK_PUBLIC_URL` to start with `http://`, remove `MEDIA_DESK_TLS_CERT` and `MEDIA_DESK_TLS_KEY` from `.env`, and restart Media Desk. HTTP carries sign-in and session traffic without encryption, so restrict access to a trusted network.

Music, Audiobooks and Movies are indexed on first use and load from `db/media-library.db` on later visits and restarts. File and playlist changes made in Media Desk invalidate the affected catalog. Use **Refresh** in a library to pick up changes made outside the app. Chiptunes uses `db/chiptunes.db` and continues to refresh in the background.

Sorting the Music or Audiobooks library saves its column order and direction to `config/song-sorting.json`. Each library has its own preference, shared by browsers using the same Media Desk installation.

The main player's Shuffle button stays on until you toggle it off. Media Desk saves the setting in `config/audio-shuffle.json`.

## Tests

Run the tests from the project root on Batocera, each in its own Python process. They use the device's media libraries and expect Kodi to be running.

~~~bash
python3 tests/test.py
python3 tests/test_books.py
python3 tests/test_chips.py
python3 tests/test_songs.py
~~~
