#!/usr/bin/env python3
"""Read-only PostgreSQL/PostGIS schema inspector for CriticalLink RSS-to-PostGIS Gateway.

Run this BEFORE applying any migration to verify existing tables, PostGIS availability,
and whether a suitable observations table already exists.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running directly as `python scripts/inspect_schema.py`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import GatewaySettings
from app.db import DatabaseUnavailableError, PostgresObservationRepository


def main() -> int:
    settings = GatewaySettings.from_env()
    repo = PostgresObservationRepository(settings)

    try:
        report = repo.inspect_schema()
    except DatabaseUnavailableError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
