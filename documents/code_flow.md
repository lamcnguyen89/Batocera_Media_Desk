# Media Desk code flow

Media Desk runs on the Batocera device. A browser connects to the Flask app over HTTP. Media Desk reads Batocera’s media folders and sends playback commands to Kodi through its separate JSON-RPC web server.

```mermaid
flowchart LR
    Installer["scripts/install_media_desk.sh"] -->|"Installs"| Launcher["/userdata/system/services/MediaDesk"]
    Installer -->|"Creates if missing"| Settings["Project .env"]
    Service["Batocera services"] -->|"Starts"| Launcher
    Launcher --> App["web/app.py · Flask and Cheroot"]
    Settings -->|"Read at startup"| App
    Browser["Browser · index.html and chips.js"] <-->|"HTTP"| App
    App --> Files["Batocera media folders"]
    App --> Catalog["SQLite catalogs and local settings"]
    App <-->|"JSON-RPC"| Kodi["Kodi"]
    Files --> Decoder["Chiptune decoder"]
    Decoder --> WAV["Rendered WAV cache"]
    WAV --> App
    WAV --> Stage["Kodi-approved staging folder"]
    Stage --> Kodi
```

## Startup and configuration

1. [scripts/install_media_desk.sh](../scripts/install_media_desk.sh) copies [.env.example](../.env.example) to the project’s `.env` with owner-only permissions when the file is missing. It preserves an existing `.env` and installs [services/MediaDesk](../services/MediaDesk) as `/userdata/system/services/MediaDesk` by default.
2. The installer prints the valid HTTP address from `MEDIA_DESK_PUBLIC_URL` in `.env`, or points to that setting if it cannot display an address. It tells the operator to check `MEDIA_DESK_PASSWORD` in `.env` if sign-in is required and keeps the password value out of the terminal output. The [README](../README.md#install-on-batocera) covers editing `.env`, enabling the service and starting it.
3. Batocera calls the installed launcher to start, stop or check the service. The launcher points at `/userdata/system/media-desk-repo`, records the server PID in `/var/run/MediaDesk.pid` and appends stdout and stderr to `logs/server.log`.
4. [web/app.py](../web/app.py) sets the project working directory, loads dependencies from `vendor/` and registers the Flask routes. [media_engine/settings.py](../media_engine/settings.py) parses the project’s `.env` as `KEY=value` data. At runtime, process environment variables take precedence, followed by `.env` values and then defaults in code. Relative folder settings resolve from the project directory.
5. Cheroot listens on `MEDIA_DESK_BIND_HOST` and `MEDIA_DESK_PORT`. When configured, `MEDIA_DESK_PUBLIC_URL` appears in the startup log and as the home page’s canonical URL. Restart the service to reload `.env`.

## Requests and sign-in

The Flask request guard checks the client address against `MEDIA_DESK_ALLOWED_NETWORKS` and requires `X-Desk: 1` for POST requests. When `MEDIA_DESK_PASSWORD` is set, protected routes require a signed-in browser session. `POST /login` verifies the password and opens the session, and `POST /logout` clears it.

On page load, [web/index.html](../web/index.html) calls `GET /status` to decide whether to show the sign-in form or load the active tab. Once the interface opens, it polls `/status` for playback and Kodi availability. The file manager remains available when Kodi is offline. With password sign-in enabled, the power dialog asks for the password again and calls `POST /power/<action>`. Launching Kodi uses Batocera's local launcher with EmulationStation's display environment. Exit, shutdown and restart use Kodi's JSON-RPC API.

## Browser navigation and catalogs

[web/index.html](../web/index.html) contains the page, shared styles and main browser controller. Flask renders the tab title and page header from `Project_Title`. Music and Audiobooks use `/songs`, and Movies uses `/library`. Under Batocera Music, the browser switches between file management and the Chiptunes view. [web/static/chips.js](../web/static/chips.js) loads `/chips`, and [web/static/chips.css](../web/static/chips.css) styles that view and its playback dock.

- [media_engine/songs.py](../media_engine/songs.py) reads audio tags with Mutagen and parses M3U playlists from both the selected library root and Kodi’s music-playlist directory. The catalog uses paths relative to the selected media root. M3U track order and repeated entries are retained. New playlists are written under the selected library root.
- [media_engine/catalog.py](../media_engine/catalog.py) stores library snapshots in `db/media-library.db`. A request can reuse a snapshot for the same section, view and source folders. A first visit, a Refresh request or a relevant file change can trigger a fresh scan. Tag caches in `config/tags.json` and `config/book-tags.json` let a scan reuse metadata if a file’s size and timestamp match.
- The browser sorts and filters the audio lists, then mounts the rows around the visible viewport. Music and Audiobooks save their sort settings to `config/song-sorting.json`. Playback uses the order of the filtered list or playlist the user is viewing.

## File management

- The browser sends browsing and file changes through `POST /files`. `GET /download` serves an attachment from a named media root. Both routes use the configured roots and validate relative paths.
- The browser uploads selected files one at a time and shows transfer progress while it waits for the server to confirm each save. The server stages each upload in the destination directory, checks the received length and publishes the completed file under its final name.
- Copy and Cut store a source in the browser until Paste sends it with the destination to the server. The server stages copies and cross-filesystem moves. Deleting a file moves it into the root’s `.desk-trash/` with its original relative path so Restore can return it.
- File changes in Music, Audiobooks or Movies invalidate the affected library catalog. File changes in Batocera Music request a chiptune rescan.

## Kodi playback for Music, Audiobooks and Movies

1. Clicking a song or chapter sends the library name, displayed track list and selected position to `POST /control` with `op=play-list`. The server resolves each playable file under the library root and adjusts the selected position if earlier files have gone missing.
2. Media Desk loads a small window around the selected track into Kodi’s audio playlist and starts playback at the selected position. A background worker appends the rest in size-limited JSON-RPC batches. Before appending, it checks that Kodi still has the expected queue. This keeps a replaced queue from receiving tracks from an older request.
3. Kodi advances through its playlist. For an ordered list, Media Desk can rebuild the window around an earlier track if the browser’s Previous button reaches its beginning. Shuffle configures Kodi’s shuffle and repeat modes, and Media Desk saves the setting in `config/audio-shuffle.json`. Movies use a separate single-file or queue action in the same control route.
4. [media_engine/kodi.py](../media_engine/kodi.py) reads the Kodi web-server credentials from the configured profile’s `guisettings.xml` and sends authenticated JSON-RPC requests to `KODI_RPC_URL`. The browser polls `/status` for playback position, volume and the current track. It uses the library-relative track path reported by the server to highlight the playing row.

## Chiptune indexing and playback

1. [media_engine/chip.py](../media_engine/chip.py) indexes the configured Batocera Music root and stores track metadata, favorites, play counts, history and playlists in `db/chiptunes.db`. Its worker runs on an initial scan when needed, on Rescan, after file-manager changes and at periodic intervals. A scan keeps stable track IDs for the same relative paths and marks missing tracks inactive.
2. A play request or `POST /chips/<id>/prepare` resolves a track ID and checks that the source file still matches its indexed fingerprint. If a rendered WAV is available in `config/chip-cache/`, Media Desk reuses it. Otherwise the server selects a format-specific decoder and runs it in a temporary workspace with resource limits. The Python wrappers and native binaries live under `media_engine/decoders/`.
3. **This browser** streams the WAV from `/chips/<id>/audio` to the browser’s audio element. **Batocera · Kodi** calls `/chips/<id>/kodi`, which stages the WAV under `/userdata/kodi/music/.media-desk/` and tells Kodi to play it. The staging folder is inside Kodi’s music source, and its `.nomedia` marker keeps temporary WAVs out of normal library scans.
4. The Chiptunes browser controller holds the queue, shuffle and repeat state. It advances on the browser audio element’s end event or by observing Kodi’s playback status for the staged WAV. Keep the page open to advance the Chiptunes queue automatically. Saved chiptune playlists, favorites and play history live in SQLite and can be used by other browsers on the same installation.

See [CHiPTUNES.md](CHiPTUNES.md) for the decoder inventory and device-specific storage details.

## Where to look

| Question | Start here |
| --- | --- |
| Which code handles a browser action? | [web/index.html](../web/index.html) or [web/static/chips.js](../web/static/chips.js), then the matching route in the server |
| Why can I see a file in the file manager but not in Kodi? | Check the configured media roots, the relevant catalog scan and Kodi’s own source configuration |
| Where does installation create the service and its configuration? | [Installer](../scripts/install_media_desk.sh), [launcher](../services/MediaDesk) and [README configuration](../README.md#configuration) |
| Where are service errors recorded? | `logs/server.log` |
| Which storage contains shared chiptune playlists and favorites? | `db/chiptunes.db` |
| Where are local preferences and caches stored? | `config/`, including sort, shuffle, tags and temporary rendered audio |
| What exercises these flows? | The standalone scripts in [tests/](../tests), including audio catalog and playlist checks, file and playback routes, and chiptune rendering and streaming |
