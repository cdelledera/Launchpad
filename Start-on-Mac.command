#!/bin/sh
cd "$(dirname "$0")" || exit 1
PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
export PATH
for py in .venv/bin/python python3.12 python3 python3.13 python3.11 python3.10; do
    if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        exec "$py" start_local.py
    fi
done
echo "Install Python 3.12 from https://www.python.org/downloads/ and reopen this launcher."
printf 'Press Return to close. '
read -r answer
exit 1
