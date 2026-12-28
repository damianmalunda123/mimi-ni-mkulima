import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "Backend"))

from main import app
