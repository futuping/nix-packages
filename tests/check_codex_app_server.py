"""Exercise the packaged Codex app-server over its local stdio transport."""

import json
import os
import signal
import subprocess
import sys
import tempfile


def initialization_timeout(_signum, _frame):
    raise TimeoutError("Codex app-server did not initialize within 60 seconds")


def main(executable):
    with tempfile.TemporaryDirectory() as directory:
        request = {
            "id": 1,
            "method": "initialize",
            "params": {"clientInfo": {"name": "nix-packages-check", "version": "1"}},
        }
        # The child gets a private profile even when the maintainer runs the check
        # outside a build sandbox. The check requires no API key or model call.
        env = dict(os.environ, CODEX_HOME=directory)
        with subprocess.Popen(
            [executable, "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            cwd=directory,
            env=env,
            text=True,
        ) as server:
            try:
                server.stdin.write(json.dumps(request) + "\n")
                server.stdin.flush()
                signal.signal(signal.SIGALRM, initialization_timeout)
                signal.alarm(60)
                for line in server.stdout:
                    response = json.loads(line)
                    if response.get("id") == request["id"]:
                        if not response.get("result", {}).get("userAgent"):
                            raise RuntimeError(f"initialize failed: {response}")
                        break
                else:
                    raise RuntimeError("app-server exited before replying to initialize")
            finally:
                signal.alarm(0)
                server.kill()


if __name__ == "__main__":
    main(sys.argv[1])
