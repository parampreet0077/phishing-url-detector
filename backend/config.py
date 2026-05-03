"""Shared filesystem and environment configuration for PhishGuard."""

from pathlib import Path
import os


BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
DATABASE_DIR = PROJECT_ROOT / "database"

TEMPLATE_DIR = FRONTEND_DIR / "templates"
STATIC_DIR = FRONTEND_DIR / "static"


def _path_from_env(name: str, default: Path) -> Path:
    value = os.getenv(name)
    if not value:
        return default
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


MODEL_PATH = _path_from_env(
    "PHISHGUARD_MODEL_PATH", BACKEND_DIR / "models" / "phishguard_model.pkl"
)
DATASET_PATH = _path_from_env("PHISHGUARD_DATASET_PATH", DATABASE_DIR / "dataset.csv")
SCAN_LOG_PATH = _path_from_env("PHISHGUARD_SCAN_LOG_PATH", DATABASE_DIR / "scan_log.csv")
CONTACT_FILE = _path_from_env("PHISHGUARD_CONTACT_FILE", BACKEND_DIR / "contact.json")

SECRET_KEY = os.getenv("PHISHGUARD_SECRET_KEY", "change-this-secret-key")
ADMIN_USER = os.getenv("PHISHGUARD_ADMIN_USER", "param")
ADMIN_PASS = os.getenv("PHISHGUARD_ADMIN_PASS", "param4400")
