"""Entry point for the frozen desktop application and its isolated map worker."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if sys.argv[1:2] == ["--overture"]:
        from overturemaps.cli import cli

        cli(args=sys.argv[2:], prog_name="overturemaps")
    else:
        from grazetrace.workbench import main

        main()
