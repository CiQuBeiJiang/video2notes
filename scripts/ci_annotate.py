"""Run a command; if it fails, show the end of its output as a GitHub annotation.

Job logs of a public repository need a signed-in GitHub account, but annotations don't, so
this makes a Windows failure readable from anywhere."""
import subprocess
import sys

# The runner's console is cp1252 with PYTHONUTF8=0: printing Chinese output would crash this
# script before the annotation is written, which is what happened on the first try.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
result = subprocess.run(sys.argv[1:], capture_output=True, text=True, encoding="utf-8", errors="replace")
output = result.stdout + result.stderr
print(output)
if result.returncode:
    tail = output[-6000:]
    escaped = tail.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::error title={sys.argv[1]} failed::{escaped}")
sys.exit(result.returncode)
