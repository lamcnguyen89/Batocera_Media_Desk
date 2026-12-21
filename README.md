# Batocera_Media_Desk
Flask WebUI for handling Batocera functions through a web browser

## Project layout

- `web/app.py` starts Flask. The Batocera service runs this file from the installed project.
- `web/index.html` and `web/static/` contain the interface served at `/` and `/static/`.
- `media_engine/` contains `chip.py`, `songs.py`, `kodi.py`, the native decoders and their source archives.
- `file_manager/` and `config/` are reserved for future work.
- `tests/` contains the standalone test scripts.
- `services/MediaDesk` is the Batocera launcher. Deploy it with the new folder layout.

Run the tests from the project root on Batocera, each in its own Python process. They use the device's media libraries and expect Kodi to be running.

~~~bash
python3 tests/test.py
python3 tests/test_books.py
python3 tests/test_chips.py
python3 tests/test_songs.py
~~~
