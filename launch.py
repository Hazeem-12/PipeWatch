"""Convenient localhost launcher using the prebuilt frontend."""
import threading, time, urllib.request, webbrowser
from pathlib import Path
import uvicorn

ROOT = Path(__file__).resolve().parent
def browser():
    for _ in range(40):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=1):
                webbrowser.open("http://127.0.0.1:8000")
                return
        except Exception:
            time.sleep(.4)
if __name__ == "__main__":
    if not (ROOT/"frontend"/"dist"/"index.html").exists():
        raise SystemExit("Frontend build missing. Run npm install then npm run build in frontend.")
    from backend.main import app
    threading.Thread(target=browser,daemon=True).start()
    uvicorn.run(app,host="127.0.0.1",port=8000)
