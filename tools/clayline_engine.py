"""Frozen-process entry point for Clayline's managed desktop engine."""

import sys

if __name__ == "__main__":
    if sys.argv[1:2] == ["studio"]:
        from clayline.studio_cli import main
    else:
        from clayline.desktop_server import main

    raise SystemExit(main())
