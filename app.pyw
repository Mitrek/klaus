import webview
import os

html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index.html')

class Api:
    def close(self):
        window.destroy()

    def minimize(self):
        window.minimize()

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
webview.start()
