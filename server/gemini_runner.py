"""Background Gemini CLI runner & session/resume coordinator for zywoo工作节点 (v0.6)."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

from storage import WorkdeskStorage


def find_gemini_executable() -> str:
    """Locate the installed gemini CLI executable on Windows or POSIX."""
    for candidate in ("gemini.cmd", "gemini"):
        found = shutil.which(candidate)
        if found:
            return found
    return ""


def _parse_result_json_block(text: str) -> dict[str, Any] | None:
    """Extract WORKDESK_RESULT_JSON_START ... WORKDESK_RESULT_JSON_END payload from assistant response."""
    if not text:
        return None
    m = re.search(
        r"WORKDESK_RESULT_JSON_START\s*(.*?)\s*WORKDESK_RESULT_JSON_END",
        text,
        flags=re.DOTALL,
    )
    candidates: list[str] = []
    if m:
        raw_inner = m.group(1).strip()
        raw_inner = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_inner, flags=re.IGNORECASE).strip()
        candidates.append(raw_inner)
    # Fallback: last fenced json block containing "summary"
    for block in reversed(re.findall(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)):
        if '"summary"' in block:
            candidates.append(block.strip())

    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict) and ("summary" in obj or "artifact_paths" in obj):
                return obj
        except Exception:
            continue
    return None


def _format_stats_summary(model_name: str, stats: dict[str, Any], elapsed_sec: float) -> str:
    """Build concise, readable telemetry summary for token/quota awareness."""
    parts: list[str] = []
    if model_name:
        parts.append(model_name)
    parts.append(f"{elapsed_sec:.1f}s")

    total_in = 0
    total_out = 0
    total_cached = 0
    if isinstance(stats, dict):
        # Gemini CLI stream-json result stats can hold flat totals or per-model maps
        models_map = stats.get("models")
        if isinstance(models_map, dict):
            for mv in models_map.values():
                if not isinstance(mv, dict):
                    continue
                toks = mv.get("tokens") if isinstance(mv.get("tokens"), dict) else mv
                total_in += int(toks.get("input") or toks.get("prompt") or 0)
                total_out += int(toks.get("output") or toks.get("candidates") or 0)
                total_cached += int(toks.get("cached") or 0)
        if total_in == 0 and total_out == 0:
            total_in = int(stats.get("input_tokens") or stats.get("prompt_tokens") or 0)
            total_out = int(stats.get("output_tokens") or stats.get("candidates_tokens") or 0)
            total_cached = int(stats.get("cached_tokens") or 0)

    if total_in or total_out:
        tok_str = f"输入 {total_in}"
        if total_cached:
            tok_str += f"(缓存 {total_cached})"
        tok_str += f" · 输出 {total_out}"
        parts.append(tok_str)
    return " · ".join(parts)


class GeminiCliRunner:
    """Thread-safe non-blocking executor running `gemini` CLI in headless stream-json mode."""

    def __init__(self, storage: WorkdeskStorage, default_timeout_sec: int = 600) -> None:
        self.storage = storage
        self.default_timeout_sec = default_timeout_sec
        self._threads_lock = threading.Lock()
        self._active_threads: dict[str, threading.Thread] = {}

    def _resolve_task_paths(self, task: dict[str, Any]) -> tuple[Path, list[Path]]:
        """Choose safe working directory and extra --include-directories list."""
        inbox_task_dir = (self.storage.inbox_dir / task["id"]).resolve()
        inbox_task_dir.mkdir(parents=True, exist_ok=True)
        out_dir = inbox_task_dir / "输出"
        out_dir.mkdir(parents=True, exist_ok=True)

        extra_dirs: list[Path] = []
        ws_str = (task.get("workspace_dir") or "").strip()
        pb = self.storage.get_playbook(task["playbook_id"]) if task.get("playbook_id") else None

        cwd = inbox_task_dir
        if ws_str and Path(ws_str).exists() and Path(ws_str).is_dir():
            cwd = Path(ws_str).resolve()
        elif pb and pb.get("template_path"):
            tp = Path(str(pb["template_path"])).resolve()
            if tp.exists():
                cwd = tp.parent if tp.is_file() else tp

        if inbox_task_dir != cwd:
            extra_dirs.append(inbox_task_dir)
        if pb and pb.get("template_path"):
            tp = Path(str(pb["template_path"])).resolve()
            tp_dir = tp.parent if tp.suffix else tp
            if tp_dir.exists() and tp_dir != cwd and tp_dir not in extra_dirs:
                extra_dirs.append(tp_dir)
        for n in task.get("timeline") or []:
            if n.get("kind") == "file" and n.get("path"):
                fp = Path(str(n["path"])).resolve()
                pdir = fp.parent if fp.parent.exists() else None
                if pdir and pdir != cwd and pdir not in extra_dirs:
                    extra_dirs.append(pdir)
        return cwd, extra_dirs

    def start_task(
        self,
        task_id: str,
        *,
        extra_resolution_note: str = "",
        timeout_sec: int | None = None,
        allow_mcp: bool = True,
    ) -> dict[str, Any]:
        """Start Gemini CLI execution in background and return immediately with running task state."""
        exe = find_gemini_executable()
        if not exe:
            raise RuntimeError("未检测到 gemini CLI，请先执行 npm install -g @google/gemini-cli")

        task = self.storage.get_task(task_id)
        if task is None:
            raise KeyError(f"Task not found: {task_id}")
        if task.get("status") == "running":
            return task

        with self._threads_lock:
            existing = self._active_threads.get(task_id)
            if existing and existing.is_alive():
                return self.storage.get_task(task_id) or task

        mode = self.storage.classify_task_mode(task)
        if mode == "personal":
            raise ValueError("普通待办无需 AI 处理；如需持续汇总，请先绑定目录、关联经验或在菜单中转为专属持续会话。")

        prev_session = (task.get("gemini_session_id") or "").strip() if mode == "dedicated" else ""
        is_resume = bool(prev_session)
        prompt_text = self.storage.build_gemini_prompt(
            task_id,
            extra_resolution_note=extra_resolution_note,
            is_resume=is_resume,
        )
        # Re-read task after build_gemini_prompt (may have auto-backed up master file)
        task = self.storage.get_task(task_id) or task
        cwd, extra_dirs = self._resolve_task_paths(task)
        pre_updated_at = str(task.get("updated_at") or "")
        out_dir = (self.storage.inbox_dir / task_id / "输出").resolve()
        pre_out_mtimes = {
            p.resolve(): p.stat().st_mtime
            for p in out_dir.glob("*")
            if p.is_file()
        }

        updated = self.storage.set_task_gemini_runtime(
            task_id,
            engine="gemini_cli",
            status="running",
            log="已通过 Gemini CLI 调度中（准备上下文…）",
        )

        effective_timeout = int(timeout_sec or self.default_timeout_sec)

        worker = threading.Thread(
            target=self._run_worker,
            name=f"gemini-{task_id}",
            kwargs={
                "exe": exe,
                "task_id": task_id,
                "mode": mode,
                "prompt_text": prompt_text,
                "cwd": cwd,
                "extra_dirs": extra_dirs,
                "resume_session_id": prev_session,
                "pre_updated_at": pre_updated_at,
                "out_dir": out_dir,
                "pre_out_mtimes": pre_out_mtimes,
                "timeout_sec": effective_timeout,
                "allow_mcp": allow_mcp,
            },
            daemon=True,
        )
        with self._threads_lock:
            self._active_threads[task_id] = worker
        worker.start()
        return updated

    def wait_for_task(self, task_id: str, timeout: float | None = None) -> bool:
        """Block until the background worker thread for task_id finishes (mainly for E2E tests)."""
        with self._threads_lock:
            th = self._active_threads.get(task_id)
        if th is None:
            return True
        th.join(timeout=timeout)
        return not th.is_alive()

    def _run_worker(
        self,
        *,
        exe: str,
        task_id: str,
        mode: str,
        prompt_text: str,
        cwd: Path,
        extra_dirs: list[Path],
        resume_session_id: str,
        pre_updated_at: str,
        out_dir: Path,
        pre_out_mtimes: dict[Path, float],
        timeout_sec: int,
        allow_mcp: bool,
    ) -> None:
        started_ts = time.time()
        log_path = self.storage.logs_dir / f"{task_id}.log"
        self.storage.logs_dir.mkdir(parents=True, exist_ok=True)

        cmd: list[str] = [
            exe,
            "-p",
            "",
            "--output-format",
            "stream-json",
            "--approval-mode",
            "yolo",
            "--skip-trust",
        ]
        if resume_session_id:
            cmd.extend(["--resume", resume_session_id])
        if extra_dirs:
            cmd.append("--include-directories")
            cmd.extend(str(d) for d in extra_dirs)
        if allow_mcp:
            cmd.extend(["--allowed-mcp-server-names", "workdesk"])

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        captured_session_id = resume_session_id
        model_name = ""
        assistant_chunks: list[str] = []
        error_lines: list[str] = []
        raw_lines: list[str] = []
        result_stats: dict[str, Any] = {}
        rc = -1
        timed_out = False
        cancelled_externally = False

        try:
            creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                creationflags=creationflags,
            )
            self.storage.set_task_gemini_runtime(
                task_id,
                pid=proc.pid,
                engine="gemini_cli",
                log="Gemini CLI 运行中…",
            )

            assert proc.stdin is not None
            proc.stdin.write(prompt_text)
            proc.stdin.close()

            deadline = started_ts + timeout_sec
            last_ui_log_ts = 0.0

            def _reader() -> None:
                nonlocal captured_session_id, model_name, result_stats, last_ui_log_ts
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    line = raw_line.rstrip("\r\n")
                    raw_lines.append(line)
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        ev = json.loads(stripped)
                    except Exception:
                        if "Please set an Auth method" in stripped or "Error" in stripped:
                            error_lines.append(stripped)
                        continue
                    if not isinstance(ev, dict):
                        continue

                    ev_type = str(ev.get("type") or "")
                    if ev_type == "init":
                        sid = str(ev.get("session_id") or "").strip()
                        mdl = str(ev.get("model") or "").strip()
                        if sid:
                            captured_session_id = sid
                        if mdl:
                            model_name = mdl
                        self.storage.set_task_gemini_runtime(
                            task_id,
                            session_id=sid if (sid and mode == "dedicated") else None,
                            log=f"已连接 {model_name or 'Gemini'}，正在分析并执行…",
                        )
                    elif ev_type == "message":
                        if ev.get("role") == "assistant":
                            content = ev.get("content")
                            if isinstance(content, str) and content:
                                assistant_chunks.append(content)
                            elif isinstance(content, list):
                                for part in content:
                                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                                        assistant_chunks.append(part["text"])
                    elif ev_type == "tool_use":
                        tool_name = str(ev.get("tool_name") or ev.get("name") or "tool")
                        now_ts = time.time()
                        if now_ts - last_ui_log_ts >= 1.2:
                            last_ui_log_ts = now_ts
                            self.storage.set_task_gemini_runtime(
                                task_id,
                                log=f"正在执行步骤：{tool_name}…",
                            )
                    elif ev_type == "error":
                        msg = str(ev.get("message") or ev.get("error") or ev)
                        if msg:
                            error_lines.append(msg)
                    elif ev_type == "result":
                        if isinstance(ev.get("stats"), dict):
                            result_stats = ev["stats"]
                        if ev.get("status") == "error" and ev.get("error"):
                            error_lines.append(str(ev["error"]))

            reader_thread = threading.Thread(target=_reader, daemon=True)
            reader_thread.start()

            while proc.poll() is None:
                cur_task = self.storage.get_task(task_id)
                if cur_task is None or cur_task.get("status") != "running":
                    cancelled_externally = True
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    break
                if time.time() > deadline:
                    timed_out = True
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    break
                time.sleep(0.35)

            reader_thread.join(timeout=5)
            rc = proc.wait(timeout=5) if proc.poll() is None else int(proc.returncode or 0)
        except Exception as exc:
            error_lines.append(str(exc))
            rc = -1
        finally:
            try:
                log_path.write_text("\n".join(raw_lines), encoding="utf-8")
            except OSError:
                pass
            with self._threads_lock:
                self._active_threads.pop(task_id, None)

        if cancelled_externally:
            self.storage.set_task_gemini_runtime(task_id, clear_pid=True, log="已手动取消执行")
            return

        elapsed = time.time() - started_ts
        stats_line = _format_stats_summary(model_name, result_stats, elapsed)
        final_text = "".join(assistant_chunks).strip()
        if not final_text and raw_lines:
            # Handle plain error JSON printed when stream-json fails early (e.g., auth code 41)
            joined_raw = "\n".join(raw_lines)
            if "Please set an Auth method" in joined_raw:
                error_lines.append("Gemini CLI 尚未登录 Google 账号（错误码 41）。请在终端运行 gemini 完成 Sign in with Google 授权。")

        if timed_out:
            self.storage.set_task_gemini_runtime(
                task_id,
                clear_pid=True,
                status="todo",
                log=f"执行超时（超过 {timeout_sec}s），已自动复位",
            )
            return

        # Save dedicated session ID for seamless --resume next time
        if captured_session_id and mode == "dedicated":
            self.storage.set_task_gemini_runtime(task_id, session_id=captured_session_id)

        # Check if Gemini CLI already invoked workdesk MCP submit_task_for_review during execution
        latest_task = self.storage.get_task(task_id)
        already_submitted = (
            latest_task is not None
            and latest_task.get("status") == "review"
            and str(latest_task.get("updated_at") or "") != pre_updated_at
        )
        if already_submitted:
            self.storage.set_task_gemini_runtime(
                task_id,
                clear_pid=True,
                engine="gemini_cli",
                log=f"已完成（{stats_line}）",
            )
            return

        if rc != 0 and not final_text:
            err_msg = error_lines[-1] if error_lines else f"Gemini CLI 退出码 {rc}"
            self.storage.set_task_gemini_runtime(
                task_id,
                clear_pid=True,
                status="todo",
                log=f"执行失败：{err_msg[:180]}",
            )
            return

        parsed = _parse_result_json_block(final_text)
        if parsed:
            summary_txt = str(parsed.get("summary") or "").strip() or "Gemini CLI 已完成处理"
            stats_delta = str(parsed.get("stats_delta") or "").strip()
            raw_arts = parsed.get("artifact_paths") or []
            art_paths: list[str] = []
            for p_item in raw_arts:
                p_str = str(p_item or "").strip()
                if p_str:
                    cand = Path(p_str)
                    if not cand.is_absolute():
                        cand = (cwd / cand).resolve()
                    art_paths.append(str(cand))
            conflicts = parsed.get("conflicts") if isinstance(parsed.get("conflicts"), list) else []
            self.storage.submit_task_for_review(
                task_id=task_id,
                summary=summary_txt,
                artifact_paths=art_paths,
                stats_delta=stats_delta,
                conflicts=conflicts,
            )
            self.storage.set_task_gemini_runtime(
                task_id,
                clear_pid=True,
                engine="gemini_cli",
                log=f"已完成（{stats_line}）",
            )
            return

        if rc == 0:
            # Fallback auto-collection when JSON block omitted: collect newly created/modified files in out_dir
            fallback_arts = [
                str(p.resolve())
                for p in sorted(out_dir.glob("*"))
                if p.is_file()
                and (
                    p.resolve() not in pre_out_mtimes
                    or p.stat().st_mtime > pre_out_mtimes[p.resolve()]
                )
            ]
            clean_summary = re.sub(r"WORKDESK_RESULT_JSON_START.*?WORKDESK_RESULT_JSON_END", "", final_text, flags=re.DOTALL).strip()
            if not clean_summary:
                clean_summary = "Gemini CLI 已处理完成"
            self.storage.submit_task_for_review(
                task_id=task_id,
                summary=clean_summary[:1200],
                artifact_paths=fallback_arts,
            )
            self.storage.set_task_gemini_runtime(
                task_id,
                clear_pid=True,
                engine="gemini_cli",
                log=f"已完成（{stats_line}）",
            )
            return

        err_msg = error_lines[-1] if error_lines else f"Gemini CLI 异常退出（code {rc}）"
        self.storage.set_task_gemini_runtime(
            task_id,
            clear_pid=True,
            status="todo",
            log=f"执行失败：{err_msg[:180]}",
        )

    def open_interactive_terminal(self, task_id: str = "") -> dict[str, Any]:
        """Launch an interactive terminal window running Gemini CLI (--resume if bound) for manual takeover or login."""
        exe = find_gemini_executable()
        if not exe:
            raise RuntimeError("未检测到 gemini CLI，请先安装 @google/gemini-cli")

        clean_id = (task_id or "").strip()
        if not clean_id or clean_id == "__login__":
            cwd = self.storage.data_dir
            sid = ""
            extra_dirs: list[Path] = []
        else:
            task = self.storage.get_task(clean_id)
            if task is None:
                raise KeyError(f"Task not found: {clean_id}")
            cwd, extra_dirs = self._resolve_task_paths(task)
            sid = (task.get("gemini_session_id") or "").strip()

        args_parts = [f"& '{exe}'"]
        if sid:
            args_parts.extend(["--resume", f"'{sid}'"])
        if extra_dirs:
            args_parts.append("--include-directories")
            args_parts.extend(f"'{d}'" for d in extra_dirs)
        ps_cmd = f"Set-Location -LiteralPath '{cwd}'; " + " ".join(args_parts)

        if sys.platform == "win32":
            subprocess.Popen(
                ["powershell.exe", "-NoExit", "-Command", ps_cmd],
                cwd=str(cwd),
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
        else:
            subprocess.Popen([exe, *(["--resume", sid] if sid else [])], cwd=str(cwd))

        return {"cwd": str(cwd), "resumed_session": sid}
