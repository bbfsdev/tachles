"""Bridge: talks to the AI over ACP and to the keeper for Telegram. Step 1: waits for the keeper."""
import os
import time
import urllib.request

keeper = os.environ["KEEPER_URL"]
while True:
    try:
        with urllib.request.urlopen(f"{keeper}/health", timeout=5):
            print("keeper reachable")
    except OSError as e:
        print(f"keeper not reachable: {e}")
    time.sleep(60)
