"""python -m app [--port 8765]  →  abre a interface local em http://127.0.0.1:PORT"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.server import make_server  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Interface local do compactador de PCB")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="não abre o navegador sozinho")
    a = ap.parse_args()
    try:
        srv = make_server(a.port)
    except OSError:
        sys.exit(f"A porta {a.port} está ocupada. Tente: python -m app --port {a.port + 1}")
    url = f"http://127.0.0.1:{a.port}"
    print(f"Interface em {url}  (Ctrl+C para sair)")
    if not a.no_browser:
        import threading
        import webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nencerrando...")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
