"""Claude Code hook (PreToolUse, Bash): a 'git push' of Lucent-video only goes through when tools/check_release.py
says ALLES GOED. Exit 2 blocks the command and shows the reason to Claude."""
import json
import os
import subprocess
import sys

try:
    command = json.load(sys.stdin).get("tool_input", {}).get("command", "")
except ValueError:
    sys.exit(0)
if "git push" not in command:
    sys.exit(0)
root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
result = subprocess.run([sys.executable, os.path.join(root, "tools", "check_release.py")], cwd=root,
                        capture_output=True, text=True)
if result.returncode != 0:
    print("Push blocked: tools/check_release.py found problems:\n" + result.stdout[-3000:], file=sys.stderr)
    sys.exit(2)
sys.exit(0)
