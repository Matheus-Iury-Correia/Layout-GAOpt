"""Controlador: executa otimizações em processos separados e distribui eventos ao front-end.

Cada execução é um processo (fork) independente: o servidor nunca trava, o usuário pode parar com
segurança (parada suave por evento + terminate após tolerância) e há um vigia de tempo extra.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import queue
import threading
import time
import uuid
from dataclasses import asdict

from app import boards as B
from engine import parallel
from app import scenario as SC
from app.schema import build_config
from app.serializers import board_info, clean, layout_json

LIVE_MIN_INTERVAL = 1.0   # s entre quadros ao vivo (melhor atual)
LIVE_KEEP_FULL = 3        # só os últimos quadros guardam trilhas/vias (o resto fica só com posições)
MAX_FRONT = 80          # soluções da fronteira enviadas ao final
GRACE_STOP = 20.0       # s entre parada suave e terminate
WATCHDOG_EXTRA = 120.0  # s além de max_seconds
WATCHDOG_SOFT = 45.0    # s além de max_seconds: pede parada limpa antes de matar o processo
FINAL = ("done", "stopped", "timeout", "failed")


def _front_points(H) -> list[list]:
    return [[round(a[0], 3), round(a[1], 2), int(a[2])] for a in H.archive]   # mm², mm, vias


def _worker(q, stop, board_id: str, cfg, use_initial: bool, scenario=None):
    """Roda no processo filho. Só envia tuplas simples pela fila."""
    try:
        from engine.drc import check  # noqa: F401
        from engine.ga import run
        from engine.model import Layout
        board, initial = B.load(board_id)
        board, initial, nrep = SC.apply_full(board, initial, scenario)
        q.put(("info", board_info(board)))
        q.put(("initial", layout_json(board, initial)))

        last = {"key": None, "t": 0.0}

        def progress(row, P, H):
            q.put(("row", dict(row)))
            q.put(("front", _front_points(H)))
            if not H.archive:
                return
            a = min(H.archive, key=lambda a: (a[0], a[1]))       # melhor factível atual (área, depois comprimento)
            key = (round(a[0], 3), round(a[1], 2), int(a[2]))
            now = time.time()
            if key == last["key"] or now - last["t"] < LIVE_MIN_INTERVAL:
                return
            last["key"], last["t"] = key, now
            ev = a[3].ev
            lay = Layout(ev.placements, list(ev.route.tracks), list(ev.route.vias))
            d = layout_json(board, ev.placements, lay)
            d.update(gen=row["gen"], evals=row["evals"], t=row["t"], area=key[0], length=key[1], n_vias=key[2], hv=row["hv"])
            q.put(("live", d))

        P, H = run(board, cfg, initial if use_initial else None, should_stop=stop.is_set, progress=progress)
        sols = []
        for a in sorted(H.archive, key=lambda a: (a[0], a[1]))[:MAX_FRONT]:
            ev = a[3].ev
            lay = Layout(ev.placements, list(ev.route.tracks), list(ev.route.vias))
            allv = check(P.b, lay)
            viol = [v for v in allv if v.kind != "footprint_clearance"]
            d = layout_json(board, ev.placements, lay)
            d.update(area=round(a[0], 3), length=round(a[1], 2), n_vias=int(a[2]), drc=len(viol), fp_viol=len(allv) - len(viol))
            sols.append(d)
        status = {"": "done", "tempo": "timeout", "usuario": "stopped"}.get(H.stopped, "done")
        q.put(("final", dict(status=status, stopped=H.stopped, evals=P.evals, solutions=sols,
                             front=_front_points(H), rows=H.rows[-1:] if H.rows else [])))
    except BaseException as e:  # noqa: BLE001
        q.put(("error", f"{type(e).__name__}: {e}"))


class Run:
    def __init__(self, rid: str, board_id: str, cfg, label: str, scenario=None):
        self.id, self.board_id, self.label = rid, board_id, label
        self.scenario = scenario or {}
        self.cfg = cfg
        self.status = "queued"
        self.created = time.time()
        self.started = self.finished = None
        self.events: list[tuple[str, object]] = []     # (tipo, dados) reproduzíveis por SSE
        self.rows: list[dict] = []
        self.front: list = []
        self.solutions: list[dict] = []
        self.info: dict | None = None
        self.initial: dict | None = None
        self.frames: list[dict] = []        # melhor layout ao longo da evolução (quadros ao vivo)
        self.partial = False                # resultado recuperado sem passar pelo DRC final
        self.error = ""
        self.proc: mp.Process | None = None
        self.stop_evt = parallel.context().Event()
        self.cond = threading.Condition()

    def summary(self) -> dict:
        last = self.rows[-1] if self.rows else {}
        feas = [p for p in self.front]
        return dict(id=self.id, board=self.board_id, label=self.label, status=self.status, created=self.created,
                    started=self.started, finished=self.finished, evals=last.get("evals", 0), t=last.get("t", 0),
                    hv=last.get("hv"), best_area=min((p[0] for p in feas), default=None), n_front=len(feas),
                    max_evals=self.cfg.max_evals, max_seconds=self.cfg.max_seconds, error=self.error,
                    seed=self.cfg.seed, diag=bool(self.cfg.diag), partial=self.partial, n_frames=len(self.frames))

    def push(self, kind: str, data) -> None:
        with self.cond:
            self.events.append((kind, data))
            self.cond.notify_all()


class RunManager:
    def __init__(self, persist_dir=None, max_parallel: int = 1):
        self.runs: dict[str, Run] = {}
        self.lock = threading.Lock()
        self.persist_dir = persist_dir
        self.max_parallel = max_parallel
        self.order: list[str] = []
        threading.Thread(target=self._scheduler, daemon=True).start()
        self._load_persisted()

    # ---------- API
    def create(self, board_id: str, params: dict, label: str = "", scenario: dict | None = None) -> Run:
        board, ini0 = B.load(board_id)  # valida a placa
        try:
            nb = SC.apply_full(board, ini0, scenario)[0]
        except ValueError as e:
            raise ValueError(f"edição de netlist inválida: {e}") from e
        errs = [w for w in SC.validate(nb) if w["level"] == "erro"]
        if errs:
            raise ValueError("regras inválidas: " + "; ".join(e["msg"] for e in errs))
        cfg = build_config(params)
        rid = uuid.uuid4().hex[:8]
        r = Run(rid, board_id, cfg, label or f"{board_id} #{len(self.order) + 1}", scenario)
        with self.lock:
            self.runs[rid] = r
            self.order.append(rid)
        return r

    def stop(self, rid: str) -> bool:
        r = self.runs.get(rid)
        if not r:
            return False
        if r.status == "queued":
            r.status = "stopped"
            r.finished = time.time()
            r.push("status", r.status)
            r.push("end", r.summary())
        elif r.status == "running":
            r.status = "stopping"
            r.stop_evt.set()
            r.push("status", r.status)
            threading.Thread(target=self._kill_later, args=(r,), daemon=True).start()
        return True

    def delete(self, rid: str) -> bool:
        r = self.runs.get(rid)
        if not r or r.status in ("running", "stopping", "queued"):
            return False
        with self.lock:
            self.runs.pop(rid, None)
            self.order.remove(rid)
        if self.persist_dir:
            f = self.persist_dir / f"{rid}.json"
            if f.exists():
                f.unlink()
        return True

    # ---------- interno
    def _kill_later(self, r: Run):
        t0 = time.time()
        while time.time() - t0 < GRACE_STOP and r.status == "stopping":
            time.sleep(0.5)
        if r.status == "stopping" and r.proc is not None and r.proc.is_alive():
            r.proc.terminate()

    def _scheduler(self):
        while True:
            time.sleep(0.3)
            with self.lock:
                running = sum(1 for r in self.runs.values() if r.status in ("running", "stopping"))
                nxt = next((self.runs[i] for i in self.order if self.runs[i].status == "queued"), None)
            if nxt is not None and running < self.max_parallel:
                self._start(nxt)

    def _start(self, r: Run):
        ctx = parallel.context()
        q = ctx.Queue()
        r.proc = ctx.Process(target=_worker, args=(q, r.stop_evt, r.board_id, r.cfg, True, r.scenario), daemon=False)
        r.started = time.time()
        r.status = "running"
        r.push("status", r.status)
        r.proc.start()
        threading.Thread(target=self._pump, args=(r, q), daemon=True).start()

    def _pump(self, r: Run, q):
        deadline = r.started + r.cfg.max_seconds + WATCHDOG_EXTRA
        soft = r.started + r.cfg.max_seconds + WATCHDOG_SOFT
        final = None
        while True:
            try:
                kind, data = q.get(timeout=0.5)
            except queue.Empty:
                if not r.proc.is_alive():
                    break
                if time.time() > soft and not r.stop_evt.is_set():
                    r.stop_evt.set()          # pede parada limpa antes de encerrar à força
                if time.time() > deadline:
                    r.proc.terminate()
                    r.error = "vigia de tempo: processo encerrado"
                    break
                continue
            if kind == "row":
                r.rows.append(data)
                r.push("row", data)
            elif kind == "front":
                r.front = data
                r.push("front", data)
            elif kind == "live":
                self._add_frame(r, data)
            elif kind == "info":
                r.info = data
                r.push("info", data)
            elif kind == "initial":
                r.initial = data
                r.push("initial", data)
            elif kind == "final":
                final = data
                break
            elif kind == "error":
                r.error = data
                break
        r.proc.join(timeout=10)
        if r.proc.is_alive():
            r.proc.terminate()
        if final:
            r.solutions = final["solutions"]
            r.front = final["front"]
            r.status = final["status"]
            r.push("front", r.front)
            r.push("solutions", len(r.solutions))
        else:
            if r.frames:                       # o processo caiu/foi encerrado: aproveita o melhor layout já visto
                r.solutions = [self._frame_solution(r.frames[-1])]
                r.partial = True
                r.push("solutions", 1)
            r.status = "failed" if r.error else ("stopped" if r.stop_evt.is_set() else "failed")
            if not r.error and r.status == "failed":
                r.error = "processo terminou sem resultado"
        r.finished = time.time()
        r.push("status", r.status)
        r.push("end", r.summary())
        self._persist(r)

    def _add_frame(self, r: Run, f: dict) -> None:
        r.frames.append(f)
        for old in r.frames[:-LIVE_KEEP_FULL]:                 # memória: quadros antigos ficam só com posições
            old["tracks"], old["vias"] = [], []
        r.push("live", f)

    @staticmethod
    def _frame_solution(f: dict) -> dict:
        d = {k: v for k, v in f.items() if k not in ("gen", "evals", "t", "hv")}
        d.update(drc=-1, fp_viol=0, partial=True)      # drc -1 = não verificado
        return d

    # ---------- persistência
    def _persist(self, r: Run):
        if not self.persist_dir:
            return
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        d = dict(summary=r.summary(), cfg=asdict(r.cfg), scenario=r.scenario, rows=r.rows, front=r.front, solutions=r.solutions,
                 info=r.info, initial=r.initial, frames=r.frames, partial=r.partial)
        tmp = self.persist_dir / f"{r.id}.json.tmp"
        tmp.write_text(json.dumps(clean(d), allow_nan=False))
        tmp.replace(self.persist_dir / f"{r.id}.json")

    def _load_persisted(self):
        if not self.persist_dir or not self.persist_dir.exists():
            return
        from engine.ga import GAConfig
        for f in sorted(self.persist_dir.glob("*.json"), key=lambda p: p.stat().st_mtime):
            try:
                d = json.loads(f.read_text())
                s = d["summary"]
                cfg = d["cfg"]
                cfg["prefdir"] = tuple(cfg.get("prefdir") or ())
                r = Run(s["id"], s["board"], GAConfig(**cfg), s["label"], d.get("scenario"))
                r.status, r.created, r.started, r.finished = s["status"], s["created"], s["started"], s["finished"]
                r.rows, r.front, r.solutions, r.info, r.initial = d["rows"], d["front"], d["solutions"], d["info"], d["initial"]
                r.error = s.get("error", "")
                r.frames, r.partial = d.get("frames", []), bool(d.get("partial"))
                self.runs[r.id] = r
                self.order.append(r.id)
            except Exception:  # noqa: BLE001
                continue
