"""AGY doorbell, Outbox FIFO trigger queue, and conversation factory adapter."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any
import urllib.error
import urllib.request
import uuid

from store.file_lock import _atomic_write_json

QUICK_RUNNER_ID = "__quick_runner__"
QUICK_RUNNER_MAX_TASKS_PER_SESSION = 5
DEFAULT_DISCUSSION_MODEL = "gemini-4-hydrogen-high"


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def enqueue_trigger(triggers_dir: Path, target_id: str, payload: dict[str, Any]) -> Path:
    """Write to legacy single trigger file when idle (hot-compatible with existing doorbells),
    and append subsequent triggers into the Outbox FIFO queue directory without overwriting."""
    triggers_dir.mkdir(parents=True, exist_ok=True)
    legacy = triggers_dir / f"{target_id}.json"
    queue_dir = triggers_dir / target_id
    has_queued = queue_dir.is_dir() and any(not p.name.startswith(".") for p in queue_dir.glob("*.json"))
    if not legacy.exists() and not has_queued:
        _atomic_write_json(legacy, payload)
        return legacy
    queue_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{int(time.time() * 1000):013d}_{uuid.uuid4().hex[:8]}.json"
    trig_path = queue_dir / fname
    _atomic_write_json(trig_path, payload)
    return trig_path


def has_pending_trigger(triggers_dir: Path, task_id: str) -> bool:
    """Return True if task_id still has an unconsumed trigger waiting for doorbell pickup."""
    if list_queued_triggers(triggers_dir, task_id):
        return True
    for qp in list_queued_triggers(triggers_dir, QUICK_RUNNER_ID):
        try:
            data = json.loads(qp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict) and str(data.get("target_task_id") or "").strip() == task_id:
            return True
    return False


def list_queued_triggers(triggers_dir: Path, target_id: str) -> list[Path]:
    """Return pending trigger files (legacy single file first, then sorted FIFO queue)."""
    result: list[Path] = []
    legacy = triggers_dir / f"{target_id}.json"
    if legacy.exists():
        result.append(legacy)
    queue_dir = triggers_dir / target_id
    if queue_dir.is_dir():
        for p in sorted(queue_dir.glob("*.json")):
            if not p.name.startswith("."):
                result.append(p)
    return result


def cancel_triggers_for_task(triggers_dir: Path, task_id: str) -> int:
    """Remove all pending triggers for task_id (dedicated + queued quick-runner items).

    Returns the number of quick-runner triggers withdrawn before consumption.
    """
    removed_quick = 0
    # 1. Dedicated task triggers (legacy single file + queue dir)
    legacy = triggers_dir / f"{task_id}.json"
    try:
        legacy.unlink(missing_ok=True)
    except OSError:
        pass
    qdir = triggers_dir / task_id
    if qdir.is_dir():
        for p in list(qdir.glob("*.json")):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass

    # 2. Quick-runner triggers matching target_task_id
    for qp in list_queued_triggers(triggers_dir, QUICK_RUNNER_ID):
        try:
            data = json.loads(qp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict) and str(data.get("target_task_id") or "").strip() == task_id:
            try:
                qp.unlink(missing_ok=True)
                removed_quick += 1
            except OSError:
                pass
    return removed_quick


class DispatchMixin:
    """Doorbell dispatch, Outbox queuing, quick-runner rotation & ConversationService factory."""

    def doorbell_launch_command(self, task_id: str) -> str:
        script_path = Path(__file__).resolve().parent.parent / "doorbell.py"
        return f'python "{script_path}" --task-id "{task_id}" --data-dir "{self.data_dir}"'

    def get_doorbell_status(self, task_id: str, ttl_seconds: float = 15.0) -> dict[str, Any]:
        hb_path = self.doorbells_dir / f"{task_id}.json"
        if not hb_path.exists():
            return {"online": False, "pid": None, "label": "", "heartbeat_at": "", "conversation_id": ""}
        try:
            data = json.loads(hb_path.read_text(encoding="utf-8"))
            hb_ts = float(data.get("heartbeat_ts") or 0.0)
            online = (time.time() - hb_ts) <= ttl_seconds
            return {
                "online": online,
                "pid": data.get("pid") if online else None,
                "label": str(data.get("label") or ""),
                "heartbeat_at": str(data.get("heartbeat_at") or ""),
                "conversation_id": str(data.get("conversation_id") or "") if online else "",
            }
        except Exception:
            return {"online": False, "pid": None, "label": "", "heartbeat_at": "", "conversation_id": ""}

    def _load_quick_runner_state(self) -> dict[str, Any]:
        default_state = {
            "conversation_id": "",
            "handled_task_ids": [],
            "max_tasks_per_session": QUICK_RUNNER_MAX_TASKS_PER_SESSION,
            "rotated_count": 0,
            "updated_at": "",
        }
        if not self.quick_runner_state_path.exists():
            return default_state
        try:
            raw = json.loads(self.quick_runner_state_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return default_state
            handled = [str(x).strip() for x in (raw.get("handled_task_ids") or []) if str(x).strip()]
            max_n = int(raw.get("max_tasks_per_session") or QUICK_RUNNER_MAX_TASKS_PER_SESSION)
            return {
                "conversation_id": str(raw.get("conversation_id") or "").strip(),
                "handled_task_ids": list(dict.fromkeys(handled)),
                "max_tasks_per_session": max(1, max_n),
                "rotated_count": int(raw.get("rotated_count") or 0),
                "updated_at": str(raw.get("updated_at") or ""),
            }
        except Exception:
            return default_state

    def _save_quick_runner_state(self, st: dict[str, Any]) -> None:
        payload = {
            "conversation_id": str(st.get("conversation_id") or "").strip(),
            "handled_task_ids": [str(x).strip() for x in (st.get("handled_task_ids") or []) if str(x).strip()],
            "max_tasks_per_session": max(1, int(st.get("max_tasks_per_session") or QUICK_RUNNER_MAX_TASKS_PER_SESSION)),
            "rotated_count": int(st.get("rotated_count") or 0),
            "updated_at": _now_iso(),
        }
        _atomic_write_json(self.quick_runner_state_path, payload)

    def get_quick_runner_batch_info(self) -> dict[str, Any]:
        with self._quick_runner_lock():
            db = self.get_doorbell_status(QUICK_RUNNER_ID)
            st = self._load_quick_runner_state()
            db_cid = str(db.get("conversation_id") or "").strip()
            st_cid = str(st.get("conversation_id") or "").strip()
            if db.get("online") and db_cid and st_cid and db_cid != st_cid:
                count = 0
                active_cid = db_cid
            else:
                count = len(st.get("handled_task_ids") or [])
                active_cid = db_cid or st_cid
            return {
                "online": bool(db.get("online")),
                "conversation_id": active_cid,
                "handled_count": count,
                "max_tasks": int(st.get("max_tasks_per_session") or QUICK_RUNNER_MAX_TASKS_PER_SESSION),
                "rotated_count": int(st.get("rotated_count") or 0),
            }

    @staticmethod
    def _direct_create_conversation(
        *,
        addr: str,
        csrf: str,
        project_id: str,
        title: str,
        model: str,
        prompt: str,
        tags: list[str] | None = None,
    ) -> tuple[bool, str, str]:
        base_url = addr if addr.startswith(("http://", "https://")) else f"http://{addr}"
        headers = {
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        }
        tried: list[str] = [model or DEFAULT_DISCUSSION_MODEL]
        if tried[0] != "pro":
            tried.append("pro")
        last_err = ""
        for cand_model in tried:
            payload: dict[str, Any] = {
                "title": title,
                "model": cand_model,
                "tags": tags or ["zywoo-note-chat"],
                "prompt": [{"text": prompt}],
            }
            if project_id and project_id != "outside-of-project":
                payload["projectId"] = project_id
            req = urllib.request.Request(
                f"{base_url}/product.v1.ConversationService/CreateConversation",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                conv_obj = body.get("conversation") if isinstance(body, dict) else None
                new_cid = str((conv_obj or {}).get("id") or (body or {}).get("id") or "").strip()
                if new_cid:
                    return True, new_cid, cand_model
                last_err = "会话接口未返回 conversation.id"
            except urllib.error.HTTPError as he:
                err_txt = ""
                try:
                    err_txt = he.read().decode("utf-8", errors="ignore")[:180]
                except Exception:
                    pass
                last_err = f"HTTP {he.code}: {err_txt or he.reason}"
                if he.code != 400:
                    break
            except Exception as exc:
                last_err = str(exc)
                break
        return False, "", last_err or "请求失败"

    def spawn_ai_discussion(
        self,
        task_id: str,
        model: str = DEFAULT_DISCUSSION_MODEL,
        bridge_timeout: float = 4.5,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            prompt = self._build_discussion_prompt(task)
            conv_title = f"讨论：{str(task.get('title') or '')[:26]}"
            target_model = (model or DEFAULT_DISCUSSION_MODEL).strip()

        addr = (os.environ.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
        csrf = (os.environ.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
        project_id = (os.environ.get("ANTIGRAVITY_PROJECT_ID") or "").strip()

        ok = False
        new_cid = ""
        used_model = target_model
        err_msg = ""

        # Channel 1: Direct local ConversationService when running with LS env
        if addr and csrf:
            ok, new_cid, res_info = self._direct_create_conversation(
                addr=addr,
                csrf=csrf,
                project_id=project_id,
                title=conv_title,
                model=target_model,
                prompt=prompt,
            )
            if ok:
                used_model = res_info
            else:
                err_msg = res_info
        # Channel 2: Silent zero-token bridge through online quick-runner doorbell
        elif self.get_doorbell_status(QUICK_RUNNER_ID)["online"]:
            req_id = uuid.uuid4().hex[:10]
            req_path = self.triggers_dir / "__spawn_chat__.json"
            res_path = self.triggers_dir / f"__spawn_chat_res_{req_id}.json"
            _atomic_write_json(
                req_path,
                {
                    "req_id": req_id,
                    "title": conv_title,
                    "model": target_model,
                    "prompt": prompt,
                    "created_at": _now_iso(),
                },
            )
            deadline = time.monotonic() + max(0.5, bridge_timeout)
            while time.monotonic() < deadline:
                if res_path.exists():
                    try:
                        res_obj = json.loads(res_path.read_text(encoding="utf-8"))
                        res_path.unlink(missing_ok=True)
                    except Exception:
                        res_obj = {}
                    if isinstance(res_obj, dict) and res_obj.get("ok"):
                        ok = True
                        new_cid = str(res_obj.get("conversation_id") or "").strip()
                        used_model = str(res_obj.get("model") or target_model).strip()
                    else:
                        err_msg = str((res_obj or {}).get("error") or "桥接创建会话失败")
                    break
                time.sleep(0.15)
            else:
                try:
                    req_path.unlink(missing_ok=True)
                except OSError:
                    pass
                err_msg = "等待快办会话静默桥接超时，请确认快办门铃是否仍在后台待命。"
        else:
            err_msg = "当前未检测到可用本地会话通道（请先在 Antigravity 点亮「接入快办会话」0-Token 门铃）。"

        if not ok or not new_cid:
            return {
                "ok": False,
                "error": err_msg or "未能拉起 AI 讨论会话",
                "fallback_prompt": prompt,
                "task_id": task_id,
                "title": conv_title,
            }

        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is not None:
                target["conversation_id"] = new_cid
                target["updated_at"] = _now_iso()
                self._append_run_log(target, f"已自动拉起独立 AI 讨论会话（模型 {used_model}）", level="info")
                self._save_tasks(tasks)
        return {
            "ok": True,
            "conversation_id": new_cid,
            "model": used_model,
            "task_id": task_id,
            "title": conv_title,
        }

    def ring_doorbell(self, task_id: str, extra_resolution_note: str = "") -> dict[str, Any]:
        """Enqueue trigger file into Outbox FIFO to wake the dedicated session."""
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            db = self.get_doorbell_status(task_id)
            if not db["online"]:
                raise RuntimeError("专属会话门铃当前离线，请在对应项目会话中先点一次门铃接入。")
            prompt = self.build_dispatch_prompt(
                task_id,
                extra_resolution_note=extra_resolution_note,
                attach_doorbell_loop=True,
            )
            enqueue_trigger(
                self.triggers_dir,
                task_id,
                {
                    "trigger_id": f"trg_{uuid.uuid4().hex[:8]}",
                    "task_id": task_id,
                    "created_at": _now_iso(),
                    "prompt": prompt,
                },
            )
            return self.mark_task_running(task_id, ack=False)

    def ring_quick_runner(self, task_id: str) -> dict[str, Any]:
        """Dispatch a one-off task to the quick-runner Outbox FIFO, rotating cleanly every N unique cards."""
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            db = self.get_doorbell_status(QUICK_RUNNER_ID)
            if not db["online"]:
                raise RuntimeError("日常快办通用会话当前离线，请先在该会话点一次「接入快办会话」待命。")

            with self._quick_runner_lock():
                st = self._load_quick_runner_state()
                db_cid = str(db.get("conversation_id") or "").strip()
                st_cid = str(st.get("conversation_id") or "").strip()
                if db_cid and st_cid != db_cid:
                    st["conversation_id"] = db_cid
                    st["handled_task_ids"] = []

                handled = [str(x) for x in (st.get("handled_task_ids") or []) if x]
                max_tasks = max(1, int(st.get("max_tasks_per_session") or QUICK_RUNNER_MAX_TASKS_PER_SESSION))

                should_save_state = False
                if task_id in handled:
                    rotate_session = False
                    if db_cid and not st_cid:
                        st["conversation_id"] = db_cid
                        should_save_state = True
                elif len(handled) >= max_tasks:
                    rotate_session = True
                else:
                    rotate_session = False
                    handled.append(task_id)
                    st["handled_task_ids"] = handled
                    if db_cid:
                        st["conversation_id"] = db_cid
                    should_save_state = True

                quick_prompt = self.build_quick_prompt(task_id, attach_quick_doorbell=True)
                enqueue_trigger(
                    self.triggers_dir,
                    QUICK_RUNNER_ID,
                    {
                        "trigger_id": f"trg_{uuid.uuid4().hex[:8]}",
                        "task_id": QUICK_RUNNER_ID,
                        "target_task_id": task_id,
                        "rotate_session": rotate_session,
                        "max_tasks_per_session": max_tasks,
                        "session_title": f"AI快办批#{int(st.get('rotated_count') or 0) + (2 if rotate_session else 1)}",
                        "created_at": _now_iso(),
                        "prompt": quick_prompt,
                    },
                )
                # Persist state only AFTER trigger enqueue succeeds
                if should_save_state:
                    self._save_quick_runner_state(st)

            return self.mark_task_running(task_id, ack=False)

    def mark_task_running(
        self,
        task_id: str,
        conversation_id: str | None = None,
        session_label: str = "",
        *,
        ack: bool = False,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            now = _now_iso()
            target["status"] = "running"
            target["dispatch_ack"] = "acked" if ack else (target.get("dispatch_ack") or "queued")
            if ack:
                target["acked_at"] = now
            if not target.get("running_started_at"):
                target["running_started_at"] = now
            if conversation_id:
                target["conversation_id"] = conversation_id
            if session_label.strip():
                target["session_label"] = session_label.strip()
            target["updated_at"] = now
            self._save_tasks(tasks)
            return target

    def set_task_gemini_runtime(
        self,
        task_id: str,
        *,
        pid: int | None = None,
        clear_pid: bool = False,
        session_id: str | None = None,
        log: str | None = None,
        engine: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            now = _now_iso()
            if clear_pid:
                target["runner_pid"] = None
            elif pid is not None:
                target["runner_pid"] = int(pid)
            if session_id is not None and session_id.strip():
                target["gemini_session_id"] = session_id.strip()
            if log is not None:
                target["runner_log"] = log.strip()
            if engine is not None:
                target["runner_engine"] = engine.strip()
            if status in {"todo", "running", "review", "done"}:
                target["status"] = status
                if status == "running":
                    target["dispatch_ack"] = "acked"
                    if not target.get("running_started_at"):
                        target["running_started_at"] = now
                else:
                    target["running_started_at"] = None
                    target["dispatch_ack"] = ""
            target["updated_at"] = now
            self._save_tasks(tasks)
            return target

    def cancel_task_running(self, task_id: str) -> dict[str, Any]:
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            pid = target.get("runner_pid")
            if pid:
                try:
                    if sys.platform == "win32":
                        subprocess.run(
                            ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
                            capture_output=True,
                            timeout=5,
                        )
                    else:
                        os.kill(int(pid), 15)
                except Exception:
                    pass
                target["runner_pid"] = None

            removed_quick = cancel_triggers_for_task(self.triggers_dir, task_id)
            if removed_quick > 0:
                with self._quick_runner_lock():
                    st = self._load_quick_runner_state()
                    handled = [x for x in (st.get("handled_task_ids") or []) if x != task_id]
                    if len(handled) != len(st.get("handled_task_ids") or []):
                        st["handled_task_ids"] = handled
                        self._save_quick_runner_state(st)

            target["running_started_at"] = None
            target["dispatch_ack"] = ""
            if target["status"] == "running":
                target["status"] = "review" if (target.get("ai_summary") or target.get("conflicts")) else "todo"
            self._append_run_log(target, "已手动中止本次 AI 处理", level="warn")
            target["updated_at"] = _now_iso()
            self._save_tasks(tasks)
            return target

    def switch_project_stage(
        self,
        task_id: str,
        target_stage: str,
        *,
        spawn_new_session: bool = False,
        model: str = DEFAULT_DISCUSSION_MODEL,
        bridge_timeout: float = 5.0,
    ) -> dict[str, Any]:
        """Switch a long-term project's stage (L1/L2/L3) and optionally spawn a clean new AGY session."""
        from domains.guardrails import STAGE_METADATA, normalize_project_stage

        stage_code = normalize_project_stage(target_stage)
        meta = STAGE_METADATA[stage_code]

        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            prev_stage = normalize_project_stage(target.get("project_stage"))
            old_cid = str(target.get("conversation_id") or "").strip()
            target["project_stage"] = stage_code
            target["updated_at"] = _now_iso()
            self._append_run_log(
                target,
                f"项目阶段切换：{prev_stage} → {stage_code}（{meta['title']}）",
                level="info",
            )
            self._save_tasks(tasks)

        result: dict[str, Any] = {
            "ok": True,
            "task_id": task_id,
            "prev_stage": prev_stage,
            "stage": stage_code,
            "stage_label": meta["label"],
            "spawned": False,
            "conversation_id": old_cid,
            "fallback_prompt": "",
        }
        if not spawn_new_session:
            return result

        handoff_prompt = self.build_stage_handoff_prompt(task_id, stage_code)
        conv_title = f"{str(target.get('title') or '')[:22]} · {meta['label']}"
        target_model = (model or DEFAULT_DISCUSSION_MODEL).strip()
        tags = ["zywoo-project", f"stage-{stage_code.lower()}"]

        addr = (os.environ.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
        csrf = (os.environ.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
        project_id = (os.environ.get("ANTIGRAVITY_PROJECT_ID") or "").strip()

        ok = False
        new_cid = ""
        err_msg = ""

        if addr and csrf:
            ok, new_cid, res_info = self._direct_create_conversation(
                addr=addr,
                csrf=csrf,
                project_id=project_id,
                title=conv_title,
                model=target_model,
                prompt=handoff_prompt,
                tags=tags,
            )
            if not ok:
                err_msg = res_info
        elif self.get_doorbell_status(QUICK_RUNNER_ID)["online"]:
            req_id = uuid.uuid4().hex[:10]
            req_path = self.triggers_dir / "__spawn_chat__.json"
            res_path = self.triggers_dir / f"__spawn_chat_res_{req_id}.json"
            _atomic_write_json(
                req_path,
                {
                    "req_id": req_id,
                    "title": conv_title,
                    "model": target_model,
                    "tags": tags,
                    "archive_conversation_id": old_cid,
                    "prompt": handoff_prompt,
                    "created_at": _now_iso(),
                },
            )
            deadline = time.monotonic() + max(0.5, bridge_timeout)
            while time.monotonic() < deadline:
                if res_path.exists():
                    try:
                        res_obj = json.loads(res_path.read_text(encoding="utf-8"))
                        res_path.unlink(missing_ok=True)
                    except Exception:
                        res_obj = {}
                    if isinstance(res_obj, dict) and res_obj.get("ok"):
                        ok = True
                        new_cid = str(res_obj.get("conversation_id") or "").strip()
                    else:
                        err_msg = str((res_obj or {}).get("error") or "桥接创建新阶段会话失败")
                    break
                time.sleep(0.15)
            else:
                try:
                    req_path.unlink(missing_ok=True)
                except OSError:
                    pass
                err_msg = "等待全局控制桥响应超时"
        else:
            err_msg = "全局门铃当前离线，已为你生成交接指令"

        if ok and new_cid:
            try:
                _atomic_write_json(self.triggers_dir / f"{task_id}.stop", {"stopped_at": _now_iso(), "new_cid": new_cid})
                (self.doorbells_dir / f"{task_id}.json").unlink(missing_ok=True)
            except OSError:
                pass
            with self._tasks_lock():
                tasks = self._load_tasks()
                t2 = next((t for t in tasks if t["id"] == task_id), None)
                if t2 is not None:
                    t2["conversation_id"] = new_cid
                    t2["session_label"] = meta["label"]
                    t2["updated_at"] = _now_iso()
                    self._append_run_log(t2, f"已自动拉起 {meta['label']} 专属新会话", level="info")
                    self._save_tasks(tasks)
            result["spawned"] = True
            result["conversation_id"] = new_cid
        else:
            result["error"] = err_msg
            result["fallback_prompt"] = handoff_prompt
        return result
