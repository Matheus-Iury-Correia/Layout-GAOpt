"""python -m app [--port 8765]  →  abre a interface local em http://127.0.0.1:PORT"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.server import make_server  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Interface local do compactador de PCB")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    srv = make_server(a.port)
    print(f"Interface em http://127.0.0.1:{a.port}  (Ctrl+C para sair)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nencerrando...")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
