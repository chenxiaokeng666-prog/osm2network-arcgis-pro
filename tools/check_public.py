"""Fail when the repository or new commit messages contain private details.

    python tools/check_public.py                 # scan tracked files
    python tools/check_public.py BASE_SHA HEAD   # also scan commit messages in BASE..HEAD

Looks for links to AI coding sessions, private and Tailscale IP addresses,
Tailscale host names, 1Password references and personal home folders.
The repository is public: keep machine names, portals, accounts and paths
out of code, docs, screenshots, commit messages and pull requests.
Standard library only.
"""
import re
import subprocess
import sys

PATTERNS = {
    "AI session link": r"claude\.ai/(code|chat|project)",
    "Tailscale IP": r"\b100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b",
    "private IP": r"\b(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b",
    "Tailscale host": r"\.ts\.net\b",
    "1Password reference": r"\bop://",
    "home folder": r"(?i)(C:\\Users\\(?!Public\b)\w|/Users/\w|/home/(?!runner\b)\w)",
}
SKIP_EXT = (".pbf", ".png", ".jpg", ".gif", ".zip")
SELF = "tools/check_public.py"


def scan(text):
    return [(name, m.group(0)) for name, rx in PATTERNS.items() for m in re.finditer(rx, text)]


def git(*args):
    return subprocess.run(("git",) + args, check=True, capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def main(argv):
    problems = []
    for path in git("ls-files").splitlines():
        if path == SELF or path.lower().endswith(SKIP_EXT):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for i, line in enumerate(text.splitlines(), 1):
            problems += ["%s:%d: %s: %s" % (path, i, n, v) for n, v in scan(line)]
    if len(argv) == 2:
        for sha in git("rev-list", "%s..%s" % tuple(argv)).split():
            problems += ["commit %s: %s: %s" % (sha[:9], n, v) for n, v in scan(git("log", "-1", "--format=%B", sha))]
    for p in problems:
        print(p)
    if problems:
        print("\nRemove these private details (see CONTRIBUTING.md, Privacy).")
        return 1
    print("No private details found.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
