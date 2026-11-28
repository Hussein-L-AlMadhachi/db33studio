"""Support `python -m db33studio` as an equivalent of the `db33studio` script."""

from .main import main

if __name__ == "__main__":
    raise SystemExit(main())
