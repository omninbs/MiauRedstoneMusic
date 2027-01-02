"""Compatibility namespace for the former Paper CLI and Python imports."""
from pathlib import Path
__path__.append(str(Path(__file__).resolve().parent.parent / 'paper_lab'))
