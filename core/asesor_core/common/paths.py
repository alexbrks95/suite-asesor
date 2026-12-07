"""Paths to the project folders (configuration and example data).

The package is installed in editable mode from `core/`, so the project root is three
levels above this file: core/asesor_core/common/paths.py.
"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = PROJECT_ROOT / "config"
EXAMPLES_DIR = PROJECT_ROOT / "data" / "examples"
AUDIT_DIR = PROJECT_ROOT / "var" / "audit"  # generated at run time; git-ignored
