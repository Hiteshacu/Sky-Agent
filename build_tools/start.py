import sys

if __name__ == "__main__":
    if len(sys.argv) == 1:
        from skyagent import guard

        sys.exit(guard.watch())
    if sys.argv[1:] == ["--read-pictures"]:
        from skyagent import reader

        sys.exit(reader.serve())
    from skyagent.__main__ import main

    sys.exit(main())
