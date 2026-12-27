"""Lets the tests in this folder import the app, which is one folder up."""
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parent.parent
sys.path.insert(1, str(HOME))
