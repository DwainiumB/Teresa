"""Lets the tests in this folder import the app, which is in the teresa folder next to this one."""
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parent.parent
CODE = HOME / 'teresa'
sys.path.insert(1, str(CODE))
