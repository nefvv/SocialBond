#!/usr/bin/env python3
"""SocialBond launcher.

    python3 run.py

Runs in demo mode by default (no credentials needed). To go live, set
SOCIALBOND_DEMO=0 and the per-platform OAuth credentials (see README).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from server.app import run  # noqa: E402

if __name__ == "__main__":
    run()
