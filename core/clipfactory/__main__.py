import sys

if len(sys.argv) > 1 and sys.argv[1] == "worker":
    from .worker import main as worker_main

    sys.exit(worker_main())

from .main import run  # noqa: E402

run()
