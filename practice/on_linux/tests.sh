#!/bin/bash
# All tests in a Linux cloud session, in about half a minute:   bash practice/on_linux/tests.sh
# One thing with the stand-in for Windows:                      bash practice/on_linux/tests.sh practice/check_pages.py bus
# Four tests need real Windows and are named at the end. The workflow "Tests" on GitHub runs them too.
cd "$(dirname "$0")/../.." || exit 1
if [ ! -x .venv/bin/python ]; then
    python3.13 -m venv .venv && grep -vE "^(comtypes|msvc-runtime|uiautomation|winrt)" requirements.txt > .venv/linux.txt \
        && .venv/bin/pip install -q -r .venv/linux.txt -r server/requirements.txt mypy || { rm -rf .venv; exit 1; }
fi
export PYTHONPATH="$PWD/practice/on_linux" PYTHONDONTWRITEBYTECODE=1
[ -x /opt/pw-browsers/chromium ] && export SKY_BROWSER="${SKY_BROWSER:-/opt/pw-browsers/chromium}"
[ $# -gt 0 ] && exec .venv/bin/python "$@"
out=$(mktemp -d); trap 'rm -rf "$out"' EXIT
{ ls tests/test_*.py | sed 's#/#.#; s#\.py$##'; echo server.tests.test_server; } | xargs -P4 -I{} sh -c ".venv/bin/python -m unittest {} > $out/{} 2>&1"
.venv/bin/mypy --platform win32 --python-version 3.13 --ignore-missing-imports skyagent | tail -20
known='test_speech|test_it_tells_what_it_sees|test_code_for_this_pc|test_words_are_read_from_a_picture'
cat "$out"/* | grep -E "^Ran" | awk '{n += $2} END {print n " tests"}'
new=$(cat "$out"/* | grep -E "^(ERROR|FAIL):" | grep -vE "$known")
echo "Not possible on Linux:"; cat "$out"/* | grep -E "^(ERROR|FAIL):" | grep -E "$known"
[ -z "$new" ] && [ "$(grep -LE '^Ran' "$out"/* | wc -l)" = 0 ] && echo "Everything else passes" || { echo "Failed:"; echo "$new"; grep -LE '^Ran' "$out"/*; cat "$out"/* | awk '/^(=+$|Ran )/ {show = 0} /^(ERROR|FAIL):/ {show = $0 !~ /'"$known"'/} show'; exit 1; }
