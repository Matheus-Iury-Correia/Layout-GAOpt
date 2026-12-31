"""Servidor HTTP local (somente 127.0.0.1): arquivos estáticos de web/, API JSON e Server-Sent Events."""
from __future__ import annotations

import json
import mimetypes
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app import boards as B
from app import scenario as SC
from app.controller import FINAL, RunManager
from app.schema import schema
from app.serializers import board_info, clean, layout_json

WEB = B.ROOT / "web"
HIST = B.ROOT / "experiments"
MAX_BODY = 8 * 1024 * 1024


def history_curves() -> list[dict]:
    """Curvas históricas (baterias de experimentos) para sobrepor às execuções ao vivo."""
    out = []
    for f in sorted(HIST.glob("bateria_*.json")):
        try:
            d = json.loads(f.read_text())
        except Exception:  # noqa: BLE001
            continue
        for r in d.get("resultados", []) if isinstance(d, dict) else []:
            conv = r.get("curve")
            if conv:
                rows = [dict(evals=c[0], hv=c[1], best_area=c[2], diversity=c[3], t=c[4]) for c in conv]
                out.append(dict(source=f.name, board=r.get("board"), variant=r.get("variant"), seed=r.get("seed"), rows=rows))
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "pcb-compactor"
    mgr: RunManager = None  # preenchido em make_server

    def log_message(self, *a):  # silencioso
        pass

    # ---------- util
    def _json(self, obj, code=200):
        data = json.dumps(clean(obj), allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _err(self, code, msg):
        self._json({"error": msg}, code)

    def _local_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return False
        org = self.headers.get("Origin")
        if org and (urlparse(org).hostname not in ("127.0.0.1", "localhost")):
            return False
        return True

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("corpo grande demais")
        return self.rfile.read(n) if n else b""

    # ---------- métodos
    def do_GET(self):
        if not self._local_ok():
            return self._err(403, "host não permitido")
        u = urlparse(self.path)
        p = u.path
        try:
            if p.startswith("/api/"):
                return self._api_get(p, parse_qs(u.query))
            return self._static(p)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001
            self._err(500, f"{type(e).__name__}: {e}")

    def do_POST(self):
        if not self._local_ok():
            return self._err(403, "origem não permitida")
        u = urlparse(self.path)
        try:
            body = self._body()
            if u.path == "/api/runs":
                d = json.loads(body or b"{}")
                r = self.mgr.create(d.get("board", "halfbridge"), d.get("params", {}), d.get("label", ""), d.get("scenario"))
                return self._json(r.summary(), 201)
            if u.path == "/api/setup/preview":
                d = json.loads(body or b"{}")
                board, ini = B.load(d.get("board", "halfbridge"))
                try:
                    return self._json(SC.describe(board, d.get("scenario"), ini))
                except ValueError as e:
                    return self._err(400, f"edição inválida: {e}")
            if u.path == "/api/netlist/suggest":
                d = json.loads(body or b"{}")
                board, ini = B.load(d.get("board", "halfbridge"))
                try:
                    from app import magic
                    edited = SC.apply_full(board, ini, d.get("scenario"))[0]
                    return self._json({"suggestions": magic.suggest(board, edited)})
                except ValueError as e:
                    return self._err(400, f"edição inválida: {e}")
            if u.path == "/api/netlist/schematic":
                d = json.loads(body or b"{}")
                board, ini = B.load(d.get("board", "halfbridge"))
                try:
                    from app import schematic
                    nl = (d.get("scenario") or {}).get("netlist")
                    return self._json(schematic.generate(board, nl, (nl or {}).get("symbols"), d.get("options")))
                except ValueError as e:
                    return self._err(400, f"edição inválida: {e}")
            if u.path == "/api/bom/parse":
                from app import bom
                sheets = bom.read_xlsx(body)
                names = list(sheets)
                want = (parse_qs(u.query).get("sheet") or [names[0] if names else ""])[0]
                if want not in sheets:
                    return self._err(400, f"planilha inexistente: {want}")
                rows = sheets[want]
                head = [str(c) for c in rows[0]] if rows else []
                return self._json({"sheets": names, "sheet": want, "header": head, "preview": rows[1:11], "rows": rows,
                                   "suggested_mapping": bom.suggest_mapping(head)})
            if u.path == "/api/bom/match":
                from app import bom
                d = json.loads(body or b"{}")
                board, ini = B.load(d.get("board", "halfbridge"))
                try:
                    board = SC.apply_full(board, ini, d.get("scenario"))[0]
                except ValueError as e:
                    return self._err(400, f"edição inválida: {e}")
                parsed = bom.parse_bom(d.get("rows") or [], d.get("mapping") or {})
                gname = d.get("gathering") or ""
                values = (((d.get("scenario") or {}).get("netlist") or {}).get("values")) or {}
                rep = bom.match_circuit(board, parsed["items"], gname, d.get("refmap") or {}, values) if gname else None
                out = {"parse": {k: parsed[k] for k in ("gatherings", "errors", "warnings")}, "match": rep}
                out["parse"]["n_items"] = len(parsed["items"])
                if rep:
                    out["apply"] = bom.apply_values(rep)
                return self._json(out)
            m = re.fullmatch(r"/api/runs/(\w+)/stop", u.path)
            if m:
                return self._json({"ok": self.mgr.stop(m[1])})
            if u.path == "/api/boards/upload":
                name = Path(parse_qs(u.query).get("name", ["placa.kicad_pcb"])[0]).name
                if not name.endswith(".kicad_pcb"):
                    name += ".kicad_pcb"
                B.UPLOADS.mkdir(parents=True, exist_ok=True)
                (B.UPLOADS / name).write_bytes(body)
                try:
                    b, _ = B.load(f"kicad:{name}")
                except Exception as e:  # noqa: BLE001
                    (B.UPLOADS / name).unlink(missing_ok=True)
                    return self._err(400, f"não foi possível importar: {e}")
                return self._json({"id": f"kicad:{name}", "components": len(b.components)}, 201)
            self._err(404, "rota inexistente")
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            self._err(400, str(e))
        except Exception as e:  # noqa: BLE001
            self._err(500, f"{type(e).__name__}: {e}")

    def do_DELETE(self):
        if not self._local_ok():
            return self._err(403, "origem não permitida")
        m = re.fullmatch(r"/api/runs/(\w+)", urlparse(self.path).path)
        if not m:
            return self._err(404, "rota inexistente")
        self._json({"ok": self.mgr.delete(m[1])})

    # ---------- API GET
    def _api_get(self, p, q):
        mg = self.mgr
        if p == "/api/boards":
            return self._json(B.listing())
        if p == "/api/schema":
            return self._json(schema())
        if p == "/api/history":
            return self._json(history_curves())
        m = re.fullmatch(r"/api/boards/([^/]+)/setup", p)
        if m:
            from urllib.parse import unquote
            board, ini = B.load(unquote(m[1]))
            return self._json(SC.describe(board, None, ini))
        m = re.fullmatch(r"/api/boards/([^/]+)/initial", p)
        if m:
            from urllib.parse import unquote
            board, init = B.load(unquote(m[1]))
            return self._json({"info": board_info(board), "layout": layout_json(board, init)})
        if p == "/api/runs":
            return self._json([mg.runs[i].summary() for i in mg.order])
        m = re.fullmatch(r"/api/runs/(\w+)", p)
        if m:
            r = mg.runs.get(m[1])
            if not r:
                return self._err(404, "execução inexistente")
            d = r.summary()
            from dataclasses import asdict
            d.update(rows=r.rows, front=r.front, info=r.info, n_solutions=len(r.solutions), scenario=r.scenario, frames=r.frames, cfg=asdict(r.cfg))
            return self._json(d)
        m = re.fullmatch(r"/api/runs/(\w+)/solutions/(\d+)/export", p)
        if m:
            return self._export(m[1], int(m[2]), (q.get("format") or ["json"])[0])
        m = re.fullmatch(r"/api/runs/(\w+)/solutions(?:/(\d+))?", p)
        if m:
            r = mg.runs.get(m[1])
            if not r:
                return self._err(404, "execução inexistente")
            if m[2] is None:
                return self._json([dict(i=i, area=s["area"], length=s["length"], n_vias=s["n_vias"], drc=s["drc"], fp_viol=s.get("fp_viol", 0))
                                   for i, s in enumerate(r.solutions)])
            i = int(m[2])
            return self._json(r.solutions[i]) if i < len(r.solutions) else self._err(404, "solução inexistente")
        m = re.fullmatch(r"/api/runs/(\w+)/initial", p)
        if m:
            r = mg.runs.get(m[1])
            return self._json(r.initial or {}) if r else self._err(404, "execução inexistente")
        m = re.fullmatch(r"/api/runs/(\w+)/events", p)
        if m:
            r = mg.runs.get(m[1])
            return self._sse(r) if r else self._err(404, "execução inexistente")
        self._err(404, "rota inexistente")

    def _download(self, data: bytes, name: str, ctype: str):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _export(self, rid: str, i: int, fmt: str):
        r = self.mgr.runs.get(rid)
        if not r or i >= len(r.solutions):
            return self._err(404, "solução inexistente")
        sol = r.solutions[i]
        base = f"{r.label.replace(' ', '_')}_sol{i}"
        if fmt == "json":
            doc = dict(run=r.summary(), scenario=r.scenario, solution=sol)
            return self._download(json.dumps(clean(doc), indent=1, allow_nan=False).encode(), base + ".json", "application/json")
        if fmt == "bom":
            from app import bom
            board, ini = B.load(r.board_id)
            board = SC.apply_full(board, ini, r.scenario)[0]
            data = bom.write_xlsx("BOM", bom.export_rows(board, sol, r.scenario))
            return self._download(data, base + "_bom.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        if fmt != "kicad":
            return self._err(400, "formato desconhecido (json|kicad|bom)")
        if not r.board_id.startswith("kicad:"):
            return self._err(400, "exportar .kicad_pcb só vale para placas importadas do KiCad; use json")
        import tempfile
        from engine.fenolite_io import load_kicad_board, write_kicad_pcb
        from engine.model import Placement, Rect
        from engine.router import Track, Via
        nm = lambda v: int(round(v * 1e6))
        imp = load_kicad_board(B.UPLOADS / Path(r.board_id[6:]).name)
        pls = {c["ref"]: Placement(nm(c["x"]), nm(c["y"]), int(c["rot"]), int(c["layer"])) for c in sol["components"]}
        tracks = [Track(t["net"], t["layer"], (nm(t["a"][0]), nm(t["a"][1])), (nm(t["b"][0]), nm(t["b"][1])), nm(t["w"])) for t in sol["tracks"]]
        vias = [Via(v["net"], (nm(v["at"][0]), nm(v["at"][1])), nm(v["drill"]), nm(v["dia"])) for v in sol["vias"]]
        xs = [c["court"][k] for c in sol["components"] for k in (0, 2)] + [p[0] for t in tracks for p in (t.a, t.b)]
        ys = [c["court"][k] for c in sol["components"] for k in (1, 3)] + [p[1] for t in tracks for p in (t.a, t.b)]
        pad = imp.board.rules.edge_clearance + nm(1.0)
        outline = Rect(min(nm(x) for x in xs) - pad, min(nm(y) for y in ys) - pad,
                       max(nm(x) for x in xs) + pad, max(nm(y) for y in ys) + pad)
        with tempfile.TemporaryDirectory() as td:
            out = write_kicad_pcb(imp, pls, tracks, vias, outline, Path(td) / "out.kicad_pcb")
            return self._download(Path(out).read_bytes(), base + ".kicad_pcb", "text/plain; charset=utf-8")

    def _sse(self, r):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        def send(kind, data):
            self.wfile.write(f"event: {kind}\ndata: {json.dumps(clean(data), allow_nan=False)}\n\n".encode())
            self.wfile.flush()

        with r.cond:
            idx = len(r.events)
            snap = dict(info=r.info, initial=r.initial, rows=list(r.rows), front=list(r.front), status=r.status,
                        summary=r.summary(), n_solutions=len(r.solutions), frames=list(r.frames))
        send("snapshot", snap)
        if r.status in FINAL:
            return send("end", r.summary())
        last_beat = time.time()
        while True:
            with r.cond:
                if idx >= len(r.events):
                    r.cond.wait(timeout=5)
                batch = r.events[idx:]
                idx += len(batch)
            for kind, data in batch:
                send(kind, data)
                if kind == "end":
                    return
            if not batch and time.time() - last_beat > 10:
                self.wfile.write(b": ping\n\n")
                self.wfile.flush()
                last_beat = time.time()

    # ---------- estáticos
    def _static(self, p):
        rel = "index.html" if p in ("/", "") else p.lstrip("/")
        f = (WEB / rel).resolve()
        if WEB.resolve() not in f.parents and f != WEB.resolve() or not f.is_file():
            return self._err(404, "não encontrado")
        data = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", (mimetypes.guess_type(f.name)[0] or "application/octet-stream") +
                         ("; charset=utf-8" if f.suffix in (".html", ".js", ".css", ".mjs") else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(port: int = 8765, persist: bool = True) -> Server:
    mgr = RunManager(persist_dir=(B.RUNS / "finished") if persist else None)
    h = type("H", (Handler,), {"mgr": mgr})
    srv = Server(("127.0.0.1", port), h)
    srv.manager = mgr
    return srv
