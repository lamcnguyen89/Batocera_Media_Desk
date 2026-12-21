# Batocera_Media_Desk
Flask WebUI for handling Batocera functions through a web browser

## Project layout

- `web/app.py` starts Flask. The Batocera service runs this file from the installed project.
- `web/index.html` and `web/static/` contain the interface served at `/` and `/static/`.
- `media_engine/` contains `chip.py`, `songs.py`, `kodi.py`, the native decoders and their source archives.
- `config/` stores local settings, audio tag caches, and the rendered chiptune cache.
- `logs/server.log` receives Media Desk service output.
- `file_manager/` is reserved for future work.
- `tests/` contains the standalone test scripts.
- `services/MediaDesk` is the Batocera launcher.
- `scripts/install_media_desk.sh` installs the launcher in `/userdata/system/services/`.

After deploying the app to `/userdata/system/media-desk` with the layout above, run `./scripts/install_media_desk.sh` to install or update the service launcher. Then enable it with `batocera-services enable MediaDesk`.

## Configuration

Copy `.env.example` to `.env` in the project root and edit values for your installation. The app reads it on startup, and process environment variables take precedence. Use quotes around paths with spaces. Restart Media Desk after changing the file.

Set `MEDIA_DESK_PASSWORD` in your local `.env` to require sign-in. For example, `MEDIA_DESK_PASSWORD='your chosen password'`. Leave it blank to open Media Desk directly from an allowed network.

Open [https://batocera.local:8743](https://batocera.local:8743) on a client that resolves Batocera's local hostname. Set `MEDIA_DESK_PUBLIC_URL` to the HTTPS address your users will open. It appears in the startup log and the home page's canonical link. For a custom hostname, add a local DNS record and use a TLS certificate that includes that hostname and is trusted by your clients. `MEDIA_DESK_BIND_HOST` and `MEDIA_DESK_PORT` configure the server listener separately.

Music, Audiobooks and Movies are indexed on first use and load from `db/media-library.db` on later visits and restarts. File and playlist changes made in Media Desk invalidate the affected catalog. Use **Refresh** in a library to pick up changes made outside the app. Chiptunes uses `db/chiptunes.db` and continues to refresh in the background.

Sorting the Music or Audiobooks library saves its column order and direction to `config/song-sorting.json`. Each library has its own preference, shared by browsers using the same Media Desk installation.

The main player's Shuffle button stays on until you toggle it off. Media Desk saves the setting in `config/audio-shuffle.json`.

Run the tests from the project root on Batocera, each in its own Python process. They use the device's media libraries and expect Kodi to be running.

~~~bash
python3 tests/test.py
python3 tests/test_books.py
python3 tests/test_chips.py
python3 tests/test_songs.py
~~~
