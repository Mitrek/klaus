import os
import threading

import requests
import webview
from dotenv import load_dotenv

load_dotenv()

KLAUS_API_TOKEN = os.environ["KLAUS_API_TOKEN"]
VPS_URL = "https://olaf.aeoevaluation.com"

html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index.html')


class Api:
    def close(self):
        window.destroy()

    def minimize(self):
        window.minimize()

    def ask(self, prompt: str) -> str:
        try:
            r = requests.post(
                f"{VPS_URL}/ask",
                json={"prompt": prompt},
                headers={"Authorization": f"Bearer {KLAUS_API_TOKEN}"},
                timeout=120,
            )
            r.raise_for_status()
            return r.json().get("response", "(empty response)")
        except requests.exceptions.Timeout:
            return "Request timed out — Claude is probably still thinking. Try again."
        except Exception as e:
            return f"Error: {e}"

    def reset(self) -> bool:
        try:
            r = requests.post(
                f"{VPS_URL}/reset",
                headers={"Authorization": f"Bearer {KLAUS_API_TOKEN}"},
                timeout=10,
            )
            return r.ok
        except Exception:
            return False

    def get_log(self) -> list:
        try:
            r = requests.get(
                f"{VPS_URL}/log",
                headers={"Authorization": f"Bearer {KLAUS_API_TOKEN}"},
                timeout=10,
            )
            r.raise_for_status()
            return r.json()
        except Exception:
            return []


api = Api()

window = webview.create_window(
    'Olaf',
    f'file://{html_path}',
    width=480,
    height=860,
    resizable=True,
    frameless=True,
    js_api=api,
)

storage = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.webview_data')
webview.start(storage_path=storage)
