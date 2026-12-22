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

## Set up GitHub on Batocera

Use this section if you want to clone Media Desk directly onto Batocera and pull updates later. If you already have a copy of the project, put it in `/userdata/system/media-desk-repo` and continue to [Install on Batocera](#install-on-batocera).

1. From a terminal on your computer, connect to Batocera. If `batocera.local` does not resolve, use the device’s IP address from Batocera’s network settings.

   ```bash
   ssh root@batocera.local
   ```

2. In that SSH session, run `git --version` to check that Git is available on Batocera. If the command is missing, see [Git command not found](documents/GitHub-Setup-on-Batocera.md#git-command-not-found) for the ARM64 setup used by this project.

3. Give Batocera access to the GitHub repository. On a first setup, create a dedicated SSH key on Batocera with `dropbearkey`, register its public key as a deploy key in the GitHub repository, and test the connection. Read-only access is enough to clone and pull updates. If you cannot add a deploy key, ask the repository owner to register it or copy a checkout from a computer that already has access. Follow the commands in [First-time GitHub setup](documents/GitHub-Setup-on-Batocera.md#first-time-setup).

4. Once GitHub recognizes the key, run the following on Batocera if `/userdata/system/media-desk-repo` does not already exist. This command uses the key path from the setup guide.

   ```bash
   cd /userdata/system
   git clone -c core.sshCommand='ssh -i /userdata/system/.ssh/media_desk' \
     -c ssh.variant=dropbear -c protocol.version=0 \
     git@github.com:lamcnguyen89/Batocera_Media_Desk.git media-desk-repo
   ```

## Install on Batocera

1. Make sure the project is available at `/userdata/system/media-desk-repo` on the Batocera device. If you choose another location, update `project_dir` in `services/MediaDesk` before running the installer. To clone directly onto the device, see [Set up GitHub on Batocera](#set-up-github-on-batocera).

2. Open a terminal on the Batocera device and run the installer from the project directory.

   ```bash
   cd /userdata/system/media-desk-repo
   ./scripts/install_media_desk.sh
   ```

   The installer places the launcher at `/userdata/system/services/MediaDesk`, copies [`.env.example`](.env.example) to `.env` if needed, and sets up a [virtual display for Kodi](#playback-without-a-monitor) on Batocera installations that use Labwc. Reinstalling preserves an existing `.env` and any Labwc fallback setting. The terminal shows the browser URL if it is already configured.

3. Edit `.env` in the project directory. Set the browser URL, your sign-in password, and the folders that contain your media. If your network uses a different subnet, update `MEDIA_DESK_ALLOWED_NETWORKS` as well. See [Configuration](#configuration) for the settings and defaults.

4. Enable and start the service.

   ```bash
   batocera-services enable MediaDesk
   batocera-services start MediaDesk
   ```

5. From a device on an allowed network, open the address in `MEDIA_DESK_PUBLIC_URL`, such as `http://batocera.local:8743`. If prompted, sign in with the password you set in `MEDIA_DESK_PASSWORD`.

After editing `.env`, apply the changes with `batocera-services restart MediaDesk`. If the app fails to start, check `logs/server.log` in the project directory. If the browser receives HTTP 403 when opening the page, check whether its IP address falls within `MEDIA_DESK_ALLOWED_NETWORKS`.

## Configuration

Use one `KEY=value` setting per line in `.env`. Quote values containing spaces or `#`, for example `MEDIA_DESK_MUSIC_DIR='/userdata/kodi/My Music'`. Media Desk reads the file at startup. Variables set in the service's process environment take precedence.

### Web interface and sign-in

| Setting | Example or default | What to set |
| --- | --- | --- |
| `MEDIA_DESK_PUBLIC_URL` | `http://batocera.local:8743` | The HTTP address you open in your browser. Use a hostname that resolves on your network or the Batocera device's LAN IP address, such as `http://192.168.1.42:8743`. Include the port if it differs from HTTP's default of 80. |
| `MEDIA_DESK_BIND_HOST` | `0.0.0.0` | The interface the server listens on. The default listens on all IPv4 interfaces. |
| `MEDIA_DESK_PORT` | `8743` | The port the server listens on. For a direct connection, use the same port in `MEDIA_DESK_PUBLIC_URL`. |
| `MEDIA_DESK_ALLOWED_NETWORKS` | `192.168.1.0/24,127.0.0.1/32` | A comma-separated list of client networks in CIDR notation. If your LAN uses `192.168.0.x` with a `/24` subnet, use `192.168.0.0/24,127.0.0.1/32`. |
| `MEDIA_DESK_PASSWORD` | `MEDIA_DESK_PASSWORD='your chosen password'` | Replace the example with your own password. Leave the value empty to allow access from approved networks without a sign-in prompt. |
| `Project_Title` | `"Media Desk"` | The title displayed in the browser tab and page header. |

Keep your actual password in `.env`. HTTP carries sign-in and session traffic without encryption, so use Media Desk on a trusted network.

When sign-in is enabled, the power button next to **Sign out** offers **Launch Batocera**, **Launch Kodi Media Library**, **Power off System**, and **Restart System**. Each action asks for your sign-in password again. **Launch Kodi Media Library** starts Kodi on the Batocera display from EmulationStation. Exit any running game first. The other actions are sent to the running Kodi instance.

When upgrading from HTTPS, change `MEDIA_DESK_PUBLIC_URL` to start with `http://`, remove `MEDIA_DESK_TLS_CERT` and `MEDIA_DESK_TLS_KEY` from `.env`, and restart Media Desk.

### Media folders

Set each path to the corresponding folder on the Batocera device. Use absolute paths for media elsewhere on the device or on a mounted drive. Relative paths are resolved from the project directory. The service needs read access to browse a folder and write access to manage its files.

| Setting | Default path | Used for |
| --- | --- | --- |
| `MEDIA_DESK_MUSIC_DIR` | `/userdata/kodi/music/Music` | Music library |
| `MEDIA_DESK_AUDIOBOOKS_DIR` | `/userdata/kodi/music/AudioBooks` | Audiobook library |
| `MEDIA_DESK_MOVIES_DIR` | `/userdata/kodi/movies` | Movie library |
| `MEDIA_DESK_ROMS_DIR` | `/userdata/roms` | ROM file management |
| `MEDIA_DESK_BATOCERA_MUSIC_DIR` | `/userdata/music` | Batocera Music file management and chiptune scanning |
| `MEDIA_DESK_BIOS_DIR` | `/userdata/bios` | BIOS file management |

### Kodi playback

For playback through Kodi, enable Kodi's web server and configure Kodi's media sources to include the folders you want it to play from. Media Desk reads Kodi's web-server credentials from `guisettings.xml` in the configured profile folder.

| Setting | Default | What to set |
| --- | --- | --- |
| `KODI_RPC_URL` | `http://127.0.0.1:8080/jsonrpc` | Kodi's JSON-RPC endpoint. Update the port if Kodi's web server uses a different one. |
| `KODI_PROFILE_DIR` | `/userdata/system/.kodi/userdata` | The Kodi profile folder containing `guisettings.xml`. |

#### Playback without a monitor

Kodi's Wayland interface needs a display output before it can start its web server. On Batocera 43 builds using Labwc, `install_media_desk.sh` adds the following setting in `/userdata/system/.config/labwc/environment.d/50-media-desk.env` and reloads Labwc if it is running.

```ini
LABWC_FALLBACK_OUTPUT=NOOP-MediaDesk
```

Labwc creates the virtual output when no physical display is active. If EmulationStation stalled during a boot without a screen, reboot once after installing so it can start with the virtual display. Then choose **Launch Kodi Media Library** in Media Desk and use a non-HDMI audio output, such as a DAC or USB speakers. See the [Labwc fallback output example](https://github.com/labwc/labwc/blob/master/docs/environment).

## Library behavior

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
