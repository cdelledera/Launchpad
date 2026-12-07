"""Start this extracted group build with its own Python environment and local data."""
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def main():
    if sys.version_info < (3, 10):
        print("Install Python 3.12 from python.org, then start Launchpad again.", file=sys.stderr)
        return 1

    os.chdir(ROOT)
    venv = ROOT / ".venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        print("Setting up Python in the extracted Launchpad folder...", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)

    requirements = ROOT / "requirements.txt"
    version = hashlib.sha256(requirements.read_bytes()).hexdigest()
    stamp = venv / ".launchpad-requirements"
    if not stamp.is_file() or stamp.read_text().strip() != version:
        print("Installing the project packages. The first launch needs internet access.", flush=True)
        subprocess.run([str(python), "-m", "pip", "--disable-pip-version-check",
                        "install", "-r", str(requirements)], check=True)
        stamp.write_text(version)

    port = 8800
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            port = 0
            print("Port 8800 is busy. Open the local address printed below.", flush=True)

    env = os.environ.copy()
    env.update(LAUNCHPAD_DATA=str(ROOT / ".private"), DATABASE_URL="", LAUNCHPAD_ORIGIN="",
               LAUNCHPAD_ENV_FILE=str(ROOT / ".env"), LAUNCHPAD_REQUIRE_CREDITS="0",
               LAUNCHPAD_EXPORT_BUCKET="")
    print("Keep this window open while testing. Press Control+C here to stop.", flush=True)
    return subprocess.call([str(python), str(ROOT / "run.py"), "--port", str(port)], env=env)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except (OSError, subprocess.CalledProcessError) as error:
        print("Launchpad could not start. Check the message above and START-HERE.txt.", file=sys.stderr)
        sys.exit(1)
