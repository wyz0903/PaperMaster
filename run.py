"""Packaged application entry point."""
from papermaster.__main__ import main

if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    import sys
    if sys.argv[1:2] == ["--setup-user"]:
        from pathlib import Path
        from papermaster.setup_user import configure
        configure(Path(sys.executable), sys.argv[2] == "install", "codex" in sys.argv, "claude" in sys.argv,
                  upgrading=sys.argv[2] == "upgrade")
    else:
        main()
