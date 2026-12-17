"""Run a command; if it fails, show the end of its output as a GitHub annotation.

Job logs of a public repository need a signed-in GitHub account, but annotations don't, so
this makes a Windows failure readable from anywhere."""
import subprocess
import sys

result = subprocess.run(sys.argv[1:], capture_output=True, text=True, encoding="utf-8", errors="replace")
output = result.stdout + result.stderr
print(output)
if result.returncode:
    tail = output[-6000:]
    escaped = tail.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::error title={sys.argv[1]} failed::{escaped}")
sys.exit(result.returncode)
