# Sky Agent

A Windows voice and text agent (Python 3.13). **Read [HANDOVER.md](HANDOVER.md) before changing anything**: state, open work, decisions of the owner, safety rules.

- It runs only on Windows (`ctypes.windll`, UI Automation, WinRT). In a Linux cloud session use the stand-in for Windows: `bash practice/on_linux/tests.sh` runs all tests and mypy in half a minute, `bash practice/on_linux/tests.sh <script> …` runs one script. It proves nothing about real windows, so also push to a branch and read the result of the GitHub workflow "Tests".
- Tests: `python -m unittest discover -t . -s tests` and `python -m unittest discover -t . -s server/tests`. They never click, send, start a program or ask an AI; keep it so.
- General solutions only. No rules for one single task, site or sentence.
- This repository is public: no keys, no `data/`, no real names, addresses, chats or recordings. Use names like "Maple Leaf" and `maple@example.com` in tests.
- Write to the owner in simple, plain English. Never claim a result that was not measured.
- After a piece of work, update the parts "Where it stopped" and "Next steps" of HANDOVER.md.
