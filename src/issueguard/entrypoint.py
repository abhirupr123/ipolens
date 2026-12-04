"""Container entrypoint: migrate, then run the API or the worker."""

import os
import sys

from issueguard.bootstrap import prepare_database
from issueguard.config import get_settings
from issueguard.logging_config import setup_logging


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    mode = args[0] if args else "api"
    settings = get_settings()
    if mode == "api":
        prepare_database(settings)
        os.environ["ISSUEGUARD_SKIP_MIGRATIONS"] = "1"
        setup_logging(settings)
        import uvicorn

        uvicorn.run(
            "issueguard.main:app",
            host="0.0.0.0",
            port=settings.port,
            factory=False,
        )
    elif mode == "worker":
        prepare_database(settings)
        setup_logging(settings)
        from issueguard.worker import run_forever

        run_forever(settings)
    else:
        raise SystemExit(f"unknown mode {mode!r}; expected api or worker")


if __name__ == "__main__":
    main()
