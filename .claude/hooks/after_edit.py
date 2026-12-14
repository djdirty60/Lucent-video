"""Claude Code hook (PostToolUse, Edit/Write): pyflakes on a changed Python file of the add-on. A problem is shown
to Claude (exit 2) so it is fixed right away, not at build time."""
import json
import subprocess
import sys

try:
    path = json.load(sys.stdin).get("tool_input", {}).get("file_path", "")
except ValueError:
    sys.exit(0)
if not path.endswith(".py"):
    sys.exit(0)
result = subprocess.run([sys.executable, "-m", "pyflakes", path], capture_output=True, text=True)
if result.returncode != 0 and result.stdout.strip():
    print("pyflakes:\n" + result.stdout[-2000:], file=sys.stderr)
    sys.exit(2)
sys.exit(0)
