import asyncio
import json
import time
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, Optional

from config import FILE_TTL_SECONDS, MAX_CONCURRENT_TASKS, TEMP_DIR

_STATE_FILE: Path = TEMP_DIR / ".tasks_state.json"

TERMINAL_STATUSES = ("completed", "failed", "cancelled")
ACTIVE_STATUSES = ("queued", "received", "analyzing", "analyzing_format", "downloading", "merging", "transcoding", "converting", "validating")


class TaskManager:
    def __init__(self):
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._listeners: Dict[str, list[asyncio.Queue]] = {}
        self._cancelled: set[str] = set()
        self._lock = asyncio.Lock()
        self.semaphore = asyncio.Semaphore(MAX_CONCURRENT_TASKS)
        self._load_persisted_state()

    def _load_persisted_state(self) -> None:
        """Recover task records across restarts; mark interrupted in-flight jobs cleanly."""
        if not _STATE_FILE.exists():
            return
        try:
            raw = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
            now = time.time()
            for tid, task in raw.items():
                if not isinstance(task, dict):
                    continue
                if now - float(task.get("created_at", 0)) > (FILE_TTL_SECONDS + 300):
                    continue
                if task.get("status") in ACTIVE_STATUSES:
                    task["status"] = "failed"
                    task["error_code"] = "DOWNLOAD_INTERRUPTED"
                    task["error"] = "La tarea fue interrumpida por un reinicio del servidor. Puedes reintentar."
                    task["message"] = task["error"]
                self._tasks[tid] = task
        except Exception:
            pass

    def _persist_state_locked(self) -> None:
        try:
            snapshot = {
                tid: {k: v for k, v in task.items() if k != "metadata"}
                for tid, task in self._tasks.items()
            }
            _STATE_FILE.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    async def find_active_duplicate(self, dedup_key: str) -> Optional[Dict[str, Any]]:
        """Prevent duplicate concurrent jobs for the exact same URL + mode + format."""
        if not dedup_key:
            return None
        async with self._lock:
            for task in self._tasks.values():
                if task.get("dedup_key") == dedup_key and task.get("status") in ACTIVE_STATUSES:
                    return dict(task)
        return None

    async def create_task(self, task_id: str, metadata: Dict[str, Any], dedup_key: str = "") -> Dict[str, Any]:
        async with self._lock:
            task = {
                "id": task_id,
                "dedup_key": dedup_key,
                "status": "received",
                "progress": 1,
                "speed": "",
                "eta": "",
                "step": "Solicitud recibida",
                "message": "Solicitud recibida. Preparando análisis de formato...",
                "file_path": None,
                "filename": None,
                "file_size": 0,
                "sha256": None,
                "validation": None,
                "delivered_count": 0,
                "content_type": "application/octet-stream",
                "created_at": time.time(),
                "updated_at": time.time(),
                "error": None,
                "error_code": None,
                "diagnostic": None,
                "metadata": metadata,
            }
            self._tasks[task_id] = task
            self._listeners[task_id] = []
            self._persist_state_locked()
            return dict(task)

    async def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        async with self._lock:
            task = self._tasks.get(task_id)
            return dict(task) if task else None

    async def cancel_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        async with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return None
            if task.get("status") in TERMINAL_STATUSES:
                return dict(task)
            self._cancelled.add(task_id)
            task["status"] = "cancelled"
            task["step"] = "Cancelado"
            task["error_code"] = "DOWNLOAD_INTERRUPTED"
            task["error"] = "Descarga cancelada por el usuario."
            task["message"] = "Descarga cancelada por el usuario."
            task["updated_at"] = time.time()
            self._persist_state_locked()
            if task_id in self._listeners:
                snapshot = dict(task)
                for q in list(self._listeners[task_id]):
                    await q.put(snapshot)
            return dict(task)

    def is_cancelled(self, task_id: str) -> bool:
        return task_id in self._cancelled

    async def update_task(self, task_id: str, **kwargs) -> Optional[Dict[str, Any]]:
        async with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return None
            if task_id in self._cancelled and kwargs.get("status") not in ("cancelled",):
                return dict(task)
            for key, val in kwargs.items():
                task[key] = val
            task["updated_at"] = time.time()
            if kwargs.get("status") in TERMINAL_STATUSES or "file_path" in kwargs or "delivered_count" in kwargs:
                self._persist_state_locked()

            if task_id in self._listeners:
                snapshot = dict(task)
                for q in list(self._listeners[task_id]):
                    await q.put(snapshot)
            return dict(task)

    async def subscribe(self, task_id: str, heartbeat_seconds: float = 15.0) -> AsyncGenerator[Dict[str, Any], None]:
        q: asyncio.Queue = asyncio.Queue()
        async with self._lock:
            if task_id not in self._tasks:
                yield {"id": task_id, "status": "not_found", "progress": 0, "message": "Tarea no encontrada o expirada."}
                return

            await q.put(dict(self._tasks[task_id]))
            self._listeners.setdefault(task_id, []).append(q)

        try:
            while True:
                try:
                    data = await asyncio.wait_for(q.get(), timeout=heartbeat_seconds)
                    yield data
                    if data.get("status") in TERMINAL_STATUSES:
                        break
                except asyncio.TimeoutError:
                    yield {"heartbeat": True, "id": task_id}
        finally:
            async with self._lock:
                if task_id in self._listeners and q in self._listeners[task_id]:
                    self._listeners[task_id].remove(q)

    async def cleanup_expired_files(self):
        """Scan TEMP_DIR and remove expired media files while preserving .gitkeep and active state."""
        now = time.time()
        try:
            for item in TEMP_DIR.glob("*"):
                if item.is_file() and item.name not in (".gitkeep", ".tasks_state.json"):
                    try:
                        age = now - item.stat().st_mtime
                        if age > FILE_TTL_SECONDS:
                            item.unlink(missing_ok=True)
                    except Exception:
                        pass

            async with self._lock:
                expired = [
                    tid for tid, t in self._tasks.items()
                    if now - float(t.get("created_at", 0)) > (FILE_TTL_SECONDS + 300)
                ]
                for tid in expired:
                    self._tasks.pop(tid, None)
                    self._listeners.pop(tid, None)
                    self._cancelled.discard(tid)
                if expired:
                    self._persist_state_locked()
        except Exception as e:
            print(f"[task_manager] Error in cleanup: {e}")


task_manager = TaskManager()
