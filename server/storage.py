"""Local-first atomic storage & facade for zywoo工作节点 (v0.4)."""

from __future__ import annotations

import base64
import binascii
from datetime import date, datetime, timedelta
import hashlib
import secrets
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from typing import Any

from dispatch.agy_adapter import (
    DEFAULT_DISCUSSION_MODEL,
    DispatchMixin,
    QUICK_RUNNER_ID,
    QUICK_RUNNER_MAX_TASKS_PER_SESSION,
    cancel_triggers_for_task,
    enqueue_trigger,
    has_pending_trigger,
    list_queued_triggers,
)
from domains.excel import (
    EXACT_DEPT_HEADERS,
    GENERIC_FILENAME_WORDS,
    ExcelDomainMixin,
    SPREADSHEET_EXTS,
    _col_ref_to_idx,
    _detect_header_row,
    _detect_master_file,
    _extract_dept_from_filename,
    _extract_field_value,
    _fast_read_xlsx_rows,
    _norm_header_token,
    _parse_col_placeholder,
    _read_file_headers,
    _read_rows_matrix,
    _scan_rows_for_dept,
    _strip_punct_token,
    _warmup_spreadsheet_libs,
    inspect_spreadsheet_bytes,
    inspect_spreadsheet_details,
    render_rename_template,
)
from domains.logistics import DEFAULT_REVIEW_COLORS, LogisticsStore
from domains.guardrails import (
    FieldLockStore,
    STAGE_METADATA,
    VALID_PROJECT_STAGES,
    normalize_project_stage,
)
from domains.table_audit import (
    audit_master_diff,
    auto_classify_stage_columns,
    inspect_master_table_for_stage,
    normalize_stage_columns,
    read_sheet_table,
    visible_columns_for_stage,
)
from interrupts import (
    CATEGORY_LABELS,
    InterruptsMixin,
    _infer_affected_count,
    _infer_conflict_action_tag,
    triage_interrupts,
)
from prompts import (
    DEFAULT_OPTIMIZER_SYSTEM_PROMPT,
    INTERNAL_DISTILL_INSTRUCTION,
    PromptsMixin,
)
from store.file_lock import (
    InterProcessFileLock,
    _atomic_write_bytes,
    _atomic_write_json,
    _atomic_write_text,
    locked_operation,
)


VALID_STATUSES = {"todo", "running", "review", "done"}
VALID_MODES = {"template_fill", "rule_clean", "archive"}
VALID_ENGINES = {"gemini_cli", "agy"}
VALID_PERSONAL_TYPES = {"todo", "idea", "note", "link"}
DEFAULT_DISCUSSION_MODEL = "gemini-4-hydrogen-high"
QUICK_RUNNER_ID = "__quick_runner__"
QUICK_RUNNER_MAX_TASKS_PER_SESSION = 5
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
SPREADSHEET_EXTS = {".xlsx", ".xlsm", ".xls"}

DEFAULT_SHORT_TEMPLATES = [
    {"id": "tpl_summary", "name": "汇总", "content": "请汇总各分表数据，保留原格式与公式，核对关键合计后输出汇总表，并在总结中列出增减变化。"},
    {"id": "tpl_merge", "name": "合并", "content": "请按主键列对齐合并以下表格，去重并保留最新记录，标出存在冲突或缺失的字段。"},
    {"id": "tpl_extract", "name": "提取", "content": "请从文件中提取关键信息并整理为结构化表格（去重、补全格式），输出清晰易读的结果。"},
    {"id": "tpl_clean", "name": "清洗", "content": "请清洗表格中的空行、前后空格、异常格式与重复条目，不要改动已有公式与核心数值。"},
]

SEED_BOILERPLATE_PROMPTS = {
    "先到 11 月考勤旧会话右侧点「蒸馏器」，把真实母版路径和步骤沉淀进来后即可直接派发。",
    "日常无需 AI 介入的事务（如签字、盖章、电话沟通）直接记在这里，点左侧复选框即可完成。",
    "无需 AI 介入的日常事务，完成后点右侧对勾图标即可归档至回收站。",
}

EXACT_DEPT_HEADERS = {"部门", "所属部门", "部局", "部门名称", "申报部门", "报名部门", "所在部门"}
GENERIC_FILENAME_WORDS = (
    "2026年度", "2026年", "2026", "红薯节", "报名汇总表", "报名表", "邀请名单", "名单", "统计表", "汇总表", "新", "修改版", "更新版"
)

def _now() -> datetime:
    return datetime.now().astimezone()


def _now_iso() -> str:
    return _now().isoformat(timespec="seconds")


def _today_str() -> str:
    return _now().strftime("%Y-%m-%d")


def _time_label(dt: datetime | None = None) -> str:
    d = dt or _now()
    return d.strftime("%m-%d %H:%M")


def _stamp_10(dt: datetime | None = None) -> str:
    """Return YYMMDDHHMM timestamp, e.g., 2612010940."""
    d = dt or _now()
    return d.strftime("%y%m%d%H%M")


_WEEKDAY_MAP = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _extract_clock(text: str) -> str:
    m_colon = re.search(r"(上午|早上|下午|傍晚|晚上)?\s*(?<!\d)(\d{1,2})[:：](\d{2})(?!\d)", text)
    if m_colon:
        period = m_colon.group(1) or ""
        hh, mm = int(m_colon.group(2)), int(m_colon.group(3))
        if period in {"下午", "傍晚", "晚上"} and hh < 12:
            hh += 12
        elif period in {"上午", "早上"} and hh == 12:
            hh = 0
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return f"{hh:02d}:{mm:02d}"

    m_cn = re.search(r"(上午|早上|下午|傍晚|晚上)?\s*(?<!\d)(\d{1,2})\s*点(?:\s*(半)|(\d{1,2})\s*分?)?", text)
    if m_cn:
        period = m_cn.group(1) or ""
        hh = int(m_cn.group(2))
        mm = 30 if m_cn.group(3) else int(m_cn.group(4) or 0)
        if period in {"下午", "傍晚", "晚上"} and hh < 12:
            hh += 12
        elif period in {"上午", "早上"} and hh == 12:
            hh = 0
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return f"{hh:02d}:{mm:02d}"
    return ""


def _clean_filename_title(filename: str) -> str:
    """Extract a clean card title from a filename by stripping suffix and duplicate indexes like (1)/(2)."""
    stem = Path(filename or "").stem.strip()
    cleaned = re.sub(r"[\(（]\s*\d+\s*[\)）]", "", stem)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or stem or "新建文件任务"


def extract_due_from_text(text: str, anchor_iso: str | None = None, ignore_past: bool = True) -> str:
    """Extract due date (YYYY-MM-DD or YYYY-MM-DD HH:MM) from Chinese natural language task title."""
    s = (text or "").strip()
    if not s:
        return ""
    anchor_dt = _now()
    if anchor_iso:
        try:
            anchor_dt = datetime.fromisoformat(anchor_iso)
        except ValueError:
            pass
    base_date = anchor_dt.date()
    target: date | None = None

    # 1. Explicit YYYY-MM-DD / YYYY年M月D日
    m_ymd = re.search(r"(20\d{2})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*[日号]?", s)
    if m_ymd:
        target = _safe_date(int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3)))

    # 2. Relative day keywords
    if target is None:
        if "大后天" in s:
            target = base_date + timedelta(days=3)
        elif "后天" in s:
            target = base_date + timedelta(days=2)
        elif any(k in s for k in ("明天", "明日", "明早", "明晚")):
            target = base_date + timedelta(days=1)
        elif any(k in s for k in ("今天", "今日", "今晚", "当天")):
            target = base_date

    # 3. Weekday expressions
    if target is None:
        m_wd = re.search(r"(下周|本周|这周|周|星期)([一二三四五六日天])", s)
        if m_wd:
            prefix, wd_char = m_wd.group(1), m_wd.group(2)
            target_wd = _WEEKDAY_MAP[wd_char]
            cur_wd = base_date.weekday()
            if prefix == "下周":
                delta = (7 - cur_wd) + target_wd
            else:
                delta = target_wd - cur_wd
                if delta < 0 and prefix in {"周", "星期"}:
                    delta += 7
            target = base_date + timedelta(days=delta)

    # 4. Chinese M月D日 / M月D号
    if target is None:
        m_md = re.search(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", s)
        if m_md:
            mm, dd = int(m_md.group(1)), int(m_md.group(2))
            cand = _safe_date(base_date.year, mm, dd)
            if cand is not None:
                if (base_date - cand).days > 60:
                    cand_next = _safe_date(base_date.year + 1, mm, dd)
                    if cand_next is not None:
                        cand = cand_next
                target = cand

    # 5. Deadline day-of-month with explicit cue (e.g., 截止15号 / 15号前)
    if target is None:
        m_dom = re.search(
            r"(?:截止|到期|最晚)[:：\s]*(\d{1,2})\s*[日号]|(?<!\d)(\d{1,2})\s*[日号]\s*(?:前|之前|截止|到期)",
            s,
        )
        if m_dom:
            dd = int(m_dom.group(1) or m_dom.group(2))
            cand = _safe_date(base_date.year, base_date.month, dd)
            if cand is not None and cand < base_date:
                ny = base_date.year + (1 if base_date.month == 12 else 0)
                nm = 1 if base_date.month == 12 else (base_date.month + 1)
                cand = _safe_date(ny, nm, dd) or cand
            target = cand

    # 6. Slash date M/D
    if target is None:
        m_slash = re.search(r"(?<![\d/.-])(\d{1,2})/(\d{1,2})(?![\d/])", s)
        if m_slash:
            mm, dd = int(m_slash.group(1)), int(m_slash.group(2))
            cand = _safe_date(base_date.year, mm, dd)
            if cand is not None:
                if (base_date - cand).days > 60:
                    cand = _safe_date(base_date.year + 1, mm, dd) or cand
                target = cand

    if target is None:
        return ""
    if ignore_past and target < base_date:
        return ""
    clock = _extract_clock(s)
    return f"{target.isoformat()} {clock}" if clock else target.isoformat()


def _normalize_due_str(raw_due: str) -> str:
    s = (raw_due or "").strip().replace("T", " ")
    if not s:
        return ""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}))?", s)
    if m:
        return f"{m.group(1)} {m.group(2)}" if m.group(2) else m.group(1)
    return extract_due_from_text(s)


def _extract_urls(text: str) -> list[str]:
    """Extract unique http/https URLs in order, trimming trailing CJK/ASCII punctuation."""
    s = (text or "").strip()
    if not s:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"https?://[^\s<>\"'，。；！？、）】》]+", s, flags=re.IGNORECASE):
        url = m.group(0).rstrip(".,;:!?)")
        if url and url not in seen:
            seen.add(url)
            found.append(url)
    return found


def _extract_hashtags(text: str) -> list[str]:
    """Extract up to 6 unique #tags (avoiding URL anchors)."""
    s = (text or "").strip()
    if not s:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"(?:^|\s)#([^\s#，。；！？、/\\]{1,16})", s):
        tag = m.group(1).strip()
        if tag and tag not in seen:
            seen.add(tag)
            found.append(tag)
            if len(found) >= 6:
                break
    return found


def _normalize_remind_at(raw: str) -> str:
    """Normalize reminder timestamp to local 'YYYY-MM-DDTHH:MM' or empty string."""
    s = (raw or "").strip().replace(" ", "T")
    if not s:
        return ""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})", s)
    if not m:
        return ""
    try:
        datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M")
        return f"{m.group(1)}T{m.group(2)}"
    except ValueError:
        return ""


def send_windows_toast(title: str, body: str = "") -> dict[str, Any]:
    """Fire a non-intrusive bottom-right native Windows WinRT Toast notification (stdlib only)."""
    if sys.platform != "win32":
        return {"ok": False, "error": "仅支持 Windows 平台系统弹窗提醒"}
    clean_title = _xml_escape((title or "载物随笔提醒").strip()[:120])
    clean_body = _xml_escape((body or "").strip()[:240])
    body_xml = f"<text>{clean_body}</text>" if clean_body else ""
    toast_xml = (
        '<toast duration="short">'
        "<visual><binding template=\"ToastGeneric\">"
        f"<text>{clean_title}</text>{body_xml}"
        "</binding></visual>"
        '<audio src="ms-winsoundevent:Notification.Default"/>'
        "</toast>"
    )
    ps_script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null\n"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null\n"
        "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument\n"
        f"$xml.LoadXml('{toast_xml}')\n"
        "$toast = New-Object Windows.UI.Notifications.ToastNotification $xml\n"
        "$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'\n"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)\n"
    )
    encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
    try:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-EncodedCommand", encoded],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=creation_flags,
        )
        if res.returncode == 0:
            return {"ok": True}
        return {"ok": False, "error": (res.stderr or res.stdout or f"exit={res.returncode}").strip()[:200]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:200]}


def _sort_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def _key(pair: tuple[int, dict[str, Any]]) -> tuple[int, int, str, int]:
        idx, t = pair
        if t.get("status") == "done":
            return (3, 0, "", idx)
        pin_rank = 0 if t.get("pinned") else 1
        due = str(t.get("due_at") or "").strip()
        if due:
            norm_due = due if len(due) > 10 else f"{due} 23:59"
            return (pin_rank, 0, norm_due, idx)
        rem = str(t.get("remind_at") or "").strip()
        if rem:
            return (pin_rank, 1, rem.replace("T", " "), idx)
        return (pin_rank, 2, "", idx)

    return [t for _, t in sorted(enumerate(tasks), key=_key)]


def _slugify(text: str, prefix: str = "pb") -> str:
    ascii_part = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip()).strip("-").lower()
    if ascii_part and len(ascii_part) >= 3:
        return ascii_part[:40]
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _sanitize_token(text: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f\r\n\t]+', "", text).strip(" ._")
    return cleaned


def _sanitize_filename(filename: str) -> str:
    base = Path(filename.replace("\\", "/")).name
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", base).strip(" .")
    return cleaned or f"file_{uuid.uuid4().hex[:6]}.bin"


def _unique_path(directory: Path, stem: str, ext: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / f"{stem}{ext}"
    if not candidate.exists():
        return candidate
    idx = 2
    while True:
        candidate = directory / f"{stem}_{idx}{ext}"
        if not candidate.exists():
            return candidate
        idx += 1

def _yaml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _parse_yaml_scalar(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        inner = s[1:-1]
        if s[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    return s


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, text

    meta: dict[str, Any] = {}
    fm_lines = lines[1:end_idx]
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in line:
            i += 1
            continue
        key, rest = line.split(":", 1)
        key = key.strip()
        val_raw = rest.strip()
        if val_raw == "":
            items: list[str] = []
            j = i + 1
            while j < len(fm_lines):
                sub = fm_lines[j].strip()
                if sub.startswith("- "):
                    items.append(_parse_yaml_scalar(sub[2:]))
                    j += 1
                elif not sub:
                    j += 1
                else:
                    break
            meta[key] = items
            i = j
            continue
        if val_raw.startswith("[") and val_raw.endswith("]"):
            inner = val_raw[1:-1].strip()
            meta[key] = (
                [_parse_yaml_scalar(part) for part in inner.split(",") if part.strip()]
                if inner
                else []
            )
        else:
            meta[key] = _parse_yaml_scalar(val_raw)
        i += 1

    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return meta, body


def _parse_playbook_sections(body: str) -> dict[str, Any]:
    buckets: dict[str, list[str]] = {
        "guardrail": [],
        "input_spec": [],
        "steps": [],
        "verify_spec": [],
    }
    current: str | None = None
    for line in body.splitlines():
        heading = line.strip()
        if heading.startswith("## "):
            h_lower = heading.lower()
            if "红线" in heading or "guardrail" in h_lower:
                current = "guardrail"
            elif "输入" in heading or "input" in h_lower:
                current = "input_spec"
            elif "步骤" in heading or "step" in h_lower:
                current = "steps"
            elif "验收" in heading or "核对" in heading or "verify" in h_lower:
                current = "verify_spec"
            else:
                current = None
            continue
        if current is not None:
            buckets[current].append(line)

    parsed_steps: list[str] = []
    for raw_line in buckets["steps"]:
        s = raw_line.strip()
        if not s:
            continue
        s = re.sub(r"^\d+[.)、]\s*", "", s)
        s = re.sub(r"^[-*]\s+", "", s)
        if s:
            parsed_steps.append(s)

    return {
        "guardrail": "\n".join(buckets["guardrail"]).strip(),
        "input_spec": "\n".join(buckets["input_spec"]).strip(),
        "steps": parsed_steps,
        "verify_spec": "\n".join(buckets["verify_spec"]).strip(),
    }


def _serialize_playbook_md(pb: dict[str, Any]) -> str:
    keywords = [str(k).strip() for k in pb.get("keywords", []) if str(k).strip()]
    kw_inline = "[" + ", ".join(_yaml_quote(k) for k in keywords) + "]"
    lines = [
        "---",
        f"id: {_yaml_quote(str(pb['id']))}",
        f"name: {_yaml_quote(str(pb['name']))}",
        f"mode: {_yaml_quote(str(pb.get('mode', 'template_fill')))}",
        f"template_path: {_yaml_quote(str(pb.get('template_path', '')))}",
        f"keywords: {kw_inline}",
        f"updated_at: {_yaml_quote(str(pb.get('updated_at', _today_str())))}",
        "---",
        "",
        "## 1. 红线保护",
        str(pb.get("guardrail", "")).strip() or "严禁破坏既有模板结构与公式。",
        "",
        "## 2. 本次所需输入",
        str(pb.get("input_spec", "")).strip() or "待补充原始输入说明。",
        "",
        "## 3. 标准操作步骤",
    ]
    steps = [str(s).strip() for s in pb.get("steps", []) if str(s).strip()]
    if not steps:
        steps = ["核对输入与本次补充说明", "按既定规范执行处理", "调用 submit_task_for_review 回写结果"]
    for idx, step in enumerate(steps, start=1):
        lines.append(f"{idx}. {step}")
    lines.extend([
        "",
        "## 4. 核对与验收标准",
        str(pb.get("verify_spec", "")).strip() or "汇报关键核对指标与异常清单。",
        "",
    ])
    return "\n".join(lines)


class WorkdeskStorage(ExcelDomainMixin, DispatchMixin, InterruptsMixin, PromptsMixin):
    """Thread-safe & process-safe atomic local storage for zywoo工作节点."""

    def __init__(self, data_dir: Path | str) -> None:
        self.data_dir = Path(data_dir).resolve()
        self.tasks_path = self.data_dir / "tasks.json"
        self.settings_path = self.data_dir / "settings.json"
        self.templates_path = self.data_dir / "templates.json"
        self.playbooks_dir = self.data_dir / "playbooks"
        self.inbox_dir = self.data_dir / "inbox"
        self.staging_dir = self.inbox_dir / "_staging"
        self.logs_dir = self.data_dir / "logs"
        self.doorbells_dir = self.data_dir / "doorbells"
        self.triggers_dir = self.data_dir / "triggers"
        self.quick_prompts_dir = self.data_dir / "quick_prompts"
        self.quick_runner_state_path = self.data_dir / "quick_runner_state.json"
        self.doorbell_script = Path(__file__).resolve().parent / "doorbell.py"
        self.spawn_quick_script = Path(__file__).resolve().parent / "spawn_quick.py"
        self._lock = threading.RLock()
        self.field_locks = FieldLockStore(self.data_dir, self._lock)
        self.logistics = LogisticsStore(self.data_dir)
        self._ensure_initialized()

    def _ensure_initialized(self) -> None:
        with self._tasks_lock():
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self.inbox_dir.mkdir(parents=True, exist_ok=True)
            self.staging_dir.mkdir(parents=True, exist_ok=True)
            self.logs_dir.mkdir(parents=True, exist_ok=True)
            self.playbooks_dir.mkdir(parents=True, exist_ok=True)
            self.doorbells_dir.mkdir(parents=True, exist_ok=True)
            self.triggers_dir.mkdir(parents=True, exist_ok=True)
            self.quick_prompts_dir.mkdir(parents=True, exist_ok=True)
            if not self.tasks_path.exists():
                _atomic_write_json(
                    self.tasks_path,
                    {"schema_version": 3, "updated_at": _now_iso(), "tasks": []},
                )
            if not self.settings_path.exists():
                _atomic_write_json(
                    self.settings_path,
                    {"engine_mode": "agy", "updated_at": _now_iso()},
                )
            if not self.templates_path.exists():
                _atomic_write_json(
                    self.templates_path,
                    {"templates": DEFAULT_SHORT_TEMPLATES, "updated_at": _now_iso()},
                )

    def _load_settings(self) -> dict[str, Any]:
        if not self.settings_path.exists():
            return {"engine_mode": "agy"}
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except Exception:
            pass
        return {"engine_mode": "agy"}

    def _save_settings(self, settings: dict[str, Any]) -> None:
        data = dict(settings)
        data["updated_at"] = _now_iso()
        _atomic_write_json(self.settings_path, data)

    def get_engine_mode(self) -> str:
        return "agy"

    def set_engine_mode(self, mode: str) -> str:
        with self._tasks_lock():
            settings = self._load_settings()
            settings["engine_mode"] = "agy"
            self._save_settings(settings)
            return "agy"

    # ------------------------------------------------------------------
    # LAN Sharing & Granular RBAC Config (v1.1.39)
    # ------------------------------------------------------------------

    @staticmethod
    def _default_lan_permissions() -> dict[str, str]:
        return {
            "overview": "read",
            "trips": "read",
            "rooms": "read",
            "transfers": "edit",
            "meals": "none",
        }

    @staticmethod
    def _normalize_lan_permissions(raw: Any) -> dict[str, str]:
        base = WorkdeskStorage._default_lan_permissions()
        if not isinstance(raw, dict):
            return base
        valid = {"none", "read", "edit"}
        out: dict[str, str] = {}
        for key, default_val in base.items():
            val = str(raw.get(key) or default_val).strip().lower()
            if val not in valid:
                val = default_val
            # Overview is strictly capped at read/none for LAN collaborators (AI always blocked)
            if key == "overview" and val == "edit":
                val = "read"
            out[key] = val
        return out

    @staticmethod
    def _hash_lan_password(password: str) -> str:
        salt = secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
        return f"pbkdf2_sha256${salt}${dk}"

    @staticmethod
    def _verify_lan_password(password: str, stored_hash: str) -> bool:
        try:
            parts = str(stored_hash or "").split("$")
            if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
                return False
            _, salt, expected = parts
            dk = hashlib.pbkdf2_hmac("sha256", str(password or "").encode("utf-8"), salt.encode("utf-8"), 120000).hex()
            return hmac.compare_digest(dk, expected)
        except Exception:
            return False

    def _sanitize_lan_account(self, acc: dict[str, Any], *, include_hash: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": str(acc.get("id") or ""),
            "username": str(acc.get("username") or "").strip(),
            "display_name": str(acc.get("display_name") or acc.get("username") or "").strip(),
            "enabled": bool(acc.get("enabled", True)),
            "has_password": bool(acc.get("password_hash")),
            "allowed_projects": [str(x).strip() for x in (acc.get("allowed_projects") or []) if str(x).strip()],
            "permissions": self._normalize_lan_permissions(acc.get("permissions")),
            "allowed_hotels": [str(x).strip() for x in (acc.get("allowed_hotels") or []) if str(x).strip()],
        }
        if include_hash:
            out["password_hash"] = str(acc.get("password_hash") or "")
        return out

    def get_lan_access_config(self, *, include_hashes: bool = False) -> dict[str, Any]:
        settings = self._load_settings()
        raw = settings.get("lan_access")
        if not isinstance(raw, dict):
            return {"enabled": False, "accounts": []}
        accs = raw.get("accounts") if isinstance(raw.get("accounts"), list) else []
        return {
            "enabled": bool(raw.get("enabled", False)),
            "accounts": [
                self._sanitize_lan_account(a, include_hash=include_hashes)
                for a in accs
                if isinstance(a, dict) and str(a.get("username") or "").strip()
            ],
        }

    def save_lan_access_config(
        self,
        *,
        enabled: bool | None = None,
        accounts: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        with self._settings_lock():
            settings = self._load_settings()
            prev = settings.get("lan_access") if isinstance(settings.get("lan_access"), dict) else {}
            prev_enabled = bool(prev.get("enabled", False))
            prev_accs = prev.get("accounts") if isinstance(prev.get("accounts"), list) else []
            prev_by_id = {str(a.get("id") or ""): a for a in prev_accs if isinstance(a, dict) and a.get("id")}
            prev_by_user = {str(a.get("username") or "").strip().lower(): a for a in prev_accs if isinstance(a, dict) and a.get("username")}

            next_enabled = prev_enabled if enabled is None else bool(enabled)
            if accounts is None:
                next_accs = prev_accs
            else:
                next_accs = []
                seen_users: set[str] = set()
                for idx, raw_a in enumerate(accounts):
                    if not isinstance(raw_a, dict):
                        continue
                    uname = str(raw_a.get("username") or "").strip()
                    if not uname:
                        raise ValueError(f"第 {idx + 1} 个账号用户名不能为空")
                    ukey = uname.lower()
                    if ukey in seen_users:
                        raise ValueError(f"用户名重复：{uname}")
                    seen_users.add(ukey)

                    aid = str(raw_a.get("id") or "").strip()
                    old = prev_by_id.get(aid) or prev_by_user.get(ukey) or {}
                    if not aid:
                        aid = str(old.get("id") or f"lan_{secrets.token_hex(6)}")

                    plain_pw = str(raw_a.get("password") or "")
                    if plain_pw:
                        pw_hash = self._hash_lan_password(plain_pw)
                    else:
                        pw_hash = str(old.get("password_hash") or "")
                    if not pw_hash:
                        raise ValueError(f"账号「{uname}」必须设置登录口令")

                    next_accs.append({
                        "id": aid,
                        "username": uname,
                        "display_name": str(raw_a.get("display_name") or uname).strip(),
                        "password_hash": pw_hash,
                        "enabled": bool(raw_a.get("enabled", True)),
                        "allowed_projects": [str(x).strip() for x in (raw_a.get("allowed_projects") or []) if str(x).strip()],
                        "permissions": self._normalize_lan_permissions(raw_a.get("permissions")),
                        "allowed_hotels": [str(x).strip() for x in (raw_a.get("allowed_hotels") or []) if str(x).strip()],
                    })

            settings["lan_access"] = {
                "enabled": next_enabled,
                "accounts": next_accs,
            }
            self._save_settings(settings)
            return self.get_lan_access_config(include_hashes=False)

    def verify_lan_account(self, username: str, password: str) -> dict[str, Any] | None:
        uname = str(username or "").strip().lower()
        if not uname or not password:
            return None
        cfg = self.get_lan_access_config(include_hashes=True)
        for acc in cfg["accounts"]:
            if acc["username"].lower() == uname:
                if not acc.get("enabled", True):
                    return None
                if self._verify_lan_password(password, acc.get("password_hash", "")):
                    return self._sanitize_lan_account(acc, include_hash=False)
                return None
        return None

    def get_lan_account_by_id(self, account_id: str) -> dict[str, Any] | None:
        aid = str(account_id or "").strip()
        if not aid:
            return None
        cfg = self.get_lan_access_config(include_hashes=False)
        for acc in cfg["accounts"]:
            if acc["id"] == aid and acc.get("enabled", True):
                return acc
        return None

    def list_project_hotels_summary(self) -> dict[str, list[dict[str, str]]]:
        out: dict[str, list[dict[str, str]]] = {}
        try:
            tasks = self._load_tasks()
        except Exception:
            return out
        for t in tasks:
            if self.classify_task_mode(t) != "dedicated" or t.get("archived"):
                continue
            tid = str(t.get("id") or "")
            if not tid:
                continue
            try:
                board = self.logistics.get_board(tid, view="rooms")
                hotels = (board.get("hotels_config") or board.get("hotels") or []) if isinstance(board, dict) else []
                items: list[dict[str, str]] = []
                seen: set[str] = set()
                if isinstance(hotels, list):
                    for h in hotels:
                        if not isinstance(h, dict):
                            continue
                        hid = str(h.get("id") or "").strip()
                        hname = str(h.get("name") or "").strip()
                        if hid and hid not in seen:
                            seen.add(hid)
                            items.append({"id": hid, "name": hname or hid})
                if not items and isinstance(board, dict):
                    for r in (board.get("rooms") or []):
                        if not isinstance(r, dict):
                            continue
                        hname = str(r.get("hotel_name") or "").strip()
                        hid = str(r.get("hotel_id") or (f"legacy_{hname}" if hname else "")).strip()
                        if hid and hid not in seen:
                            seen.add(hid)
                            items.append({"id": hid, "name": hname or hid})
                if items:
                    out[tid] = items
            except Exception:
                pass
        return out

    # ------------------------------------------------------------------
    # Prompt Optimizer (OpenAI-Compatible HTTP via stdlib urllib)
    # ------------------------------------------------------------------


    def _tasks_lock(self):
        return locked_operation(self._lock, self.data_dir / ".tasks.lock")

    def _settings_lock(self):
        return locked_operation(self._lock, self.data_dir / ".settings.lock")

    def _quick_runner_lock(self):
        return locked_operation(self._lock, self.data_dir / ".quick_runner.lock")


    def list_templates(self) -> list[dict[str, str]]:
        with self._tasks_lock():
            if not self.templates_path.exists():
                return [dict(t) for t in DEFAULT_SHORT_TEMPLATES]
            try:
                raw = json.loads(self.templates_path.read_text(encoding="utf-8"))
                items = raw.get("templates", [])
                if isinstance(items, list):
                    return [
                        {
                            "id": str(it.get("id") or f"tpl_{uuid.uuid4().hex[:6]}"),
                            "name": str(it.get("name") or "").strip(),
                            "content": str(it.get("content") or "").strip(),
                        }
                        for it in items
                        if isinstance(it, dict) and str(it.get("name") or "").strip()
                    ]
            except Exception:
                pass
            return [dict(t) for t in DEFAULT_SHORT_TEMPLATES]

    def save_template(self, *, name: str, content: str, template_id: str | None = None) -> list[dict[str, str]]:
        clean_name = (name or "").strip()
        clean_content = (content or "").strip()
        if not clean_name or not clean_content:
            raise ValueError("模板短词与指令内容不能为空")
        with self._tasks_lock():
            items = self.list_templates()
            tid = (template_id or "").strip()
            updated = False
            if tid:
                for it in items:
                    if it["id"] == tid:
                        it["name"] = clean_name
                        it["content"] = clean_content
                        updated = True
                        break
            if not updated:
                items.append({
                    "id": tid or f"tpl_{uuid.uuid4().hex[:8]}",
                    "name": clean_name,
                    "content": clean_content,
                })
            _atomic_write_json(self.templates_path, {"templates": items, "updated_at": _now_iso()})
            return items

    def delete_template(self, template_id: str) -> list[dict[str, str]]:
        with self._tasks_lock():
            items = [it for it in self.list_templates() if it["id"] != template_id]
            _atomic_write_json(self.templates_path, {"templates": items, "updated_at": _now_iso()})
            return items

    def _normalize_node(self, raw: dict[str, Any]) -> dict[str, Any]:
        kind = "file" if raw.get("kind") == "file" else "note"
        created_at = str(raw.get("created_at") or _now_iso())
        time_lbl = str(raw.get("time_label") or "")
        if not time_lbl:
            try:
                time_lbl = datetime.fromisoformat(created_at).strftime("%m-%d %H:%M")
            except ValueError:
                time_lbl = _time_label()
        base = {
            "id": str(raw.get("id") or f"nd_{uuid.uuid4().hex[:8]}"),
            "kind": kind,
            "created_at": created_at,
            "time_label": time_lbl,
            "stamp": str(raw.get("stamp") or _stamp_10()),
            "merged": bool(raw.get("merged", False)),
        }
        if kind == "file":
            p_str = str(raw.get("path") or "")
            raw_headers = raw.get("headers") if isinstance(raw.get("headers"), list) else []
            base.update({
                "path": p_str,
                "name": str(raw.get("name") or Path(p_str).name or "未命名文件"),
                "orig_name": str(raw.get("orig_name") or Path(p_str).name or ""),
                "dept": str(raw.get("dept") or ""),
                "row_count": int(raw.get("row_count") or 0),
                "needs_dept": bool(raw.get("needs_dept", False)),
            "file_hash": str(raw.get("file_hash") or "").strip(),
            "duplicate_of": str(raw.get("duplicate_of") or "").strip(),
                "note": str(raw.get("note") or "").strip(),
                "headers": [str(h) for h in raw_headers[:10] if str(h).strip()],
                "rename_skipped_reason": str(raw.get("rename_skipped_reason") or "").strip(),
            })
        else:
            base["text"] = str(raw.get("text") or "").strip()
        return base

    def _normalize_linked_tables(self, raw_tables: Any, master_file: str, stats_delta: str) -> list[dict[str, Any]]:
        tables: list[dict[str, Any]] = []
        seen_paths: set[str] = set()
        if isinstance(raw_tables, list):
            for idx, item in enumerate(raw_tables):
                if not isinstance(item, dict):
                    continue
                p_str = str(item.get("path") or "").strip()
                if not p_str:
                    continue
                norm_p = os.path.normcase(p_str)
                if norm_p in seen_paths:
                    continue
                seen_paths.add(norm_p)
                role = "reference" if str(item.get("role") or "") == "reference" else "master"
                tables.append({
                    "id": str(item.get("id") or f"tbl_{idx + 1}_{uuid.uuid4().hex[:4]}"),
                    "path": p_str,
                    "name": str(item.get("name") or Path(p_str).name),
                    "role": role,
                    "usage": str(item.get("usage") or "").strip(),
                    "stats_delta": str(item.get("stats_delta") or "").strip(),
                })
        if master_file:
            norm_m = os.path.normcase(master_file)
            if norm_m not in seen_paths:
                tables.insert(0, {
                    "id": "tbl_master",
                    "path": master_file,
                    "name": Path(master_file).name,
                    "role": "master",
                    "usage": "",
                    "stats_delta": stats_delta,
                })
            elif tables:
                for t in tables:
                    if os.path.normcase(t["path"]) == norm_m and t["role"] == "master" and not t["stats_delta"] and stats_delta:
                        t["stats_delta"] = stats_delta
        return tables

    def _normalize_task(self, raw: dict[str, Any]) -> dict[str, Any]:
        old_status = str(raw.get("status") or "todo")
        if old_status in {"personal", "ready", "inbox"}:
            status = "todo"
        elif old_status in VALID_STATUSES:
            status = old_status
        else:
            status = "todo"

        created_at = str(raw.get("created_at") or _now_iso())
        ws_dir = str(raw.get("workspace_dir") or "").strip()
        if not ws_dir:
            legacy_proj = str(raw.get("project_path") or "").strip()
            if legacy_proj and not legacy_proj.startswith("（"):
                p_leg = Path(legacy_proj)
                ws_dir = str(p_leg.parent) if p_leg.suffix else legacy_proj

        master_file = str(raw.get("master_file") or "").strip()
        if not master_file and ws_dir:
            master_file = _detect_master_file(ws_dir)

        stats_delta = str(raw.get("stats_delta") or "").strip()
        linked_tables = self._normalize_linked_tables(raw.get("linked_tables"), master_file, stats_delta)
        first_master = next((t for t in linked_tables if t.get("role") == "master"), None)
        if first_master:
            master_file = first_master["path"]

        # Build or migrate timeline without losing any existing user notes/files
        raw_timeline = raw.get("timeline")
        timeline: list[dict[str, Any]] = []
        if isinstance(raw_timeline, list):
            timeline = [self._normalize_node(n) for n in raw_timeline if isinstance(n, dict)]
        else:
            legacy_note = str(raw.get("prompt") or raw.get("notes") or "").strip()
            if (
                legacy_note
                and legacy_note not in SEED_BOILERPLATE_PROMPTS
                and not legacy_note.startswith("按经验【")
            ):
                timeline.append(
                    self._normalize_node({
                        "kind": "note",
                        "text": legacy_note,
                        "created_at": created_at,
                        "merged": status == "done",
                    })
                )
            legacy_temp = str(raw.get("temp_changes") or "").strip()
            if legacy_temp:
                timeline.append(
                    self._normalize_node({
                        "kind": "note",
                        "text": legacy_temp,
                        "created_at": created_at,
                        "merged": status == "done",
                    })
                )
            for inp in raw.get("inputs") or []:
                s_inp = str(inp).strip()
                if not s_inp or s_inp.startswith("（"):
                    continue
                timeline.append(
                    self._normalize_node({
                        "kind": "file",
                        "path": s_inp,
                        "name": Path(s_inp).name,
                        "orig_name": Path(s_inp).name,
                        "created_at": created_at,
                        "merged": status == "done",
                    })
                )

        timeline.sort(key=lambda x: x.get("created_at", ""))

        artifacts: list[dict[str, str]] = []
        for a in raw.get("artifacts") or []:
            if isinstance(a, dict) and a.get("path"):
                artifacts.append({
                    "name": str(a.get("name") or Path(str(a["path"])).name),
                    "path": str(a["path"]),
                })

        conflicts: list[dict[str, Any]] = []
        for idx, c in enumerate(raw.get("conflicts") or []):
            if isinstance(c, dict) and c.get("desc"):
                item_c: dict[str, Any] = {
                    "id": str(c.get("id") or f"cf_{idx + 1}"),
                    "desc": str(c["desc"]),
                    "option_a": str(c.get("option_a") or "保留手改"),
                    "option_b": str(c.get("option_b") or "改用新表"),
                }
                for opt_k in ("action_tag", "target_name", "dept", "meta"):
                    if c.get(opt_k):
                        item_c[opt_k] = str(c[opt_k]).strip()
                if c.get("affected_count"):
                    try:
                        cnt_c = int(c["affected_count"])
                        if cnt_c > 0:
                            item_c["affected_count"] = cnt_c
                    except (TypeError, ValueError):
                        pass
                conflicts.append(item_c)

        resolved_conflicts: list[dict[str, str]] = []
        for rc in raw.get("resolved_conflicts") or []:
            if isinstance(rc, dict) and rc.get("desc") and rc.get("choice"):
                resolved_conflicts.append({
                    "desc": str(rc["desc"]),
                    "choice": str(rc["choice"]),
                    "resolved_at": str(rc.get("resolved_at") or _now_iso()),
                })

        versions: list[dict[str, Any]] = []
        for v in raw.get("versions") or []:
            if isinstance(v, dict):
                v_arts = []
                for va in v.get("artifacts") or []:
                    if isinstance(va, dict) and va.get("path"):
                        v_arts.append({"name": str(va.get("name") or Path(str(va["path"])).name), "path": str(va["path"])})
                v_inputs = []
                for vi in v.get("input_files") or []:
                    if isinstance(vi, dict) and (vi.get("path") or vi.get("name")):
                        p_vi = str(vi.get("path") or "").strip()
                        v_inputs.append({
                            "name": str(vi.get("name") or (Path(p_vi).name if p_vi else "")),
                            "orig_name": str(vi.get("orig_name") or vi.get("name") or ""),
                            "path": p_vi,
                            "row_count": int(vi.get("row_count") or 0),
                        })
                v_conflicts = []
                for vc in v.get("conflicts") or []:
                    if isinstance(vc, dict) and vc.get("desc"):
                        vc_item: dict[str, Any] = {
                            "id": str(vc.get("id") or ""),
                            "desc": str(vc["desc"]).strip(),
                            "choice": str(vc.get("choice") or "").strip(),
                            "resolved_at": str(vc.get("resolved_at") or "").strip(),
                        }
                        for opt_k in ("action_tag", "target_name", "dept", "meta"):
                            if vc.get(opt_k):
                                vc_item[opt_k] = str(vc[opt_k]).strip()
                        if vc.get("affected_count"):
                            try:
                                cnt_v = int(vc["affected_count"])
                                if cnt_v > 0:
                                    vc_item["affected_count"] = cnt_v
                            except (TypeError, ValueError):
                                pass
                        v_conflicts.append(vc_item)
                v_status = "pending_conflict" if str(v.get("status") or "") == "pending_conflict" else "done"
                v_created = str(v.get("created_at") or created_at)
                v_node_ids = [
                    str(nid).strip()
                    for nid in (v.get("timeline_node_ids") or [])
                    if str(nid).strip()
                ]
                versions.append({
                    "version": int(v.get("version") or len(versions) + 1),
                    "status": v_status,
                    "created_at": v_created,
                    "updated_at": str(v.get("updated_at") or v_created),
                    "time_label": str(v.get("time_label") or _time_label()),
                    "input_files": v_inputs,
                    "prompt_note": str(v.get("prompt_note") or "").strip(),
                    "timeline_node_ids": v_node_ids,
                    "conflicts": v_conflicts,
                    "summary": str(v.get("summary") or "").strip(),
                    "stats_delta": str(v.get("stats_delta") or "").strip(),
                    "artifacts": v_arts,
                    "backup_snapshot": str(v.get("backup_snapshot") or "").strip(),
                    "output_snapshot": str(v.get("output_snapshot") or "").strip(),
                })

        run_logs: list[dict[str, str]] = []
        for lg in raw.get("run_logs") or []:
            if isinstance(lg, dict) and lg.get("message"):
                run_logs.append({
                    "time": str(lg.get("time") or _time_label()),
                    "level": str(lg.get("level") or "info"),
                    "message": str(lg["message"]),
                })

        title_str = str(raw.get("title") or "未命名待办")
        due_manual = bool(raw.get("due_manual", False))
        due_at = _normalize_due_str(str(raw.get("due_at") or ""))
        if not due_at and not due_manual:
            due_at = extract_due_from_text(title_str, created_at)

        start_at = str(raw.get("start_at") or "").strip()
        if not start_at:
            start_at = created_at[:10] if len(created_at) >= 10 else _today_str()

        pb_id = str(raw.get("playbook_id") or "").strip()
        if "auto_rename_enabled" in raw:
            auto_rename = bool(raw.get("auto_rename_enabled"))
        else:
            # Preserve legacy behavior seamlessly for pre-existing dedicated collection projects
            auto_rename = bool(ws_dir) and not bool(pb_id)

        file_route = "inplace" if str(raw.get("file_route") or "") == "inplace" else "copy"

        raw_itype = str(raw.get("item_type") or "").strip().lower()
        body_str = str(raw.get("body") or "").strip()
        combined_text = f"{title_str}\n{body_str}".strip()

        if isinstance(raw.get("links"), list):
            links_list: list[str] = []
            seen_u: set[str] = set()
            for u in raw["links"]:
                us = str(u or "").strip()
                if us.lower().startswith(("http://", "https://")) and us not in seen_u:
                    seen_u.add(us)
                    links_list.append(us)
        else:
            links_list = _extract_urls(combined_text)

        if isinstance(raw.get("tags"), list):
            tags_list: list[str] = []
            seen_t: set[str] = set()
            for tg in raw["tags"]:
                ts = str(tg or "").strip().lstrip("#")
                if ts and ts not in seen_t:
                    seen_t.add(ts)
                    tags_list.append(ts)
                    if len(tags_list) >= 6:
                        break
        else:
            tags_list = _extract_hashtags(combined_text)

        if raw_itype in VALID_PERSONAL_TYPES:
            item_type = raw_itype
        else:
            item_type = "link" if links_list else "todo"

        remind_at = _normalize_remind_at(str(raw.get("remind_at") or ""))
        chat_sessions: list[dict[str, str]] = []
        for cs in (raw.get("chat_sessions") or [])[-10:]:
            if isinstance(cs, dict) and cs.get("id"):
                chat_sessions.append({
                    "id": str(cs.get("id") or ""),
                    "title": str(cs.get("title") or ""),
                    "model": str(cs.get("model") or DEFAULT_DISCUSSION_MODEL),
                    "created_at": str(cs.get("created_at") or created_at),
                })

        return {
            "id": str(raw.get("id") or f"tsk_{uuid.uuid4().hex[:8]}"),
            "title": title_str,
            "body": body_str,
            "item_type": item_type,
            "links": links_list,
            "tags": tags_list,
            "pinned": bool(raw.get("pinned", False)),
            "remind_at": remind_at,
            "reminded": bool(raw.get("reminded", False)),
            "chat_sessions": chat_sessions,
            "status": status,
            "start_at": start_at,
            "due_at": due_at,
            "due_manual": due_manual,
            "playbook_id": pb_id,
            "workspace_dir": ws_dir,
            "master_file": master_file,
            "linked_tables": linked_tables,
            "auto_rename_enabled": auto_rename,
            "rename_template": str(raw.get("rename_template") or "{部门}{时间}").strip() or "{部门}{时间}",
            "rename_field_regex": str(raw.get("rename_field_regex") or "").strip(),
            "stats_delta": stats_delta,
            "ai_summary": str(raw.get("ai_summary") or "").strip(),
            "artifacts": artifacts,
            "timeline": timeline,
            "versions": versions,
            "run_logs": run_logs[-50:],
            "conflicts": conflicts,
            "resolved_conflicts": resolved_conflicts,
            "pending_resolutions": [dict(p) for p in (raw.get("pending_resolutions") or []) if isinstance(p, dict)],
            "dispatch_ack": str(raw.get("dispatch_ack") or "").strip(),
            "project_stage": normalize_project_stage(raw.get("project_stage")),
            "passive_gaps": [dict(g) for g in (raw.get("passive_gaps") or []) if isinstance(g, dict)],
            "auto_resolved_notes": [dict(a) for a in (raw.get("auto_resolved_notes") or []) if isinstance(a, dict)],
            "stage_columns": normalize_stage_columns(raw.get("stage_columns")),
            "post_write_audit": dict(raw.get("post_write_audit") or {}) if isinstance(raw.get("post_write_audit"), dict) else {},
            "latest_is_query": bool(raw.get("latest_is_query", False)),
            "conversation_id": raw.get("conversation_id"),
            "session_label": str(raw.get("session_label") or "").strip(),
            "gemini_session_id": str(raw.get("gemini_session_id") or "").strip(),
            "runner_engine": str(raw.get("runner_engine") or "").strip(),
            "runner_log": str(raw.get("runner_log") or "").strip(),
            "runner_pid": raw.get("runner_pid"),
            "force_dedicated": bool(raw.get("force_dedicated", False)),
            "force_quick": bool(raw.get("force_quick", False)),
            "linked_todo_id": str(raw.get("linked_todo_id") or "").strip(),
            "file_route": file_route,
            "original_prompt": str(raw.get("original_prompt") or "").strip(),
            "pending_backup_snapshot": str(raw.get("pending_backup_snapshot") or "").strip(),
            "running_started_at": raw.get("running_started_at") if status == "running" else None,
            "created_at": created_at,
            "updated_at": str(raw.get("updated_at") or created_at),
            "completed_at": raw.get("completed_at"),
        }

    def _load_tasks(self) -> list[dict[str, Any]]:
        if not self.tasks_path.exists():
            return []
        raw = json.loads(self.tasks_path.read_text(encoding="utf-8"))
        items = raw.get("tasks", [])
        if not isinstance(items, list):
            return []
        normalized = [self._normalize_task(t) for t in items if isinstance(t, dict)]
        return _sort_tasks(normalized)

    def _save_tasks(self, tasks: list[dict[str, Any]]) -> None:
        _atomic_write_json(
            self.tasks_path,
            {"schema_version": 3, "updated_at": _now_iso(), "tasks": tasks},
        )

    # ------------------------------------------------------------------
    # Playbooks (Experience Pool)
    # ------------------------------------------------------------------
    def list_playbooks(self) -> list[dict[str, Any]]:
        with self._tasks_lock():
            self.playbooks_dir.mkdir(parents=True, exist_ok=True)
            result: list[dict[str, Any]] = []
            for md_file in sorted(self.playbooks_dir.glob("*.md")):
                text = md_file.read_text(encoding="utf-8")
                meta, body = _parse_frontmatter(text)
                sec = _parse_playbook_sections(body)
                pb_id = str(meta.get("id") or md_file.stem)
                mode = str(meta.get("mode") or "template_fill")
                if mode not in VALID_MODES:
                    mode = "template_fill"
                keywords = meta.get("keywords")
                if not isinstance(keywords, list):
                    keywords = []
                result.append({
                    "id": pb_id,
                    "name": str(meta.get("name") or pb_id),
                    "mode": mode,
                    "template_path": str(meta.get("template_path") or ""),
                    "keywords": [str(k) for k in keywords],
                    "guardrail": sec["guardrail"],
                    "input_spec": sec["input_spec"],
                    "steps": sec["steps"],
                    "verify_spec": sec["verify_spec"],
                    "updated_at": str(meta.get("updated_at") or _today_str()),
                    "file_path": str(md_file),
                })
            result.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
            return result

    def get_playbook(self, playbook_id: str) -> dict[str, Any] | None:
        with self._tasks_lock():
            for pb in self.list_playbooks():
                if pb["id"] == playbook_id:
                    return pb
            return None

    def match_playbook(self, text: str) -> dict[str, Any] | None:
        lower = (text or "").strip().lower()
        if not lower:
            return None
        best_pb: dict[str, Any] | None = None
        best_score = 0
        for pb in self.list_playbooks():
            score = 0
            for kw in pb.get("keywords", []):
                k = str(kw).strip().lower()
                if k and k in lower:
                    score += 1
            if pb["name"].lower() in lower:
                score += 2
            if score > best_score:
                best_score = score
                best_pb = pb
        return best_pb

    def save_playbook(
        self,
        *,
        playbook_id: str | None = None,
        name: str,
        mode: str = "template_fill",
        template_path: str = "",
        guardrail: str = "",
        input_spec: str = "",
        steps: list[str] | None = None,
        verify_spec: str = "",
        keywords: list[str] | None = None,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            clean_name = (name or "").strip()
            if not clean_name:
                raise ValueError("经验名称不能为空")
            pb_id = (playbook_id or "").strip()
            if pb_id:
                pb_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", pb_id).strip("-")
            if not pb_id:
                pb_id = _slugify(clean_name, prefix="pb")
            clean_mode = mode if mode in VALID_MODES else "template_fill"
            clean_keywords = [str(k).strip() for k in (keywords or []) if str(k).strip()]
            if not clean_keywords:
                clean_keywords = [clean_name]
            pb = {
                "id": pb_id,
                "name": clean_name,
                "mode": clean_mode,
                "template_path": (template_path or "").strip(),
                "keywords": clean_keywords,
                "guardrail": (guardrail or "").strip(),
                "input_spec": (input_spec or "").strip(),
                "steps": [str(s).strip() for s in (steps or []) if str(s).strip()],
                "verify_spec": (verify_spec or "").strip(),
                "updated_at": _today_str(),
            }
            _atomic_write_text(self.playbooks_dir / f"{pb_id}.md", _serialize_playbook_md(pb))
            saved = self.get_playbook(pb_id)
            assert saved is not None
            return saved

    def delete_playbook(self, playbook_id: str) -> bool:
        with self._tasks_lock():
            md_path = self.playbooks_dir / f"{playbook_id}.md"
            if not md_path.exists():
                return False
            md_path.unlink()
            return True

    # ------------------------------------------------------------------
    # File Ingestion & Auto Department Renaming
    # ------------------------------------------------------------------
    def _decode_b64(self, content_base64: str) -> bytes:
        b64_payload = content_base64.strip()
        if "," in b64_payload and b64_payload.lower().startswith("data:"):
            b64_payload = b64_payload.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(b64_payload, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"文件解码失败：{exc}") from exc
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise ValueError("单文件上限 15 MB")
        return raw_bytes

    @staticmethod
    def _append_run_log(task: dict[str, Any], message: str, level: str = "info") -> None:
        logs = task.setdefault("run_logs", [])
        if not isinstance(logs, list):
            logs = []
            task["run_logs"] = logs
        logs.append({
            "time": _time_label(),
            "level": level,
            "message": str(message or "").strip(),
        })
        if len(logs) > 50:
            task["run_logs"] = logs[-50:]


    def _stage_raw_bytes(
        self,
        *,
        filename: str,
        raw_bytes: bytes,
        task_id: str = "",
        rename_by_dept: bool = False,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            if len(raw_bytes) > MAX_UPLOAD_BYTES:
                raise ValueError(f"文件 {filename} 超过 15MB 限制")
            orig_clean = _sanitize_filename(filename)
            now = _now()
            task = self.get_task(task_id.strip()) if task_id.strip() else None
            if task is not None:
                plan = self._compute_ingested_file_plan(task, raw_bytes, orig_clean, now)
            else:
                virtual_task = {"auto_rename_enabled": bool(rename_by_dept), "rename_template": "{部门}{时间}"}
                plan = self._compute_ingested_file_plan(virtual_task, raw_bytes, orig_clean, now)

            ext = plan["ext"]
            preview_name = f"{plan['stem']}{ext}"
            stage_id = f"stg_{uuid.uuid4().hex[:10]}"
            stage_path = self.staging_dir / f"{stage_id}{ext}"
            _atomic_write_bytes(stage_path, raw_bytes)
            matched_pb = self.match_playbook(f"{orig_clean} {plan['dept']}")
            return {
                "stage_id": stage_id,
                "stage_path": str(stage_path),
                "orig_name": orig_clean,
                "preview_name": preview_name,
                "ext": ext,
                "dept": plan["dept"],
                "row_count": plan["row_count"],
                "headers": plan["headers"],
                "needs_dept": plan["needs_dept"],
                "rename_skipped_reason": plan["rename_skipped_reason"],
                "stamp": plan["stamp"],
                "created_at": now.isoformat(timespec="seconds"),
                "time_label": _time_label(now),
                "matched_playbook_id": matched_pb["id"] if matched_pb else "",
            }

    def stage_uploaded_file(
        self,
        filename: str,
        content_base64: str,
        task_id: str = "",
        rename_by_dept: bool = False,
    ) -> dict[str, Any]:
        """Stage a dropped file and collect structural probe (headers/rows/dept/preview name)."""
        raw_bytes = self._decode_b64(content_base64)
        return self._stage_raw_bytes(
            filename=filename,
            raw_bytes=raw_bytes,
            task_id=task_id,
            rename_by_dept=rename_by_dept,
        )

    def stage_local_file(
        self,
        local_path: str,
        task_id: str = "",
        rename_by_dept: bool = False,
    ) -> dict[str, Any]:
        """Stage an existing local file directly without base64 roundtrip."""
        clean = (local_path or "").strip()
        if not clean:
            raise ValueError("文件路径为空")
        p = Path(clean)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"文件不存在：{clean}")
        size = p.stat().st_size
        if size > MAX_UPLOAD_BYTES:
            raise ValueError(f"文件 {p.name} 超过 15MB 限制")
        raw_bytes = p.read_bytes()
        return self._stage_raw_bytes(
            filename=p.name,
            raw_bytes=raw_bytes,
            task_id=task_id,
            rename_by_dept=rename_by_dept,
        )

    def resolve_project_initial_dir(self, task_id: str) -> str:
        """Resolve the exact project folder for file picking (workspace_dir -> master table parent -> empty)."""
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                return ""
            candidates: list[Path] = []
            ws = str(task.get("workspace_dir") or "").strip()
            if ws:
                candidates.append(Path(ws))
            for tbl in task.get("linked_tables") or []:
                if tbl.get("role") == "master" and str(tbl.get("path") or "").strip():
                    candidates.append(Path(str(tbl["path"]).strip()).parent)
            mf = str(task.get("master_file") or "").strip()
            if mf:
                candidates.append(Path(mf).parent)
            for c in candidates:
                try:
                    resolved = c.resolve()
                    if resolved.exists() and resolved.is_dir():
                        return os.path.normpath(str(resolved))
                except OSError:
                    continue
            return ""

    def _commit_staged_to_task(
        self,
        task: dict[str, Any],
        staged: dict[str, Any],
        file_note: str = "",
    ) -> dict[str, Any] | None:
        stage_path = Path(str(staged.get("stage_path") or ""))
        if not stage_path.exists():
            return None
        sub_dir = self._target_subtable_dir(task)
        orig_name = str(staged.get("orig_name") or stage_path.name)
        raw_bytes = stage_path.read_bytes()
        created_iso = str(staged.get("created_at") or _now_iso())
        try:
            dt = datetime.fromisoformat(created_iso)
        except ValueError:
            dt = _now()
        plan = self._compute_ingested_file_plan(task, raw_bytes, orig_name, dt)
        final_path = _unique_path(sub_dir, plan["stem"], plan["ext"])
        _atomic_write_bytes(final_path, raw_bytes)
        try:
            stage_path.unlink(missing_ok=True)
        except OSError:
            pass
        file_hash = hashlib.sha256(raw_bytes).hexdigest()[:16]
        duplicate_of = ""
        for prev_n in task.get("timeline") or []:
            if prev_n.get("kind") == "file" and prev_n.get("file_hash") == file_hash:
                duplicate_of = f"{prev_n.get('time_label') or ''} {prev_n.get('name') or ''}".strip()
                break
        if duplicate_of:
            self._append_run_log(task, f"提示：{orig_name} 与之前收到的「{duplicate_of}」内容完全一致", level="info")
        if plan["rename_skipped_reason"]:
            self._append_run_log(task, f"{orig_name}：{plan['rename_skipped_reason']}", level="warn")
        return self._normalize_node({
            "file_hash": file_hash,
            "duplicate_of": duplicate_of,
            "kind": "file",
            "path": str(final_path),
            "name": final_path.name,
            "orig_name": orig_name,
            "dept": plan["dept"],
            "row_count": plan["row_count"],
            "headers": plan["headers"],
            "needs_dept": plan["needs_dept"],
            "rename_skipped_reason": plan["rename_skipped_reason"],
            "note": (file_note or "").strip(),
            "stamp": plan["stamp"],
            "created_at": created_iso,
            "time_label": staged.get("time_label") or _time_label(dt),
            "merged": False,
        })

    def ingest_files_to_task(self, task_id: str, files: list[dict[str, str]]) -> dict[str, Any]:
        """Drop 1..N files onto a task: applies project-level rename template + anti-mismatch guard."""
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            sub_dir = self._target_subtable_dir(target)

            for item in files:
                fname = str(item.get("filename") or "upload.bin")
                b64 = str(item.get("content_base64") or "")
                raw_bytes = self._decode_b64(b64)
                orig_clean = _sanitize_filename(fname)
                now = _now()
                plan = self._compute_ingested_file_plan(target, raw_bytes, orig_clean, now)
                final_path = _unique_path(sub_dir, plan["stem"], plan["ext"])
                _atomic_write_bytes(final_path, raw_bytes)
                if plan["rename_skipped_reason"]:
                    self._append_run_log(target, f"{orig_clean}：{plan['rename_skipped_reason']}", level="warn")
                node = self._normalize_node({
                    "kind": "file",
                    "path": str(final_path),
                    "name": final_path.name,
                    "orig_name": orig_clean,
                    "dept": plan["dept"],
                    "row_count": plan["row_count"],
                    "headers": plan["headers"],
                    "needs_dept": plan["needs_dept"],
                    "rename_skipped_reason": plan["rename_skipped_reason"],
                    "stamp": plan["stamp"],
                    "created_at": now.isoformat(timespec="seconds"),
                    "time_label": _time_label(now),
                    "merged": False,
                })
                target["timeline"].append(node)

            if target["status"] == "done":
                target["status"] = "todo"
                target["completed_at"] = None
            elif target["status"] == "review":
                target["status"] = "todo"

            if target.get("workspace_dir") and not target.get("master_file"):
                target["master_file"] = _detect_master_file(target["workspace_dir"])
                if target["master_file"]:
                    target["linked_tables"] = self._normalize_linked_tables(
                        target.get("linked_tables"), target["master_file"], target.get("stats_delta", "")
                    )

            target["updated_at"] = _now_iso()
            self._save_tasks(tasks)
            return target

    def get_snapshot(self) -> dict[str, Any]:
        with self._tasks_lock():
            tasks = self._load_tasks()
            enriched: list[dict[str, Any]] = []
            for t in tasks:
                item = dict(t)
                db = self.get_doorbell_status(t["id"])
                item["task_mode"] = self.classify_task_mode(t)
                item["doorbell_online"] = db["online"]
                item["doorbell_label"] = db["label"] or t.get("session_label", "")
                item["doorbell_cmd"] = self.doorbell_launch_command(t["id"])
                item["field_locks"] = self.field_locks.list_locks(t["id"])
                if item.get("status") == "running" and item.get("dispatch_ack") == "queued":
                    if not has_pending_trigger(self.triggers_dir, t["id"]):
                        item["dispatch_ack"] = "acked"
                enriched.append(item)
            qr_status = self.get_doorbell_status(QUICK_RUNNER_ID)
            return {
                "tasks": enriched,
                "playbooks": self.list_playbooks(),
                "templates": self.list_templates(),
                "prompt_optimizer": self.get_prompt_optimizer_public_config(),
                "distill_instruction": INTERNAL_DISTILL_INSTRUCTION,
                "quick_runner_online": qr_status["online"],
                "quick_runner_batch": self.get_quick_runner_batch_info(),
                "due_reminders": self.get_due_reminders(),
                "engine_mode": "agy",
                "data_dir": str(self.data_dir),
                "lan_access": self.get_lan_access_config(include_hashes=False),
                "project_hotels": self.list_project_hotels_summary(),
            }

    def list_tasks(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._tasks_lock():
            tasks = self._load_tasks()
            if status and status in VALID_STATUSES:
                return [t for t in tasks if t["status"] == status]
            return tasks

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._tasks_lock():
            for t in self._load_tasks():
                if t["id"] == task_id:
                    return t
            return None

    def create_task(
        self,
        title: str,
        note: str = "",
        workspace_dir: str = "",
        playbook_id: str = "",
        due_at: str = "",
        start_at: str = "",
        staged_files: list[dict[str, Any]] | None = None,
        inputs: list[str] | None = None,
        auto_match: bool = True,
        linked_tables: list[dict[str, Any]] | None = None,
        auto_rename_enabled: bool | None = None,
        rename_template: str = "{部门}{时间}",
        rename_field_regex: str = "",
        session_label: str = "",
        linked_todo_id: str = "",
        original_prompt: str = "",
        file_route: str = "copy",
        force_dedicated: bool = False,
        force_quick: bool = False,
        item_type: str = "",
        body: str = "",
        links: list[str] | None = None,
        tags: list[str] | None = None,
        pinned: bool = False,
        remind_at: str = "",
    ) -> dict[str, Any]:
        with self._tasks_lock():
            user_title_input = (title or "").strip()
            user_note_input = (note or "").strip()
            user_body_input = (body or "").strip()
            if user_title_input and user_note_input:
                if user_note_input.startswith(user_title_input) or user_title_input in user_note_input:
                    combined_user_text = user_note_input
                else:
                    combined_user_text = f"{user_title_input}\n{user_note_input}"
            else:
                combined_user_text = user_title_input or user_note_input

            has_staged = bool(staged_files)
            now_dt = _now()
            now_iso = now_dt.isoformat(timespec="seconds")
            anchor_today = now_dt.strftime("%Y-%m-%d")
            is_dedicated_candidate = bool(
                force_dedicated or (workspace_dir or "").strip() or (playbook_id or "").strip() or linked_tables
            )
            is_quick_candidate = bool(force_quick or has_staged or (linked_todo_id or "").strip() or inputs)

            if has_staged and not force_dedicated:
                first_orig = str(staged_files[0].get("orig_name") or "新建文件任务")
                raw_title = _clean_filename_title(first_orig) if not user_title_input else user_title_input
                raw_note = combined_user_text
                # Date parsing only scans user-entered text, never filenames; past dates are ignored
                parsed_due = extract_due_from_text(combined_user_text, now_iso, ignore_past=True)
                personal_body = user_body_input
            else:
                raw_title = user_title_input
                raw_note = user_note_input
                personal_body = user_body_input
                if not raw_title and inputs:
                    raw_title = _clean_filename_title(str(inputs[0]))
                if not raw_title:
                    raise ValueError("内容不能为空")
                # Split multiline input: line 1 as title, remaining lines as body (personal notes) or initial note (quick/dedicated)
                if "\n" in raw_title and not raw_note and not personal_body:
                    parts = [ln.rstrip() for ln in raw_title.splitlines() if ln.strip()]
                    raw_title = parts[0].strip()
                    rest = "\n".join(parts[1:]).strip()
                    if is_dedicated_candidate or is_quick_candidate:
                        raw_note = rest
                    else:
                        personal_body = rest
                parsed_due = extract_due_from_text(raw_title, now_iso, ignore_past=True)

            ws_dir = (workspace_dir or "").strip()
            pb_id = (playbook_id or "").strip()
            if not pb_id and auto_match and not force_quick:
                probe_parts = [raw_title, raw_note]
                for sf in staged_files or []:
                    probe_parts.append(str(sf.get("orig_name") or ""))
                for inp in inputs or []:
                    probe_parts.append(str(inp))
                matched = self.match_playbook(" ".join(probe_parts))
                if matched:
                    pb_id = matched["id"]

            pb_obj = self.get_playbook(pb_id) if pb_id else None
            if pb_id and not pb_obj:
                pb_id = ""
            if pb_obj and not ws_dir and pb_obj.get("template_path"):
                tp = Path(pb_obj["template_path"])
                ws_dir = str(tp.parent) if tp.suffix else pb_obj["template_path"]

            norm_tables = self._normalize_linked_tables(
                linked_tables, _detect_master_file(ws_dir) if ws_dir else "", ""
            )
            first_master = next((t["path"] for t in norm_tables if t.get("role") == "master"), "")
            if not ws_dir and first_master:
                # Auto-suggest folder from primary master table when user directly adds a table
                p_m = Path(first_master)
                if p_m.parent.exists():
                    ws_dir = str(p_m.parent)

            is_personal = not (
                force_dedicated or ws_dir or pb_id or norm_tables or force_quick or has_staged or (linked_todo_id or "").strip() or inputs
            )
            merged_personal_text = f"{raw_title}\n{personal_body}".strip()
            auto_urls = _extract_urls(merged_personal_text)
            final_links: list[str] = []
            seen_u: set[str] = set()
            for u in [*(links or []), *auto_urls]:
                us = str(u or "").strip()
                if us.lower().startswith(("http://", "https://")) and us not in seen_u:
                    seen_u.add(us)
                    final_links.append(us)

            auto_tags = _extract_hashtags(merged_personal_text)
            final_tags: list[str] = []
            seen_t: set[str] = set()
            for tg in [*(tags or []), *auto_tags]:
                ts = str(tg or "").strip().lstrip("#")
                if ts and ts not in seen_t:
                    seen_t.add(ts)
                    final_tags.append(ts)
                    if len(final_tags) >= 6:
                        break

            clean_itype = (item_type or "").strip().lower()
            if clean_itype in VALID_PERSONAL_TYPES:
                final_itype = clean_itype
            else:
                final_itype = "link" if (is_personal and final_links) else "todo"

            clean_remind = _normalize_remind_at(remind_at)
            explicit_due = _normalize_due_str(due_at)
            if is_personal:
                resolved_due = explicit_due or parsed_due
            elif force_dedicated or workspace_dir or linked_tables:
                resolved_due = explicit_due or parsed_due
            else:
                resolved_due = explicit_due or parsed_due or anchor_today

            resolved_start = (start_at or "").strip() or anchor_today
            if auto_rename_enabled is None:
                eff_auto_rename = bool(ws_dir) and not bool(pb_id) and not force_quick
            else:
                eff_auto_rename = bool(auto_rename_enabled)

            task_id = f"tsk_{now_dt.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"
            task: dict[str, Any] = {
                "id": task_id,
                "title": raw_title,
                "body": personal_body,
                "item_type": final_itype,
                "links": final_links,
                "tags": final_tags,
                "pinned": bool(pinned),
                "remind_at": clean_remind,
                "reminded": False,
                "chat_sessions": [],
                "status": "todo",
                "start_at": resolved_start,
                "due_at": resolved_due,
                "due_manual": bool(explicit_due),
                "playbook_id": pb_id,
                "workspace_dir": ws_dir,
                "master_file": first_master,
                "linked_tables": norm_tables,
                "auto_rename_enabled": eff_auto_rename,
                "rename_template": (rename_template or "{部门}{时间}").strip() or "{部门}{时间}",
                "rename_field_regex": (rename_field_regex or "").strip(),
                "stats_delta": "",
                "ai_summary": "",
                "artifacts": [],
                "versions": [],
                "run_logs": [],
                "timeline": [],
                "conflicts": [],
                "resolved_conflicts": [],
                "conversation_id": None,
                "session_label": (session_label or "").strip(),
                "gemini_session_id": "",
                "runner_engine": "",
                "runner_log": "",
                "runner_pid": None,
                "force_dedicated": bool(force_dedicated),
                "force_quick": bool(force_quick),
                "linked_todo_id": (linked_todo_id or "").strip(),
                "file_route": "inplace" if file_route == "inplace" else "copy",
                "original_prompt": (original_prompt or "").strip(),
                "pending_backup_snapshot": "",
                "running_started_at": None,
                "created_at": now_iso,
                "updated_at": now_iso,
                "completed_at": None,
            }

            if raw_note:
                task["timeline"].append(
                    self._normalize_node({
                        "kind": "note",
                        "text": raw_note,
                        "created_at": now_iso,
                        "merged": False,
                    })
                )

            for sf in staged_files or []:
                if isinstance(sf, dict):
                    committed = self._commit_staged_to_task(task, sf, file_note="")
                    if committed:
                        task["timeline"].append(committed)

            for inp in inputs or []:
                s_inp = str(inp).strip()
                if s_inp:
                    task["timeline"].append(
                        self._normalize_node({
                            "kind": "file",
                            "path": s_inp,
                            "name": Path(s_inp).name,
                            "orig_name": Path(s_inp).name,
                            "created_at": now_iso,
                            "merged": False,
                        })
                    )

            tasks = self._load_tasks()
            tasks.insert(0, task)
            self._save_tasks(_sort_tasks(tasks))
            return task

    def append_to_task(
        self,
        task_id: str,
        text: str = "",
        staged_files: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Append staged file(s) with an inline note (bound onto the file node) OR a plain text note."""
        with self._tasks_lock():
            clean_text = (text or "").strip()
            valid_staged = [sf for sf in (staged_files or []) if isinstance(sf, dict)]
            if not clean_text and not valid_staged:
                raise ValueError("追加内容不能为空")
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")

            if valid_staged:
                committed_any = False
                for sf in valid_staged:
                    node = self._commit_staged_to_task(target, sf, file_note=clean_text)
                    if node:
                        target["timeline"].append(node)
                        committed_any = True
                if not committed_any and clean_text:
                    target["timeline"].append(
                        self._normalize_node({
                            "kind": "note",
                            "text": clean_text,
                            "created_at": _now_iso(),
                            "merged": False,
                        })
                    )
            else:
                target["timeline"].append(
                    self._normalize_node({
                        "kind": "note",
                        "text": clean_text,
                        "created_at": _now_iso(),
                        "merged": False,
                    })
                )

            if target["status"] in {"done", "review"} and self.classify_task_mode(target) != "dedicated":
                target["status"] = "todo"
                target["completed_at"] = None
            elif target["status"] == "done":
                target["status"] = "todo"
                target["completed_at"] = None
            if target.get("workspace_dir") and not target.get("master_file"):
                target["master_file"] = _detect_master_file(target["workspace_dir"])
                if target["master_file"]:
                    target["linked_tables"] = self._normalize_linked_tables(
                        target.get("linked_tables"), target["master_file"], target.get("stats_delta", "")
                    )
            target["updated_at"] = _now_iso()
            self._save_tasks(_sort_tasks(tasks))
            return target

    def add_note_node(self, task_id: str, text: str) -> dict[str, Any]:
        return self.append_to_task(task_id=task_id, text=text, staged_files=None)

    def unstage_uploaded_file(self, stage_path: str) -> bool:
        """Clean up a staged temporary file if user removes its chip before submitting."""
        with self._tasks_lock():
            s = (stage_path or "").strip()
            if not s:
                return False
            try:
                p = Path(s).resolve()
                if p.parent == self.staging_dir.resolve() and p.exists() and p.is_file():
                    p.unlink(missing_ok=True)
                    return True
            except OSError:
                pass
            return False

    def _is_managed_subtable_file(self, task: dict[str, Any], file_path: Path) -> bool:
        try:
            resolved = file_path.resolve()
            expected_sub = self._target_subtable_dir(task).resolve()
            if resolved.parent == expected_sub:
                return True
            inbox_root = self.inbox_dir.resolve()
            if inbox_root in resolved.parents:
                return True
        except OSError:
            return False
        return False

    def remove_timeline_node(self, task_id: str, node_id: str) -> dict[str, Any]:
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            node = next((n for n in target["timeline"] if n["id"] == node_id), None)
            if node is None:
                return target
            if node.get("merged"):
                raise ValueError("已汇总归档的历史记录受保护，不可删除")

            target["timeline"] = [n for n in target["timeline"] if n["id"] != node_id]

            # Sync-delete unmerged mistakenly dropped file inside managed 已收分表/ directory
            if node.get("kind") == "file" and node.get("path"):
                f_path = Path(str(node["path"]))
                still_referenced = any(
                    other_n.get("kind") == "file" and str(other_n.get("path") or "") == str(f_path)
                    for other_t in tasks
                    for other_n in other_t.get("timeline", [])
                )
                if not still_referenced and f_path.exists() and f_path.is_file():
                    if self._is_managed_subtable_file(target, f_path):
                        try:
                            f_path.unlink(missing_ok=True)
                        except OSError:
                            pass

            target["updated_at"] = _now_iso()
            self._save_tasks(_sort_tasks(tasks))
            return target

    def update_task_meta(
        self,
        task_id: str,
        *,
        title: str | None = None,
        workspace_dir: str | None = None,
        master_file: str | None = None,
        linked_tables: list[dict[str, Any]] | None = None,
        playbook_id: str | None = None,
        start_at: str | None = None,
        due_at: str | None = None,
        force_dedicated: bool | None = None,
        auto_rename_enabled: bool | None = None,
        rename_template: str | None = None,
        rename_field_regex: str | None = None,
        session_label: str | None = None,
        conversation_id: str | None = None,
        file_route: str | None = None,
        item_type: str | None = None,
        body: str | None = None,
        links: list[str] | None = None,
        tags: list[str] | None = None,
        pinned: bool | None = None,
        remind_at: str | None = None,
        reminded: bool | None = None,
        stage_columns: dict[str, list[str]] | None = None,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            if title is not None and title.strip():
                target["title"] = title.strip()
                if not target.get("due_manual") and self.classify_task_mode(target) == "quick":
                    target["due_at"] = extract_due_from_text(target["title"], target.get("created_at"))
            if body is not None:
                target["body"] = body.strip()
            if item_type is not None:
                clean_it = item_type.strip().lower()
                if clean_it in VALID_PERSONAL_TYPES:
                    target["item_type"] = clean_it
            if links is not None:
                clean_links: list[str] = []
                seen_u: set[str] = set()
                for u in links:
                    us = str(u or "").strip()
                    if us.lower().startswith(("http://", "https://")) and us not in seen_u:
                        seen_u.add(us)
                        clean_links.append(us)
                target["links"] = clean_links
            elif title is not None or body is not None:
                merged_txt = f"{target.get('title', '')}\n{target.get('body', '')}"
                existing_links = list(target.get("links") or [])
                for u in _extract_urls(merged_txt):
                    if u not in existing_links:
                        existing_links.append(u)
                target["links"] = existing_links
            if tags is not None:
                clean_tags: list[str] = []
                seen_t: set[str] = set()
                for tg in tags:
                    ts = str(tg or "").strip().lstrip("#")
                    if ts and ts not in seen_t:
                        seen_t.add(ts)
                        clean_tags.append(ts)
                target["tags"] = clean_tags[:6]
            elif title is not None or body is not None:
                merged_txt = f"{target.get('title', '')}\n{target.get('body', '')}"
                existing_tags = list(target.get("tags") or [])
                for tg in _extract_hashtags(merged_txt):
                    if tg not in existing_tags and len(existing_tags) < 6:
                        existing_tags.append(tg)
                target["tags"] = existing_tags
            if pinned is not None:
                target["pinned"] = bool(pinned)
            if remind_at is not None:
                new_rem = _normalize_remind_at(remind_at)
                if new_rem != (target.get("remind_at") or ""):
                    target["remind_at"] = new_rem
                    target["reminded"] = False
            if reminded is not None:
                target["reminded"] = bool(reminded)
            if workspace_dir is not None:
                target["workspace_dir"] = workspace_dir.strip()
                if target["workspace_dir"] and not target.get("master_file"):
                    target["master_file"] = _detect_master_file(target["workspace_dir"])
            if master_file is not None:
                target["master_file"] = master_file.strip()
            if linked_tables is not None:
                norm_tables = self._normalize_linked_tables(linked_tables, "", "")
                target["linked_tables"] = norm_tables
                first_master = next((t["path"] for t in norm_tables if t.get("role") == "master"), "")
                target["master_file"] = first_master
                if first_master and not target.get("workspace_dir"):
                    p_m = Path(first_master)
                    if p_m.parent.exists():
                        target["workspace_dir"] = str(p_m.parent)
            else:
                target["linked_tables"] = self._normalize_linked_tables(
                    target.get("linked_tables"), target.get("master_file", ""), target.get("stats_delta", "")
                )
            if playbook_id is not None:
                clean_pb = playbook_id.strip()
                if clean_pb and not self.get_playbook(clean_pb):
                    raise ValueError(f"Playbook not found: {clean_pb}")
                target["playbook_id"] = clean_pb
            if start_at is not None:
                target["start_at"] = start_at.strip()
            if due_at is not None:
                target["due_at"] = _normalize_due_str(due_at)
                target["due_manual"] = True
            if force_dedicated is not None:
                target["force_dedicated"] = bool(force_dedicated)
            if auto_rename_enabled is not None:
                target["auto_rename_enabled"] = bool(auto_rename_enabled)
            if rename_template is not None:
                target["rename_template"] = rename_template.strip() or "{部门}{时间}"
            if rename_field_regex is not None:
                target["rename_field_regex"] = rename_field_regex.strip()
            if session_label is not None:
                target["session_label"] = session_label.strip()
            if conversation_id is not None:
                target["conversation_id"] = conversation_id.strip() or None
            if file_route is not None:
                target["file_route"] = "inplace" if file_route == "inplace" else "copy"
            if stage_columns is not None:
                target["stage_columns"] = normalize_stage_columns(stage_columns)
            elif not any(normalize_stage_columns(target.get("stage_columns")).values()):
                mp_auto = self._resolve_master_path(target)
                if mp_auto and Path(mp_auto).suffix.lower() in SPREADSHEET_EXTS and Path(mp_auto).exists():
                    try:
                        hdrs_auto, _ = read_sheet_table(mp_auto, max_rows=30)
                        if hdrs_auto:
                            target["stage_columns"] = auto_classify_stage_columns(hdrs_auto)
                    except Exception:
                        pass
            target["updated_at"] = _now_iso()
            self._save_tasks(_sort_tasks(tasks))
            return target

    def _sync_linked_todo(self, tasks: list[dict[str, Any]], source_task: dict[str, Any], done_flag: bool) -> None:
        todo_id = (source_task.get("linked_todo_id") or "").strip()
        if not todo_id:
            return
        todo_task = next((t for t in tasks if t["id"] == todo_id), None)
        if todo_task is None:
            return
        now = _now_iso()
        if done_flag:
            if todo_task["status"] != "done":
                todo_task["status"] = "done"
                todo_task["completed_at"] = now
                todo_task["updated_at"] = now
        else:
            if todo_task["status"] == "done":
                todo_task["status"] = "todo"
                todo_task["completed_at"] = None
                todo_task["updated_at"] = now

    def set_task_status(self, task_id: str, status: str) -> dict[str, Any]:
        """Set explicit task status (e.g., review -> done or 5s undo done -> review/todo) with delayed todo sync."""
        clean = (status or "").strip()
        if clean not in VALID_STATUSES:
            raise ValueError(f"Unsupported status: {status}")
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            now = _now_iso()
            target["status"] = clean
            if clean == "done":
                target["completed_at"] = now
                target["running_started_at"] = None
                self._sync_linked_todo(tasks, target, True)
            else:
                target["completed_at"] = None
                if clean != "running":
                    target["running_started_at"] = None
                self._sync_linked_todo(tasks, target, False)
            target["updated_at"] = now
            self._save_tasks(_sort_tasks(tasks))
            return target

    def toggle_done(self, task_id: str) -> dict[str, Any]:
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            if target["status"] == "running":
                return target
            if target["status"] == "done":
                target["status"] = "review" if target.get("ai_summary") else "todo"
                target["completed_at"] = None
                self._sync_linked_todo(tasks, target, False)
            else:
                target["status"] = "done"
                target["completed_at"] = _now_iso()
                self._sync_linked_todo(tasks, target, True)
            target["updated_at"] = _now_iso()
            self._save_tasks(tasks)
            return target

    def complete_task(self, task_id: str) -> dict[str, Any]:
        return self.set_task_status(task_id, "done")

    def delete_task(self, task_id: str) -> bool:
        with self._tasks_lock():
            tasks = self._load_tasks()
            remaining = [t for t in tasks if t["id"] != task_id]
            if len(remaining) == len(tasks):
                return False
            self._save_tasks(remaining)
            for p_clean in (
                self.data_dir / "field_locks" / f"{task_id}.json",
                self.doorbells_dir / f"{task_id}.json",
                self.triggers_dir / f"{task_id}.stop",
                self.data_dir / "logistics" / f"{task_id}.db",
                self.data_dir / "logistics" / f"{task_id}.db-wal",
                self.data_dir / "logistics" / f"{task_id}.db-shm",
            ):
                try:
                    p_clean.unlink(missing_ok=True)
                except OSError:
                    pass
            try:
                cancel_triggers_for_task(self.triggers_dir, task_id)
            except Exception:
                pass
            return True

    # ------------------------------------------------------------------
    # Personal Notes Reminders & AI Discussion Spawner
    # ------------------------------------------------------------------
    def get_due_reminders(self) -> list[dict[str, Any]]:
        now_key = _now().strftime("%Y-%m-%dT%H:%M")
        with self._tasks_lock():
            tasks = self._load_tasks()
            due: list[dict[str, Any]] = []
            for t in tasks:
                if t.get("status") == "done":
                    continue
                rem = str(t.get("remind_at") or "").strip()
                if rem and rem <= now_key:
                    due.append({
                        "id": t["id"],
                        "title": t["title"],
                        "item_type": t.get("item_type", "todo"),
                        "remind_at": rem,
                        "reminded": bool(t.get("reminded", False)),
                    })
            due.sort(key=lambda x: x["remind_at"])
            return due

    def scan_and_mark_due_reminders(self) -> list[dict[str, Any]]:
        now_key = _now().strftime("%Y-%m-%dT%H:%M")
        to_notify: list[dict[str, Any]] = []
        with self._tasks_lock():
            tasks = self._load_tasks()
            changed = False
            for t in tasks:
                if t.get("status") == "done" or t.get("reminded"):
                    continue
                rem = str(t.get("remind_at") or "").strip()
                if rem and rem <= now_key:
                    t["reminded"] = True
                    changed = True
                    to_notify.append({
                        "id": t["id"],
                        "title": t["title"],
                        "body": str(t.get("body") or "").strip(),
                        "item_type": t.get("item_type", "todo"),
                        "remind_at": rem,
                    })
            if changed:
                self._save_tasks(tasks)
        return to_notify

    def snooze_reminder(self, task_id: str, minutes: int = 15) -> dict[str, Any]:
        mins = max(1, min(int(minutes or 15), 7 * 24 * 60))
        next_rem = (_now() + timedelta(minutes=mins)).strftime("%Y-%m-%dT%H:%M")
        return self.update_task_meta(task_id=task_id, remind_at=next_rem, reminded=False)

    def dismiss_reminder(self, task_id: str) -> dict[str, Any]:
        return self.update_task_meta(task_id=task_id, remind_at="", reminded=True)


    def submit_task_for_review(
        self,
        task_id: str,
        summary: str,
        artifact_paths: list[str] | None = None,
        stats_delta: str = "",
        conflicts: list[dict[str, str]] | None = None,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")

            artifacts: list[dict[str, str]] = []
            for raw_p in artifact_paths or []:
                p_str = str(raw_p).strip()
                if p_str:
                    artifacts.append({"name": Path(p_str).name or p_str, "path": p_str})

            if (
                artifacts
                and (target.get("workspace_dir") or "").strip()
                and not (target.get("playbook_id") or "").strip()
                and not (target.get("master_file") or "").strip()
            ):
                target["master_file"] = artifacts[0]["path"]
            elif not artifacts and target.get("master_file"):
                artifacts = [{"name": Path(target["master_file"]).name, "path": target["master_file"]}]

            clean_summary = (summary or "").strip()
            clean_delta = (stats_delta or "").strip()

            def _parse_delta_parts(raw_d: str) -> tuple[int, int, int | None, bool]:
                txt_d = (raw_d or "").strip()
                if not txt_d:
                    return 0, 0, None, False
                has_zero_marker = "±" in txt_d
                pos_v = 0
                neg_v = 0
                m_both = re.search(r"\+\s*(\d+)\s*/\s*-\s*(\d+)", txt_d)
                if m_both:
                    pos_v = int(m_both.group(1))
                    neg_v = int(m_both.group(2))
                else:
                    for sm in re.finditer(r"([+\-])\s*(\d+)", txt_d):
                        val_i = int(sm.group(2))
                        if sm.group(1) == "+":
                            pos_v = max(pos_v, val_i)
                        else:
                            neg_v = max(neg_v, val_i)
                m_tot = re.search(r"(?:共\s*)?(\d+)\s*人", txt_d)
                tot_v = int(m_tot.group(1)) if m_tot else None
                return pos_v, neg_v, tot_v, (pos_v > 0 or neg_v > 0 or has_zero_marker)

            def _format_delta(pos_v: int, neg_v: int, tot_v: int | None) -> str:
                if pos_v == 0 and neg_v == 0:
                    body = "±0"
                elif pos_v > 0 and neg_v > 0:
                    body = f"+{pos_v}/-{neg_v}"
                elif pos_v > 0:
                    body = f"+{pos_v}"
                else:
                    body = f"-{neg_v}"
                return f"{body} · 共{tot_v}人" if tot_v is not None else body

            def _merge_closing_delta(existing_d: str, incoming_d: str) -> str:
                inc = (incoming_d or "").strip()
                ex = (existing_d or "").strip()
                if not ex:
                    return inc
                ex_pos, ex_neg, ex_tot, _ = _parse_delta_parts(ex)
                if ex_pos == 0 and ex_neg == 0:
                    return inc or ex
                if not inc:
                    return ex
                in_pos, in_neg, in_tot, _ = _parse_delta_parts(inc)
                tot_out = in_tot if in_tot is not None else ex_tot

                if in_pos > 0 or in_neg > 0:
                    if ex_tot is not None and in_tot is not None:
                        base_tot = ex_tot - (ex_pos - ex_neg)
                        if base_tot + (in_pos - in_neg) == in_tot and (in_pos >= ex_pos and in_neg >= ex_neg):
                            return _format_delta(in_pos, in_neg, in_tot)
                        if ex_tot + (in_pos - in_neg) == in_tot:
                            return _format_delta(ex_pos + in_pos, ex_neg + in_neg, in_tot)
                    return _format_delta(ex_pos + in_pos, ex_neg + in_neg, tot_out)

                pos_out, neg_out = ex_pos, ex_neg
                if in_tot is not None and ex_tot is not None and in_tot != ex_tot:
                    diff = in_tot - ex_tot
                    if diff > 0:
                        pos_out += diff
                    else:
                        neg_out += -diff
                return _format_delta(pos_out, neg_out, tot_out)

            stage_code = normalize_project_stage(target.get("project_stage"))
            norm_conflicts, l2_passive, l1_auto = triage_interrupts(conflicts, stage=stage_code)

            # Deterministic Post-Write Audit against pre-run backup snapshot
            audit_res: dict[str, Any] = {}
            after_master = artifacts[0]["path"] if artifacts else str(target.get("master_file") or "").strip()
            open_ver_snap = ""
            if target.get("versions") and target["versions"][-1].get("status") == "pending_conflict":
                open_ver_snap = str(target["versions"][-1].get("backup_snapshot") or "").strip()
            before_snap = open_ver_snap or str(target.get("pending_backup_snapshot") or "").strip()
            if (
                after_master
                and before_snap
                and Path(after_master).suffix.lower() in SPREADSHEET_EXTS
                and Path(after_master).exists()
                and Path(before_snap).exists()
            ):
                try:
                    audit_res = audit_master_diff(
                        before_snap,
                        after_master,
                        field_locks=self.field_locks.list_locks(task_id),
                    )
                    if audit_res.get("ok"):
                        target["post_write_audit"] = audit_res
                        if not clean_delta and audit_res.get("computed_delta"):
                            clean_delta = str(audit_res["computed_delta"])
                        self._append_run_log(
                            target,
                            f"写后真值审计：{audit_res.get('computed_delta')}（改 {audit_res.get('modified_cells', 0)} 格）",
                            level="info",
                        )
                        for lv_idx, lv in enumerate(audit_res.get("lock_violations") or []):
                            norm_conflicts.append({
                                "id": f"audit_lock_{lv_idx + 1}",
                                "desc": (
                                    f"[写后审计拦截] 「{lv['entity_key']}」的【{lv['field']}】已被人工锁定为"
                                    f"「{lv['locked_value']}」，但主表被改成了「{lv['table_value'] or '空'}」"
                                ),
                                "option_a": f"恢复锁定值（{lv['locked_value']}）",
                                "option_b": f"采纳新值（{lv['table_value'] or '空'}）",
                                "category": "data_conflict",
                                "category_label": CATEGORY_LABELS["data_conflict"],
                                "severity": "L3",
                                "target_name": lv["entity_key"],
                            })
                except Exception:
                    pass
            target["passive_gaps"] = l2_passive
            if l1_auto:
                existing_auto = list(target.get("auto_resolved_notes") or [])
                existing_auto.extend(l1_auto)
                target["auto_resolved_notes"] = existing_auto[-80:]
                self._append_run_log(
                    target,
                    f"L1 自动消解 {len(l1_auto)} 项（不打扰拍板）",
                    level="info",
                )
            if l2_passive:
                self._append_run_log(
                    target,
                    f"记录 L2 静默缺口 {len(l2_passive)} 项（非当前阶段阻断）",
                    level="info",
                )

            # Collect all unmerged files, prompt notes, and node IDs from this round for full lineage
            round_files: list[dict[str, Any]] = []
            round_notes: list[str] = []
            round_node_ids: list[str] = []
            seen_notes: set[str] = set()
            for n in target.get("timeline") or []:
                if n.get("merged"):
                    continue
                n_id = str(n.get("id") or "").strip()
                if n_id:
                    round_node_ids.append(n_id)
                if n.get("kind") == "file":
                    p_n = str(n.get("path") or "").strip()
                    round_files.append({
                        "name": str(n.get("name") or (Path(p_n).name if p_n else "")),
                        "orig_name": str(n.get("orig_name") or n.get("name") or ""),
                        "path": p_n,
                        "row_count": int(n.get("row_count") or 0),
                    })
                    txt = str(n.get("note") or "").strip()
                else:
                    txt = str(n.get("text") or "").strip()
                if txt and txt not in seen_notes:
                    seen_notes.add(txt)
                    round_notes.append(txt)

            round_prompt_note = "\n".join(round_notes).strip()
            has_new_inputs = bool(round_files) or bool(round_prompt_note)

            for node in target["timeline"]:
                node["merged"] = True

            now_dt = _now()
            now_iso = now_dt.isoformat(timespec="seconds")
            versions = target.setdefault("versions", [])
            pending_bak = str(target.get("pending_backup_snapshot") or "").strip()

            is_closing_pending = (
                not has_new_inputs
                and bool(versions)
                and str(versions[-1].get("status") or "") == "pending_conflict"
            )

            final_delta = clean_delta
            if is_closing_pending:
                target["latest_is_query"] = False
                cur_ver = versions[-1]
                ver_num = int(cur_ver.get("version") or len(versions))
                final_delta = _merge_closing_delta(str(cur_ver.get("stats_delta") or ""), clean_delta)
                cur_ver["updated_at"] = now_iso
                cur_ver["summary"] = clean_summary
                if audit_res.get("ok") and audit_res.get("computed_delta"):
                    fd_pos, fd_neg, fd_tot, _ = _parse_delta_parts(final_delta)
                    b_cnt = int(audit_res.get("before_count") or 0)
                    a_cnt = int(audit_res.get("after_count") or 0)
                    if fd_tot != a_cnt or (b_cnt + fd_pos - fd_neg) != a_cnt:
                        final_delta = str(audit_res["computed_delta"])
                cur_ver["stats_delta"] = final_delta
                cur_ver["artifacts"] = artifacts
                if not cur_ver.get("backup_snapshot") and pending_bak:
                    cur_ver["backup_snapshot"] = pending_bak
                if norm_conflicts:
                    existing_cfs = list(cur_ver.get("conflicts") or [])
                    known_ids = {c.get("id") for c in existing_cfs if c.get("id")}
                    known_descs = {c.get("desc") for c in existing_cfs if c.get("desc")}
                    for c in norm_conflicts:
                        if c["id"] not in known_ids and c["desc"] not in known_descs:
                            vc_new: dict[str, Any] = {"id": c["id"], "desc": c["desc"], "choice": "", "resolved_at": ""}
                            for opt_k in ("action_tag", "target_name", "dept", "meta", "affected_count"):
                                if c.get(opt_k):
                                    vc_new[opt_k] = c[opt_k]
                            existing_cfs.append(vc_new)
                    cur_ver["conflicts"] = existing_cfs
                    cur_ver["status"] = "pending_conflict"
                else:
                    cur_ver["status"] = "done"
                    if artifacts:
                        cur_ver["output_snapshot"] = self._snapshot_output_artifact(artifacts[0]["path"], ver_num)
            else:
                is_read_only_query = False
                master_now = str(target.get("master_file") or "").strip()
                has_unmerged_files = bool(round_files)
                has_extra_artifacts = any(
                    os.path.normcase(str(a.get("path") or "")) != os.path.normcase(master_now)
                    for a in artifacts
                ) if master_now else bool(artifacts)
                if (
                    bool(versions)
                    and master_now
                    and pending_bak
                    and not has_unmerged_files
                    and not has_extra_artifacts
                    and not norm_conflicts
                    and Path(master_now).exists()
                    and Path(pending_bak).exists()
                ):
                    try:
                        h_before = hashlib.sha256(Path(pending_bak).read_bytes()).hexdigest()
                        h_after = hashlib.sha256(Path(master_now).read_bytes()).hexdigest()
                        if h_before == h_after:
                            is_read_only_query = True
                    except OSError:
                        pass

                if is_read_only_query:
                    ver_num = max([int(v.get("version") or 0) for v in versions], default=0)
                    target["latest_is_query"] = True
                    final_delta = str(target.get("stats_delta") or clean_delta).strip()
                    self._append_run_log(
                        target,
                        f"只读查询完成（主表未变动，保持 v{ver_num}）：{clean_summary[:100]}",
                        level="info",
                    )
                else:
                    target["latest_is_query"] = False
                    ver_num = (max([int(v.get("version") or 0) for v in versions], default=0)) + 1
                    ver_conflicts = []
                    for c in norm_conflicts:
                        vc_row: dict[str, Any] = {"id": c["id"], "desc": c["desc"], "choice": "", "resolved_at": ""}
                        for opt_k in ("action_tag", "target_name", "dept", "meta", "affected_count"):
                            if c.get(opt_k):
                                vc_row[opt_k] = c[opt_k]
                        ver_conflicts.append(vc_row)
                    out_snap = ""
                    if not ver_conflicts and artifacts:
                        out_snap = self._snapshot_output_artifact(artifacts[0]["path"], ver_num)
                    versions.append({
                        "version": ver_num,
                        "status": "pending_conflict" if ver_conflicts else "done",
                        "created_at": now_iso,
                        "updated_at": now_iso,
                        "time_label": now_dt.strftime("%m-%d %H:%M"),
                        "input_files": round_files,
                        "prompt_note": round_prompt_note,
                        "timeline_node_ids": round_node_ids,
                        "conflicts": ver_conflicts,
                        "summary": clean_summary,
                        "stats_delta": clean_delta,
                        "artifacts": artifacts,
                        "backup_snapshot": pending_bak,
                        "output_snapshot": out_snap,
                    })
                    if len(versions) > 200:
                        target["versions"] = versions[-200:]

            if not norm_conflicts:
                target["pending_backup_snapshot"] = ""

            if final_delta and target.get("linked_tables"):
                for tbl in target["linked_tables"]:
                    if tbl.get("role") == "master" and (
                        not artifacts or os.path.normcase(tbl.get("path", "")) == os.path.normcase(artifacts[0]["path"])
                    ):
                        tbl["stats_delta"] = final_delta
                        break

            if not target.get("latest_is_query"):
                self._append_run_log(
                    target,
                    f"v{ver_num} 处理完成" + (f"（{final_delta}）" if final_delta else "") + f"：{clean_summary[:120]}",
                    level="info",
                )

            target["ai_summary"] = clean_summary
            target["stats_delta"] = final_delta
            target["artifacts"] = artifacts
            target["conflicts"] = norm_conflicts
            target["status"] = "review"
            target["pending_resolutions"] = []
            target["dispatch_ack"] = ""
            target["running_started_at"] = None
            target["runner_pid"] = None
            if conversation_id:
                target["conversation_id"] = conversation_id
            target["updated_at"] = now_iso
            self._save_tasks(tasks)
            return target

    def resolve_allowed_local_path(self, raw_path: str) -> Path:
        """Validate that raw_path points to an existing file/dir registered inside Workdesk."""
        raw = (raw_path or "").strip()
        if not raw:
            raise ValueError("路径为空")
        target = Path(raw).resolve()
        if not target.exists():
            raise FileNotFoundError(f"文件或目录不存在：{raw}")

        target_norm = os.path.normcase(str(target))
        allowed_roots: list[Path] = [self.data_dir.resolve()]
        allowed_files: set[str] = set()

        with self._tasks_lock():
            tasks = self._load_tasks()
            playbooks = self.list_playbooks()

        for t in tasks:
            ws = (t.get("workspace_dir") or "").strip()
            if ws:
                allowed_roots.append(Path(ws).resolve())
            mf = (t.get("master_file") or "").strip()
            if mf:
                mp = Path(mf).resolve()
                allowed_files.add(os.path.normcase(str(mp)))
                allowed_roots.append(mp.parent / ".history")
                allowed_roots.append(mp.parent / f".{mp.stem}.ref")
            for tbl in t.get("linked_tables") or []:
                tp_str = str((tbl or {}).get("path") or "").strip()
                if tp_str:
                    tp_p = Path(tp_str).resolve()
                    allowed_files.add(os.path.normcase(str(tp_p)))
                    allowed_roots.append(tp_p.parent / ".history")
                    allowed_roots.append(tp_p.parent / f".{tp_p.stem}.ref")
            for art in t.get("artifacts") or []:
                ap = str((art or {}).get("path") or "").strip()
                if ap:
                    allowed_files.add(os.path.normcase(str(Path(ap).resolve())))
            for ver in t.get("versions") or []:
                for vart in ver.get("artifacts") or []:
                    vap = str((vart or {}).get("path") or "").strip()
                    if vap:
                        allowed_files.add(os.path.normcase(str(Path(vap).resolve())))
                for snap_k in ("backup_snapshot", "output_snapshot"):
                    sp = str((ver or {}).get(snap_k) or "").strip()
                    if sp:
                        allowed_files.add(os.path.normcase(str(Path(sp).resolve())))
            for node in t.get("timeline") or []:
                np = str((node or {}).get("path") or "").strip()
                if np:
                    allowed_files.add(os.path.normcase(str(Path(np).resolve())))

        for pb in playbooks:
            tp = str((pb or {}).get("template_path") or "").strip()
            if tp:
                tp_resolved = Path(tp).resolve()
                allowed_files.add(os.path.normcase(str(tp_resolved)))
                if tp_resolved.suffix:
                    allowed_roots.append(tp_resolved.parent)
                else:
                    allowed_roots.append(tp_resolved)

        if target_norm in allowed_files:
            return target
        for root in allowed_roots:
            try:
                if target == root or target.is_relative_to(root):
                    return target
            except ValueError:
                continue
        raise PermissionError("仅允许打开工作节点内已登记的本地文件或目录")

    def lock_field_values(self, task_id: str, records: list[dict[str, Any]]) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.field_locks.upsert_locks(task_id, records)

    def list_field_locks(self, task_id: str) -> list[dict[str, Any]]:
        return self.field_locks.list_locks(task_id)

    def validate_table_changes(self, task_id: str, proposed_changes: list[dict[str, Any]]) -> dict[str, Any]:
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            stage = normalize_project_stage(task.get("project_stage"))
        return self.field_locks.validate_changes(task_id, proposed_changes, stage=stage)

    def _resolve_master_path(self, task: dict[str, Any]) -> str:
        mf = str(task.get("master_file") or "").strip()
        if mf and Path(mf).exists():
            return mf
        for tbl in task.get("linked_tables") or []:
            if tbl.get("role") == "master" and str(tbl.get("path") or "").strip():
                p = str(tbl["path"]).strip()
                if Path(p).exists():
                    return p
        ws = str(task.get("workspace_dir") or "").strip()
        if ws:
            det = _detect_master_file(ws)
            if det and Path(det).exists():
                return det
        return mf

    def detect_stage_columns(self, task_id: str, *, save: bool = True) -> dict[str, Any]:
        """Auto-detect master spreadsheet headers and classify them into L1/L2/L3/check/ignore."""
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            master_path = self._resolve_master_path(target)
            if not master_path or not Path(master_path).exists():
                raise FileNotFoundError("未找到可用的主汇总表，请先在项目配置中绑定主表路径。")
            headers, _ = read_sheet_table(master_path, max_rows=30)
            if not headers:
                raise ValueError("未能从主表中识别出有效表头。")
            classified = auto_classify_stage_columns(headers)
            if save:
                target["stage_columns"] = classified
                target["updated_at"] = _now_iso()
                self._save_tasks(tasks)
            return {
                "master_path": master_path,
                "headers": headers,
                "stage_columns": classified,
            }

    def inspect_master_table(self, task_id: str, *, include_all_columns: bool = False) -> dict[str, Any]:
        """Stage-gated master spreadsheet inspection with Excel formula check aggregation."""
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            stage = normalize_project_stage(task.get("project_stage"))
            sc = normalize_stage_columns(task.get("stage_columns"))
            master_path = self._resolve_master_path(task)
        if not master_path or not Path(master_path).exists():
            return {"error": "未找到可用的主汇总表，请先绑定主表路径。"}
        res = inspect_master_table_for_stage(
            master_path,
            stage=stage,
            stage_columns=sc,
            include_all_columns=include_all_columns,
            field_locks=self.field_locks.list_locks(task_id),
        )
        if "error" not in res and not any(sc.values()) and res.get("stage_columns"):
            with self._tasks_lock():
                tasks = self._load_tasks()
                t2 = next((t for t in tasks if t["id"] == task_id), None)
                if t2 is not None and not any(normalize_stage_columns(t2.get("stage_columns")).values()):
                    t2["stage_columns"] = normalize_stage_columns(res["stage_columns"])
                    self._save_tasks(tasks)
        return res

    def unlock_field_value(self, task_id: str, entity_key: str, field: str) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.field_locks.remove_lock(task_id, entity_key, field)

    def sync_logistics_guests(self, task_id: str) -> dict[str, Any]:
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            master_path = self._resolve_master_path(task)
        if not master_path or not Path(master_path).exists():
            raise FileNotFoundError("未找到可用的主汇总表，请先绑定主表路径。")
        latest_v = 0
        try:
            t_obj = self.get_task(task_id)
            vers = (t_obj or {}).get("versions") or []
            if vers:
                latest_v = int(vers[-1].get("version") or len(vers))
        except Exception:
            latest_v = 0
        return self.logistics.sync_guests_from_master(task_id, master_path, master_version=latest_v)

    def import_logistics_trips(self, task_id: str, excel_path: str) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        p = self.resolve_allowed_local_path(excel_path)
        return self.logistics.import_trips_from_excel(task_id, p)

    def upsert_logistics_items(
        self,
        task_id: str,
        kind: str,
        items: list[dict[str, Any]],
        *,
        actor: str = "agent",
    ) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.upsert_items(task_id, kind, items, actor=actor)

    def approve_logistics_blue(self, task_id: str, kinds: list[str] | None = None) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.approve_agent_changes(task_id, kinds=kinds)

    def auto_assign_logistics(
        self,
        task_id: str,
        kind: str,
        *,
        hotel_name: str = "主酒店",
        room_type: str = "标间",
        meal_date: str = "",
        meal_slot: str = "晚餐",
        capacity: int = 0,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        k = str(kind or "").strip().lower()
        if k == "rooms":
            return self.logistics.auto_assign_rooms(
                task_id, hotel_name=hotel_name, room_type=room_type, capacity=capacity or 2
            )
        if k == "meals":
            return self.logistics.auto_assign_meals(
                task_id, meal_date=meal_date, meal_slot=meal_slot, table_capacity=capacity or 10
            )
        raise ValueError("自动粗排仅支持 rooms 或 meals")

    def check_and_sync_master(
        self,
        task_id: str,
        *,
        force: bool = False,
        allow_mass_change: bool = False,
    ) -> dict[str, Any]:
        """Check bound master Excel mtime; if changed (or force=True), SSOT-sync guests & trips with WPS retry and >20 diff guard."""
        import time as _time
        import zipfile as _zipfile

        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            master_path = self._resolve_master_path(task)
            vers = task.get("versions") or []
            latest_v = int(vers[-1].get("version") or len(vers)) if vers else 0
            start_at = str(task.get("start_at") or "")
            due_at = str(task.get("due_at") or "")
            task_title = str(task.get("title") or "")
        if not master_path:
            return {"changed": False, "reason": "no_master"}
        mp_obj = Path(master_path)
        if not mp_obj.exists():
            return {"changed": False, "reason": "missing_file"}
        cur_mtime = int(mp_obj.stat().st_mtime_ns)
        with self.logistics._connect(task_id) as conn:
            last_mtime = int(self.logistics._load_meta_json(conn, "last_master_mtime_ns", 0) or 0)
            has_baseline = self.logistics._load_meta_json(conn, "master_sync_baseline", None) is not None
        if not force and not allow_mass_change and has_baseline and last_mtime > 0 and cur_mtime == last_mtime:
            return {"changed": False, "mtime_ns": cur_mtime}

        sync_g = None
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                sync_g = self.logistics.sync_guests_from_master(
                    task_id, mp_obj, master_version=latest_v, allow_mass_change=bool(allow_mass_change)
                )
                last_exc = None
                break
            except (PermissionError, _zipfile.BadZipFile) as exc:
                last_exc = exc
                if attempt == 0:
                    _time.sleep(0.3)
        if last_exc is not None or sync_g is None:
            warn_msg = f"总表「{mp_obj.name}」正被 WPS/Excel 占用或写入中，请保存后点击刷新重试"
            try:
                with self.logistics._connect(task_id) as conn:
                    self.logistics._save_meta_json(conn, "last_sync_warning", warn_msg)
            except Exception:
                pass
            return {"changed": False, "warning": warn_msg, "mtime_ns": cur_mtime}

        if sync_g.get("blocked"):
            return {
                "changed": False,
                "blocked": True,
                "reason": sync_g.get("reason") or "mass_diff",
                "pending_mass_sync": sync_g.get("pending_mass_sync"),
                "master_count": sync_g.get("master_count"),
                "mtime_ns": cur_mtime,
            }

        sync_t = self.logistics.sync_trips_from_master(
            task_id, mp_obj, start_at=start_at, due_at=due_at, task_title=task_title
        )
        # Keep task.master_tables[0].row_count in sync with live Excel master_count
        m_cnt = int(sync_g.get("master_count") or 0)
        try:
            with self._tasks_lock():
                tasks = self._load_tasks()
                for t in tasks:
                    if t.get("id") == task_id:
                        for key_tbl in ("master_tables", "linked_tables"):
                            mts = t.get(key_tbl)
                            if isinstance(mts, list):
                                for item in mts:
                                    if isinstance(item, dict) and (key_tbl == "master_tables" or item.get("role") == "master"):
                                        item["row_count"] = m_cnt
                        self._save_tasks(tasks)
                        break
        except Exception:
            pass
        return {
            "changed": True,
            "mtime_ns": cur_mtime,
            "master_count": m_cnt,
            "sync_guests": sync_g,
            "sync_trips": sync_t,
        }

    def get_logistics_board(self, task_id: str, view: str = "overview") -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        try:
            self.check_and_sync_master(task_id, force=False)
        except Exception:
            pass
        return self.logistics.get_board(task_id, view=view)

    def set_logistics_colors(self, task_id: str, colors: dict[str, str]) -> dict[str, str]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.set_colors(task_id, colors)

    def export_logistics_excel(self, task_id: str, kind: str = "all", *, allowed_hotel_ids: list[str] | None = None) -> dict[str, Any]:
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            ws = str(task.get("workspace_dir") or "").strip()
        out_dir = Path(ws) / "保障导出" if ws and Path(ws).exists() else (self.inbox_dir / task_id / "保障导出")
        paths = self.logistics.export_excel(task_id, out_dir, kind=kind, allowed_hotel_ids=allowed_hotel_ids)
        return {"exported_paths": paths}

    def sync_logistics_trips_from_master(
        self,
        task_id: str,
        column_map: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            master_path = self._resolve_master_path(task)
        if not master_path or not Path(master_path).exists():
            raise FileNotFoundError("未找到可用的主汇总表，请先绑定主表路径。")
        return self.logistics.sync_trips_from_master(
            task_id,
            master_path,
            column_map=column_map,
            start_at=str(task.get("start_at") or ""),
            due_at=str(task.get("due_at") or ""),
            task_title=str(task.get("title") or ""),
        )

    def apply_logistics_flight_templates(
        self,
        task_id: str,
        *,
        fetch_remote: bool = True,
        nocache: bool = False,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            start_at = str(task.get("start_at") or "")
            due_at = str(task.get("due_at") or "")
            task_title = str(task.get("title") or "")
        return self.logistics.apply_flight_templates(
            task_id,
            fetch_remote=fetch_remote,
            nocache=nocache,
            start_at=start_at,
            due_at=due_at,
            task_title=task_title,
        )

    def get_logistics_worker_config(self) -> dict[str, Any]:
        return self.logistics.get_worker_config(include_secret=False)

    def save_logistics_worker_config(
        self,
        worker_url: str,
        worker_token: str = "__KEEP__",
        proxy_url: str = "http://127.0.0.1:10808",
        enable_12306: bool = True,
        insecure_ssl: bool = True,
        train_worker_url: str | None = None,
        train_worker_token: str = "__KEEP__",
    ) -> dict[str, Any]:
        return self.logistics.save_worker_config(
            worker_url=worker_url,
            worker_token=worker_token,
            proxy_url=proxy_url,
            enable_12306=enable_12306,
            insecure_ssl=insecure_ssl,
            train_worker_url=train_worker_url,
            train_worker_token=train_worker_token,
        )

    def test_logistics_worker(
        self,
        worker_url: str | None = None,
        worker_token: str | None = None,
        proxy_url: str | None = None,
        insecure_ssl: bool | None = None,
        kind: str = "flight",
    ) -> dict[str, Any]:
        return self.logistics.test_worker_connection(
            worker_url=worker_url,
            worker_token=worker_token,
            proxy_url=proxy_url,
            insecure_ssl=insecure_ssl,
            kind=kind,
        )

    def select_logistics_flight_segment(
        self,
        task_id: str,
        transport_no: str,
        dep_station: str,
        arr_station: str,
        dep_time: str,
        arr_time: str,
    ) -> dict[str, Any]:
        return self.logistics.select_flight_segment(
            task_id=task_id,
            transport_no=transport_no,
            dep_station=dep_station,
            arr_station=arr_station,
            dep_time=dep_time,
            arr_time=arr_time,
        )

    def refresh_logistics_cached_flight(
        self,
        task_id: str,
        transport_no: str,
        trip_date: str = "",
    ) -> dict[str, Any]:
        return self.logistics.refresh_cached_flight(
            task_id=task_id,
            transport_no=transport_no,
            trip_date=trip_date,
        )

    def resolve_logistics_sync_alert(self, task_id: str, alert_id: str, note: str = "") -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.resolve_sync_alert(task_id, alert_id, note=note)

    def resolve_logistics_backfill(self, task_id: str, item_id: str) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.resolve_backfill_item(task_id, item_id)

    def archive_logistics_guests(self, task_id: str, guest_ids: list[str]) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.archive_orphan_guests(task_id, guest_ids)

    def update_logistics_guest_attendance(
        self,
        task_id: str,
        guest_id: str,
        attendance_status: str,
        *,
        release_assignments: bool = False,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.update_guest_attendance(
            task_id,
            guest_id,
            attendance_status,
            release_assignments=release_assignments,
        )

    def save_logistics_hotels_config(
        self,
        task_id: str,
        hotels_config: list[dict[str, Any]],
        *,
        sync_rooms: bool = True,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.save_hotels_config(task_id, hotels_config, sync_rooms=sync_rooms)

    def logistics_room_action(
        self,
        task_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.room_action(task_id, action, payload=payload)

    def logistics_transfer_action(
        self,
        task_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.transfer_action(task_id, action, payload=payload)

    def logistics_report_action(
        self,
        task_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._tasks_lock():
            if self.get_task(task_id) is None:
                raise KeyError(f"Task not found: {task_id}")
        return self.logistics.report_action(task_id, action, payload=payload)
