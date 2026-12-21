"""Media Desk audio processing and Kodi integration."""
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
# Keep runtime state under the project regardless of the caller's working directory.
DB_DIR = PROJECT_DIR / 'db'
CONFIG_DIR = PROJECT_DIR / 'config'
