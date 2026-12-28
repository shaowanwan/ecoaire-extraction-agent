"""Explicit input dataset and independent output locations."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
DATASET_ROOT = Path(os.environ.get("ECOAIRE_DATASET_ROOT", PROJECT_ROOT)).expanduser().resolve()
RUNS_DIR = PROJECT_ROOT / "data" / "agent_runs"
