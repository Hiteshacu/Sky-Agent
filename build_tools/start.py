import sys

if __name__ == "__main__":
    if len(sys.argv) == 1:
        from skyagent import guard

        sys.exit(guard.watch())
    from skyagent.__main__ import main

    sys.exit(main())
