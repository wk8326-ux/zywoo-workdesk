"""Zero-token local doorbell watcher for dedicated Antigravity sessions (zywoo工作节点 v0.4).

How it works:
1. Launched as a background command inside a dedicated project conversation (e.g., 红薯节名单).
2. Writes a lightweight local heartbeat file every 4 seconds (0 LLM calls, 0 tokens).
3. Watches `data/triggers/<task_id>.json` every 0.5 seconds.
4. When the user clicks Run/Summarize from ANY view (including Global full-screen view),
   workdesk writes the trigger file. This watcher reads & deletes it, prints the prompt
   to stdout, removes its heartbeat, and exits cleanly with code 0 — which causes
   Antigravity to automatically wake up this exact owning conversation!
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request
import uuid


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for attempt in range(3):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 2:
                    raise
                time.sleep(0.05)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _read_json(path: Path) -> dict | None:
    try:
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _record_fallback_task(data_dir: Path, target_task_id: str, max_tasks: int) -> None:
    if not target_task_id:
        return
    state_path = data_dir / "quick_runner_state.json"
    cur = _read_json(state_path) or {}
    handled = [str(x).strip() for x in (cur.get("handled_task_ids") or []) if str(x).strip()]
    if target_task_id not in handled:
        handled.append(target_task_id)
    _atomic_write_json(
        state_path,
        {
            "conversation_id": str(cur.get("conversation_id") or "").strip(),
            "handled_task_ids": handled,
            "max_tasks_per_session": max(1, int(cur.get("max_tasks_per_session") or max_tasks or 5)),
            "rotated_count": int(cur.get("rotated_count") or 0),
            "updated_at": _now_iso(),
        },
    )


def _try_rotate_quick_session(
    data_dir: Path,
    prompt: str,
    target_task_id: str,
    session_title: str,
    max_tasks: int,
) -> tuple[bool, str]:
    addr = (os.environ.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
    csrf = (os.environ.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
    old_conv_id = (os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip()
    project_id = (os.environ.get("ANTIGRAVITY_PROJECT_ID") or "").strip()

    if not addr or not csrf:
        return False, "missing env"

    base_url = addr if addr.startswith(("http://", "https://")) else f"http://{addr}"
    headers = {
        "Content-Type": "application/json",
        "Connect-Protocol-Version": "1",
        "x-antigravity-csrf-token": csrf,
    }
    create_payload: dict[str, object] = {
        "title": session_title or "AI一次性任务专用会话",
        "tags": ["zywoo-quick-runner"],
        "prompt": [{"text": prompt}],
    }
    if project_id and project_id != "outside-of-project":
        create_payload["projectId"] = project_id

    try:
        req = urllib.request.Request(
            f"{base_url}/product.v1.ConversationService/CreateConversation",
            data=json.dumps(create_payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return False, str(exc)

    conv_obj = body.get("conversation") if isinstance(body, dict) else None
    new_conv_id = str((conv_obj or {}).get("id") or (body or {}).get("id") or "").strip()
    if not new_conv_id:
        return False, "empty conversation id"

    state_path = data_dir / "quick_runner_state.json"
    cur = _read_json(state_path) or {}
    _atomic_write_json(
        state_path,
        {
            "conversation_id": new_conv_id,
            "handled_task_ids": [target_task_id] if target_task_id else [],
            "max_tasks_per_session": max(1, int(max_tasks or 5)),
            "rotated_count": int(cur.get("rotated_count") or 0) + 1,
            "updated_at": _now_iso(),
        },
    )

    if old_conv_id and old_conv_id != new_conv_id:
        try:
            arch_req = urllib.request.Request(
                f"{base_url}/product.v1.ConversationService/UpdateConversation",
                data=json.dumps(
                    {
                        "conversationId": old_conv_id,
                        "annotations": {"archived": True},
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(arch_req, timeout=5):
                pass
        except Exception:
            pass

    return True, new_conv_id


def _handle_spawn_chat_request(triggers_dir: Path) -> None:
    """Silently service zero-token CreateConversation requests for personal notes without waking/exiting."""
    req_path = triggers_dir / "__spawn_chat__.json"
    if not req_path.exists():
        return
    req_data = _read_json(req_path)
    try:
        req_path.unlink(missing_ok=True)
    except OSError:
        pass
    if not isinstance(req_data, dict):
        return
    req_id = str(req_data.get("req_id") or "").strip()
    if not req_id:
        return
    res_path = triggers_dir / f"__spawn_chat_res_{req_id}.json"

    addr = (os.environ.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
    csrf = (os.environ.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
    project_id = (os.environ.get("ANTIGRAVITY_PROJECT_ID") or "").strip()
    if not addr or not csrf:
        _atomic_write_json(res_path, {"ok": False, "error": "当前门铃会话缺少本地 ConversationService 环境变量"})
        return

    base_url = addr if addr.startswith(("http://", "https://")) else f"http://{addr}"
    headers = {
        "Content-Type": "application/json",
        "Connect-Protocol-Version": "1",
        "x-antigravity-csrf-token": csrf,
    }
    title = str(req_data.get("title") or "载物随笔讨论").strip()
    prompt = str(req_data.get("prompt") or "").strip()
    model = str(req_data.get("model") or "gemini-4-hydrogen-high").strip()
    raw_tags = req_data.get("tags")
    tags = [str(t).strip() for t in raw_tags if str(t).strip()] if isinstance(raw_tags, list) and raw_tags else ["zywoo-note-chat"]
    archive_cid = str(req_data.get("archive_conversation_id") or "").strip()
    tried = [model]
    if model != "pro":
        tried.append("pro")

    last_err = ""
    for cand_model in tried:
        payload: dict[str, object] = {
            "title": title,
            "model": cand_model,
            "tags": tags,
            "prompt": [{"text": prompt}],
        }
        if project_id and project_id != "outside-of-project":
            payload["projectId"] = project_id
        try:
            req = urllib.request.Request(
                f"{base_url}/product.v1.ConversationService/CreateConversation",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            conv_obj = body.get("conversation") if isinstance(body, dict) else None
            new_cid = str((conv_obj or {}).get("id") or (body or {}).get("id") or "").strip()
            if new_cid:
                if archive_cid and archive_cid != new_cid:
                    try:
                        arch_req = urllib.request.Request(
                            f"{base_url}/product.v1.ConversationService/UpdateConversation",
                            data=json.dumps(
                                {"conversationId": archive_cid, "annotations": {"archived": True}},
                                ensure_ascii=False,
                            ).encode("utf-8"),
                            headers=headers,
                            method="POST",
                        )
                        with urllib.request.urlopen(arch_req, timeout=5):
                            pass
                    except Exception:
                        pass
                _atomic_write_json(res_path, {"ok": True, "conversation_id": new_cid, "model": cand_model})
                return
            last_err = "接口未返回 conversation.id"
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

    _atomic_write_json(res_path, {"ok": False, "error": last_err or "请求失败"})



def _pop_next_trigger(triggers_dir: Path, task_id: str) -> dict | None:
    """Pop the earliest trigger from legacy single file or Outbox FIFO queue dir."""
    candidates: list[Path] = []
    legacy = triggers_dir / f"{task_id}.json"
    if legacy.exists():
        candidates.append(legacy)
    qdir = triggers_dir / task_id
    if qdir.is_dir():
        for item in sorted(qdir.glob("*.json")):
            if not item.name.startswith("."):
                candidates.append(item)
    for cand in candidates:
        data = _read_json(cand)
        if data is not None:
            try:
                cand.unlink(missing_ok=True)
            except OSError:
                pass
            return data
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="zywoo工作节点 专属会话本地门铃")
    parser.add_argument("--task-id", required=True, help="绑定的任务 ID")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "data",
        help="工作节点数据目录",
    )
    parser.add_argument("--label", default="", help="可选会话备注名")
    args = parser.parse_args()

    task_id = args.task_id.strip()
    data_dir = args.data_dir.resolve()
    doorbells_dir = data_dir / "doorbells"
    triggers_dir = data_dir / "triggers"
    doorbells_dir.mkdir(parents=True, exist_ok=True)
    triggers_dir.mkdir(parents=True, exist_ok=True)

    hb_path = doorbells_dir / f"{task_id}.json"
    trig_path = triggers_dir / f"{task_id}.json"
    instance_id = uuid.uuid4().hex[:10]
    started_at = _now_iso()
    pid = os.getpid()
    conv_id = (os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip()

    def write_heartbeat() -> None:
        _atomic_write_json(
            hb_path,
            {
                "task_id": task_id,
                "instance_id": instance_id,
                "pid": pid,
                "label": args.label.strip(),
                "conversation_id": conv_id,
                "started_at": started_at,
                "heartbeat_at": _now_iso(),
                "heartbeat_ts": time.time(),
            },
        )

    def clear_own_heartbeat() -> None:
        cur = _read_json(hb_path)
        if cur and cur.get("instance_id") == instance_id:
            try:
                hb_path.unlink(missing_ok=True)
            except OSError:
                pass

    write_heartbeat()
    last_hb = time.monotonic()

    try:
        while True:
            # 0. Zero-token silent bridge for spawning standalone AI discussions (quick runner only)
            if task_id == "__quick_runner__":
                try:
                    _handle_spawn_chat_request(triggers_dir)
                except Exception:
                    pass

            # 1. Check if a trigger signal arrived (legacy single file or Outbox FIFO queue)
            data = _pop_next_trigger(triggers_dir, task_id)
            if data is not None:
                clear_own_heartbeat()
                prompt = str(data.get("prompt") or "").strip()
                rotate_session = bool(data.get("rotate_session"))
                target_tid = str(data.get("target_task_id") or "").strip()
                session_title = str(data.get("session_title") or "AI一次性任务专用会话").strip()
                max_tasks = int(data.get("max_tasks_per_session") or 5)

                if task_id == "__quick_runner__" and rotate_session and prompt:
                    rotated, info = _try_rotate_quick_session(
                        data_dir=data_dir,
                        prompt=prompt,
                        target_task_id=target_tid,
                        session_title=session_title,
                        max_tasks=max_tasks,
                    )
                    if rotated:
                        print(f"[ZYWOO_DOORBELL_HANDOFF_DONE] task_id={task_id} new_conversation_id={info}")
                        print("=" * 60)
                        print(f"本快办会话已满 {max_tasks} 个独立任务，系统已自动将新任务交接至全新 0-Token 快办会话（{info}）并归档本会话。")
                        print("请勿执行新任务、请勿重新启动门铃，只需简短回复“已交接归档”并结束本回合即可。")
                        print("=" * 60)
                        sys.stdout.flush()
                        return
                    _record_fallback_task(data_dir, target_tid, max_tasks)

                print(f"[ZYWOO_DOORBELL_WAKE] task_id={task_id} triggered_at={data.get('created_at', _now_iso())}")
                print("=" * 60)
                print(prompt or f"请立即处理任务 {task_id} 的最新待汇总变更。")
                print("=" * 60)
                sys.stdout.flush()
                return

            # 2. Periodic heartbeat & takeover check (if a newer doorbell replaced us, exit quietly)
            now_mono = time.monotonic()
            if now_mono - last_hb >= 4.0:
                stop_flag = triggers_dir / f"{task_id}.stop"
                if stop_flag.exists():
                    try:
                        stop_flag.unlink(missing_ok=True)
                    except OSError:
                        pass
                    clear_own_heartbeat()
                    return
                cur = _read_json(hb_path)
                if cur and cur.get("instance_id") not in (None, instance_id):
                    # Superseded by a newer doorbell in the same or updated session
                    return
                write_heartbeat()
                last_hb = now_mono

            time.sleep(0.5)
    except KeyboardInterrupt:
        clear_own_heartbeat()
    finally:
        clear_own_heartbeat()


if __name__ == "__main__":
    main()
