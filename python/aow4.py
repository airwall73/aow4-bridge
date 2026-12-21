#!/usr/bin/env python3
"""AoW4 agent CLI. Run from any directory."""

from pathlib import Path
import sys

if __name__ == "__main__":
    # Only an explicitly installed, project-local dependency directory is added.
    deps = Path(__file__).resolve().parents[1] / "pydeps"
    if deps.is_dir():
        sys.path.insert(0, str(deps))
    from aow4_agent.cli import main
    raise SystemExit(main())
