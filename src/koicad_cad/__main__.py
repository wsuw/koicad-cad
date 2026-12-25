"""Allow invoking ``python -m koicad_cad`` directly."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
