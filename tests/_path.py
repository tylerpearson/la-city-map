"""Put pipeline/ on sys.path, as pipeline/build.py does, so tests import modules by name."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
