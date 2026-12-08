"""Local-first atomic storage & Excel department auto-renaming engine for zywoo工作节点 (v0.3)."""

from __future__ import annotations

import base64
import binascii
from collections import Counter
from datetime import date, datetime, timedelta
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape
import zipfile
from typing import Any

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

DEFAULT_OPTIMIZER_SYSTEM_PROMPT = (
    "你是个人办公 AI 工作台的意图理解与提示词润色专家。你的任务不是把短句机械扩写成冗长规则，"
    "而是读懂用户的真实使用场景和交付对象，用极简自然的中文补齐“怎样才算好用”的核心引导。\n"
    "请严格遵守：\n"
    "1. 先判别意图场景，再按场景给恰如其分的交付引导（绝不套用固定八股模板）：\n"
    "   - 微信通知/群发摘要/沟通文案类：立足手机微信快速阅读与一键转发场景，引导提炼最核心的行动要素（时间/地点/核心要求/截止与联系人），"
    "短句分行或极简排版、一屏扫完，主动砍掉公文套话与冗长职级罗列，严禁要求“无遗漏”；\n"
    "   - 表格/数据统计/清洗类：引导保护既有公式与格式、对齐字段、核对关键指标并汇报增减变动；\n"
    "   - 文档分析/汇报/通用整理类：明确受众、结论先行与交付形式即可。\n"
    "2. 克制篇幅、反过度细化：简单需求改写为 2~4 句自然中文即可，严禁把十几字吹成几百字检查清单，不加“目标：/处理规则：”等生硬前缀。\n"
    "3. 忠于原意，绝不编造不存在的文件路径或数据；直接输出优化后的指令正文，不加解释。"
)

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


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp_path.write_bytes(data)
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _atomic_write_text(path: Path, content: str) -> None:
    _atomic_write_bytes(path, content.encode("utf-8"))


def _atomic_write_json(path: Path, data: Any) -> None:
    _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _extract_dept_from_filename(orig_name: str) -> str:
    stem = Path(orig_name).stem
    for w in GENERIC_FILENAME_WORDS:
        stem = stem.replace(w, " ")
    stem = re.sub(r"\(\d+\)|（\d+）", " ", stem)
    m = re.search(
        r"(公益[一二三四五六七八九十\d]+部(?:[一二三四五六七八九十\d]+局)?|[一二三四五六七八九十\d]+部[一二三四五六七八九十\d]+局|[\u4e00-\u9fa5]{2,10}(?:部|局|中心|院|室|办))",
        stem,
    )
    if m:
        return _sanitize_token(m.group(1))
    return ""


def _scan_rows_for_dept(rows: list[list[Any]]) -> tuple[str, int]:
    """Locate department header in first 5 rows and count non-empty data rows + dominant department."""
    if not rows:
        return "", 0

    header_row_idx: int | None = None
    dept_col_idx: int | None = None

    for r_idx in range(min(12, len(rows))):
        row = rows[r_idx]
        norm_cells = [re.sub(r"\s+", "", str(c or "")) for c in row]
        for c_idx, val in enumerate(norm_cells):
            if val in EXACT_DEPT_HEADERS:
                header_row_idx = r_idx
                dept_col_idx = c_idx
                break
        if dept_col_idx is not None:
            break

    if dept_col_idx is None:
        for r_idx in range(min(12, len(rows))):
            row = rows[r_idx]
            norm_cells = [re.sub(r"\s+", "", str(c or "")) for c in row]
            for c_idx, val in enumerate(norm_cells):
                if "部门" in val and "汇总" not in val:
                    header_row_idx = r_idx
                    dept_col_idx = c_idx
                    break
            if dept_col_idx is not None:
                break

    start_idx = (header_row_idx + 1) if header_row_idx is not None else 2
    row_count = 0
    dept_counter: Counter[str] = Counter()

    for r_idx in range(start_idx, len(rows)):
        row = rows[r_idx]
        non_empty = [c for c in row if c is not None and str(c).strip() != ""]
        if len(non_empty) < 2:
            continue
        first_str = str(non_empty[0]).strip()
        if first_str in {"合计", "总计", "说明", "备注"}:
            continue
        row_count += 1
        if dept_col_idx is not None and dept_col_idx < len(row):
            raw_dept = str(row[dept_col_idx] or "").strip()
            clean_dept = _sanitize_token(raw_dept)
            if clean_dept and clean_dept not in {"无", "否", "是", "-", "/"}:
                dept_counter[clean_dept] += 1

    dominant_dept = dept_counter.most_common(1)[0][0] if dept_counter else ""
    return dominant_dept, row_count


def _col_ref_to_idx(cell_ref: str) -> int:
    idx = 0
    for ch in cell_ref:
        if "A" <= ch <= "Z":
            idx = idx * 26 + (ord(ch) - 64)
        elif "a" <= ch <= "z":
            idx = idx * 26 + (ord(ch) - 96)
        else:
            break
    return max(0, idx - 1)


def _fast_read_xlsx_rows(raw_bytes: bytes, max_rows: int = 2000, max_cols: int = 60) -> list[list[Any]]:
    """Zero-dependency stdlib XML parser for .xlsx/.xlsm (~1-3ms vs ~610ms cold openpyxl import)."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        namelist = set(zf.namelist())

        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in namelist:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}si"):
                parts = [
                    t.text or ""
                    for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
                ]
                shared_strings.append("".join(parts))

        target_sheet_path = "xl/worksheets/sheet1.xml"
        if "xl/workbook.xml" in namelist and "xl/_rels/workbook.xml.rels" in namelist:
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            rid_to_target: dict[str, str] = {}
            for rel in rels_root:
                rid = rel.attrib.get("Id", "")
                tgt = rel.attrib.get("Target", "").lstrip("/")
                if rid and tgt:
                    if not tgt.startswith("xl/"):
                        tgt = f"xl/{tgt}"
                    rid_to_target[rid] = tgt

            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_entries: list[tuple[str, str]] = []
            for sh in wb_root.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet"):
                sname = sh.attrib.get("name", "")
                rid = sh.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")
                sp = rid_to_target.get(rid, "")
                if sp in namelist:
                    sheet_entries.append((sname, sp))

            if sheet_entries:
                target_sheet_path = sheet_entries[0][1]
                for sname, sp in sheet_entries:
                    if any(k in sname for k in ("报名", "明细", "名单")) and "部门汇总" not in sname:
                        target_sheet_path = sp
                        break

        if target_sheet_path not in namelist:
            ws_files = sorted(n for n in namelist if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not ws_files:
                return []
            target_sheet_path = ws_files[0]

        ns_main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        ws_root = ET.fromstring(zf.read(target_sheet_path))
        rows_out: list[list[Any]] = []

        for r_count, row_el in enumerate(ws_root.iter(f"{ns_main}row")):
            if r_count >= max_rows:
                break
            row_vals: list[Any] = [""] * max_cols
            has_any = False
            for c_el in row_el:
                if c_el.tag != f"{ns_main}c":
                    continue
                ref = c_el.attrib.get("r", "")
                col_idx = _col_ref_to_idx(ref) if ref else 0
                if col_idx >= max_cols:
                    continue
                ctype = c_el.attrib.get("t", "")
                val_str = ""
                if ctype == "inlineStr":
                    val_str = "".join(t.text or "" for t in c_el.iter(f"{ns_main}t"))
                else:
                    v_el = c_el.find(f"{ns_main}v")
                    if v_el is not None and v_el.text is not None:
                        if ctype == "s":
                            try:
                                s_idx = int(v_el.text)
                                val_str = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                            except ValueError:
                                val_str = v_el.text
                        else:
                            val_str = v_el.text
                if val_str != "":
                    row_vals[col_idx] = val_str
                    has_any = True
            rows_out.append(row_vals if has_any else [])
        return rows_out


def _warmup_spreadsheet_libs() -> None:
    try:
        import openpyxl  # noqa: F401
    except Exception:
        pass


threading.Thread(target=_warmup_spreadsheet_libs, daemon=True).start()


def _read_rows_matrix(raw_bytes: bytes, orig_filename: str, max_rows: int = 2000) -> tuple[list[list[Any]], bool]:
    ext = Path(orig_filename).suffix.lower()
    if ext not in SPREADSHEET_EXTS:
        return [], False

    rows_matrix: list[list[Any]] = []
    if ext in {".xlsx", ".xlsm"}:
        try:
            rows_matrix = _fast_read_xlsx_rows(raw_bytes, max_rows=max_rows)
        except Exception:
            rows_matrix = []

        if not rows_matrix:
            try:
                import openpyxl  # type: ignore

                wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
                try:
                    target_name = wb.sheetnames[0]
                    for sname in wb.sheetnames:
                        if any(k in sname for k in ("报名", "明细", "名单")) and "部门汇总" not in sname:
                            target_name = sname
                            break
                    ws = wb[target_name]
                    for idx, row in enumerate(ws.iter_rows(values_only=True)):
                        if idx >= max_rows:
                            break
                        rows_matrix.append(list(row[:60]))
                finally:
                    wb.close()
            except Exception:
                rows_matrix = []
    elif ext == ".xls":
        try:
            import xlrd  # type: ignore

            book = xlrd.open_workbook(file_contents=raw_bytes)
            sheet = book.sheet_by_index(0)
            for s_idx in range(book.nsheets):
                cand = book.sheet_by_index(s_idx)
                if any(k in cand.name for k in ("报名", "明细", "名单")) and "部门汇总" not in cand.name:
                    sheet = cand
                    break
            for r_idx in range(min(max_rows, sheet.nrows)):
                rows_matrix.append(sheet.row_values(r_idx, 0, min(60, sheet.ncols)))
        except Exception:
            rows_matrix = []

    return rows_matrix, True


def _detect_header_row(rows: list[list[Any]]) -> tuple[int, list[str], dict[int, str]]:
    """Locate the primary header row in first 12 rows. Returns (header_idx, ordered_headers, col_idx_to_name)."""
    if not rows:
        return 0, [], {}
    best_idx = 0
    best_score = -1
    best_cols: dict[int, str] = {}

    for r_idx in range(min(12, len(rows))):
        row = rows[r_idx]
        cols: dict[int, str] = {}
        for c_idx, cell in enumerate(row):
            val = re.sub(r"\s+", " ", str(cell or "")).strip()
            if val and not val.startswith("="):
                cols[c_idx] = val
        if not cols:
            continue
        score = len(cols)
        # Prefer rows with short label-like headers or common table header keywords
        if any(any(k in h for k in ("姓名", "部门", "序号", "日期", "手机", "电话", "工号", "单位", "金额")) for h in cols.values()):
            score += 4
        if score > best_score:
            best_score = score
            best_idx = r_idx
            best_cols = cols

    seen: set[str] = set()
    ordered: list[str] = []
    for c_idx in sorted(best_cols):
        name = best_cols[c_idx]
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return best_idx, ordered, best_cols


_HEADER_TRANS = str.maketrans({
    "（": "(",
    "）": ")",
    "【": "[",
    "】": "]",
    "：": ":",
    "／": "/",
    "－": "-",
    "—": "-",
    "　": "",
})


def _norm_header_token(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "").translate(_HEADER_TRANS))


def _strip_punct_token(text: str) -> str:
    norm = _norm_header_token(text)
    return re.sub(r"[()\[\]:：/\\\-_、,，.。]+", "", norm)


def _parse_col_placeholder(field_name: str) -> int | None:
    clean = _norm_header_token(field_name)
    m = re.match(r"^(?:第)?([A-Za-z]{1,2})列$", clean)
    if not m:
        m = re.match(r"^列([A-Za-z]{1,2})$", clean)
    if not m:
        return None
    col_letters = m.group(1).upper()
    if len(col_letters) == 2 and col_letters > "CH":
        return None
    return _col_ref_to_idx(col_letters)


def _extract_field_value(
    rows_matrix: list[list[Any]],
    header_idx: int,
    col_map: dict[int, str],
    field_name: str,
    field_regex: str = "",
) -> str:
    """Extract dominant non-empty token for `{field_name}` (column header or `{Q列}` letter) from table rows."""
    if not rows_matrix:
        return ""
    clean_field = _norm_header_token(field_name or "")
    stripped_field = _strip_punct_token(clean_field)
    target_col: int | None = _parse_col_placeholder(clean_field)
    is_col_ref = target_col is not None

    compiled_re: re.Pattern[str] | None = None
    if (field_regex or "").strip():
        try:
            compiled_re = re.compile(field_regex.strip())
        except re.error:
            compiled_re = None

    # Build enriched header map combining upper grouped header row if present (e.g. row1="邀请人", row2="部门")
    enriched_headers: dict[int, str] = {}
    prev_group = ""
    prev_row = rows_matrix[header_idx - 1] if header_idx > 0 and header_idx - 1 < len(rows_matrix) else []
    for c_idx, h_name in col_map.items():
        if prev_row and c_idx < len(prev_row):
            pv = re.sub(r"\s+", "", str(prev_row[c_idx] or ""))
            if pv and len(pv) <= 12:
                prev_group = pv
        enriched_headers[c_idx] = f"{prev_group}{h_name}" if prev_group and prev_group not in h_name else h_name

    # 1. Try matching header name via exact, punctuation-insensitive, root tokens, or regex
    if target_col is None and clean_field == "部门":
        for c_idx, h_name in col_map.items():
            h_norm = _norm_header_token(h_name)
            if h_norm in EXACT_DEPT_HEADERS:
                target_col = c_idx
                break
        if target_col is None:
            for c_idx, h_name in col_map.items():
                h_norm = _norm_header_token(h_name)
                if "部门" in h_norm and "汇总" not in h_norm:
                    target_col = c_idx
                    break
    if target_col is None and clean_field:
        for c_idx, h_name in col_map.items():
            if _norm_header_token(h_name) == clean_field:
                target_col = c_idx
                break
    if target_col is None and stripped_field:
        for src_map in (col_map, enriched_headers):
            for c_idx, h_name in src_map.items():
                if _strip_punct_token(h_name) == stripped_field:
                    target_col = c_idx
                    break
            if target_col is not None:
                break
    if target_col is None and clean_field:
        for src_map in (col_map, enriched_headers):
            for c_idx, h_name in src_map.items():
                if clean_field in _norm_header_token(h_name) or (
                    stripped_field and stripped_field in _strip_punct_token(h_name)
                ):
                    target_col = c_idx
                    break
            if target_col is not None:
                break
    if target_col is None and clean_field:
        parts = [p for p in re.split(r"[()\[\]:：/\\\-_、,，]+", clean_field) if p]
        if len(parts) >= 2:
            for src_map in (col_map, enriched_headers):
                for c_idx, h_name in src_map.items():
                    h_stripped = _strip_punct_token(h_name)
                    if all(part in h_stripped for part in parts):
                        target_col = c_idx
                        break
                if target_col is not None:
                    break
    if target_col is None and compiled_re is not None:
        for c_idx, h_name in col_map.items():
            if compiled_re.search(h_name):
                target_col = c_idx
                break
    if target_col is None and "部门" in clean_field:
        for c_idx, h_name in col_map.items():
            h_norm = _norm_header_token(h_name)
            if "部门" in h_norm and "汇总" not in h_norm:
                target_col = c_idx
                break

    if target_col is None:
        return ""

    header_cell_norm = _norm_header_token(col_map.get(target_col, ""))
    counter: Counter[str] = Counter()
    start_row = min(len(rows_matrix), header_idx + 1)
    if is_col_ref and start_row >= len(rows_matrix):
        start_row = 0
    for r_idx in range(start_row, len(rows_matrix)):
        row = rows_matrix[r_idx]
        if target_col >= len(row):
            continue
        raw_val = str(row[target_col] or "").strip()
        if not raw_val or raw_val in {"无", "否", "是", "-", "/", "合计", "总计"}:
            continue
        if is_col_ref and header_cell_norm and _norm_header_token(raw_val) == header_cell_norm:
            continue
        token = raw_val
        if compiled_re is not None and not compiled_re.search(col_map.get(target_col, "")):
            m = compiled_re.search(raw_val)
            if m:
                token = m.group(1) if m.groups() else m.group(0)
        clean_tok = _sanitize_token(token)
        if clean_tok:
            counter[clean_tok] += 1

    return counter.most_common(1)[0][0] if counter else ""


def _read_file_headers(file_path: str) -> list[str]:
    """Read header column names from an existing spreadsheet on disk for anti-mismatch verification."""
    p = Path(str(file_path or "").strip())
    if not p.exists() or not p.is_file() or p.suffix.lower() not in SPREADSHEET_EXTS:
        return []
    try:
        raw_bytes = p.read_bytes()
        rows_matrix, ok = _read_rows_matrix(raw_bytes, p.name, max_rows=12)
        if not ok or not rows_matrix:
            return []
        _, headers, _ = _detect_header_row(rows_matrix)
        return headers
    except Exception:
        return []


def inspect_spreadsheet_details(raw_bytes: bytes, orig_filename: str) -> dict[str, Any]:
    """Return full structural probe: dept, row_count, is_spreadsheet, headers, header_idx, col_map, rows_matrix."""
    rows_matrix, is_sheet = _read_rows_matrix(raw_bytes, orig_filename, max_rows=2000)
    if not is_sheet:
        return {
            "dept": "",
            "row_count": 0,
            "is_spreadsheet": False,
            "headers": [],
            "header_idx": 0,
            "col_map": {},
            "rows_matrix": [],
        }
    dept, row_count = _scan_rows_for_dept(rows_matrix)
    if not dept:
        dept = _extract_dept_from_filename(orig_filename)
    header_idx, headers, col_map = _detect_header_row(rows_matrix)
    return {
        "dept": dept,
        "row_count": row_count,
        "is_spreadsheet": True,
        "headers": headers,
        "header_idx": header_idx,
        "col_map": col_map,
        "rows_matrix": rows_matrix,
    }


def render_rename_template(
    template: str,
    *,
    field_values: dict[str, str],
    orig_name: str,
    project_title: str = "",
    dt: datetime | None = None,
) -> tuple[str, list[str]]:
    """Render rename pattern like `红薯节2026-{部门}{时间}` into clean file stem and missing fields list."""
    now_dt = dt or _now()
    tpl = (template or "").strip() or "{部门}{时间}"
    orig_stem = _sanitize_token(Path(orig_name or "").stem) or "表格"
    proj_tok = _sanitize_token(project_title)
    builtins = {
        "时间": _stamp_10(now_dt),
        "日期": now_dt.strftime("%y%m%d"),
        "原名": orig_stem,
        "项目": proj_tok or "项目",
    }
    missing: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        if not key:
            return ""
        if key in builtins:
            return builtins[key]
        val = _sanitize_token(str(field_values.get(key) or ""))
        if not val:
            if key not in missing:
                missing.append(key)
            return ""
        return val

    rendered = re.sub(r"\{([^{}]+)\}", _replace, tpl)
    clean_stem = _sanitize_token(rendered)
    return clean_stem or orig_stem, missing


def inspect_spreadsheet_bytes(raw_bytes: bytes, orig_filename: str) -> tuple[str, int, bool]:
    """Return (department, row_count, is_spreadsheet)."""
    details = inspect_spreadsheet_details(raw_bytes, orig_filename)
    return str(details["dept"]), int(details["row_count"]), bool(details["is_spreadsheet"])


def _detect_master_file(workspace_dir: str) -> str:
    if not workspace_dir:
        return ""
    p = Path(workspace_dir)
    if not p.exists() or not p.is_dir():
        return ""
    candidates: list[Path] = []
    for item in p.iterdir():
        if not item.is_file():
            continue
        if item.name.startswith("~$") or item.name.startswith("."):
            continue
        if item.suffix.lower() in SPREADSHEET_EXTS and "汇总" in item.stem:
            candidates.append(item)
    if not candidates:
        return ""
    candidates.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return str(candidates[0])


# ----------------------------------------------------------------------
# YAML Frontmatter & Playbook Serialization
# ----------------------------------------------------------------------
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


INTERNAL_DISTILL_INSTRUCTION = (
    "请回顾我们当前会话已经完成并验证通过的全部工作，直接将这套成熟做法提炼并沉淀进「zywoo工作节点」经验池："
    "\n1. 梳理复用底稿/输出目录与红线保护（严禁破坏的公式、表结构或格式细节）；"
    "\n2. 梳理下次所需输入、3~5 步标准执行动作、核对勾稽标准以及 3~6 个触发关键词；"
    "\n3. 直接调用 MCP 工具 `save_playbook` 保存经验文件，并用几句话向我简明汇报已保存的经验名称与关键约束。"
)


def _infer_conflict_action_tag(choice: str, desc: str = "") -> str:
    """Infer standardized short conflict tag from user choice or description."""
    c = (choice or "").strip()
    if not c:
        return ""
    for kws, tag in (
        (("核减", "退出", "删除", "移除"), "核减"),
        (("覆盖", "改用新表", "更新"), "覆盖"),
        (("残缺", "草稿", "空行"), "残缺跳过"),
        (("重复", "暂不录入", "跳过"), "重复跳过"),
        (("保留", "维持", "保持"), "保留"),
    ):
        if any(k in c for k in kws):
            return tag
    d = (desc or "").strip()
    if d:
        if any(k in d for k in ("残缺", "草稿", "空行")):
            return "残缺跳过"
        if any(k in d for k in ("重复", "已存在", "完全一致")):
            return "重复跳过"
    return ""


def _infer_affected_count(desc: str, target_name: str = "") -> int:
    """Infer affected person/row count from conflict description or target name."""
    txt = f"{target_name or ''} {desc or ''}".strip()
    if not txt:
        return 1
    m_total = re.search(r"共\s*(\d{1,3})\s*[人条]", txt)
    if m_total:
        val = int(m_total.group(1))
        if 1 <= val <= 999:
            return val
    cleaned = re.sub(r"第\s*\d+\s*行", "", txt)
    cleaned = re.sub(r"[（(]\s*\d+\s*行\s*[)）]", "", cleaned)
    m_people = re.search(r"(\d{1,3})\s*[人条]", cleaned)
    if m_people:
        val = int(m_people.group(1))
        if 1 <= val <= 999:
            return val
    return 1


class WorkdeskStorage:
    """Thread-safe storage engine for zywoo工作节点."""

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
        self._ensure_initialized()

    def _ensure_initialized(self) -> None:
        with self._lock:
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
        with self._lock:
            settings = self._load_settings()
            settings["engine_mode"] = "agy"
            self._save_settings(settings)
            return "agy"

    # ------------------------------------------------------------------
    # Prompt Optimizer (OpenAI-Compatible HTTP via stdlib urllib)
    # ------------------------------------------------------------------
    @staticmethod
    def _mask_api_key(key: str) -> str:
        k = (key or "").strip()
        if not k:
            return ""
        if len(k) <= 8:
            return "*" * len(k)
        return f"{k[:4]}{'*' * min(12, len(k) - 8)}{k[-4:]}"

    @staticmethod
    def _resolve_chat_endpoint(base_url: str) -> str:
        raw = (base_url or "").strip().rstrip("/")
        if not raw:
            raise ValueError("请先填写 API Base URL")
        if raw.endswith("/chat/completions"):
            return raw
        if raw.endswith("/v1") or re.search(r"/v\d+$", raw):
            return f"{raw}/chat/completions"
        return f"{raw}/v1/chat/completions"

    def get_prompt_optimizer_public_config(self) -> dict[str, Any]:
        with self._lock:
            cfg = self._load_settings().get("prompt_optimizer") or {}
            if not isinstance(cfg, dict):
                cfg = {}
            api_key = str(cfg.get("api_key") or "").strip()
            return {
                "base_url": str(cfg.get("base_url") or "").strip(),
                "model": str(cfg.get("model") or "gpt-4o-mini").strip(),
                "has_api_key": bool(api_key),
                "masked_api_key": self._mask_api_key(api_key),
                "system_prompt": str(cfg.get("system_prompt") or "").strip(),
                "default_system_prompt": DEFAULT_OPTIMIZER_SYSTEM_PROMPT,
            }

    def save_prompt_optimizer_config(
        self,
        *,
        base_url: str,
        api_key: str = "",
        model: str = "",
        clear_api_key: bool = False,
        system_prompt: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            settings = self._load_settings()
            old_cfg = settings.get("prompt_optimizer") or {}
            if not isinstance(old_cfg, dict):
                old_cfg = {}
            clean_key = (api_key or "").strip()
            if clear_api_key:
                final_key = ""
            elif clean_key and clean_key != "__KEEP__":
                final_key = clean_key
            else:
                final_key = str(old_cfg.get("api_key") or "").strip()
            if system_prompt is None:
                final_sys = str(old_cfg.get("system_prompt") or "").strip()
            else:
                cand_sys = system_prompt.strip()
                final_sys = "" if cand_sys == DEFAULT_OPTIMIZER_SYSTEM_PROMPT.strip() else cand_sys
            settings["prompt_optimizer"] = {
                "base_url": (base_url or "").strip(),
                "api_key": final_key,
                "model": (model or "").strip() or "gpt-4o-mini",
                "system_prompt": final_sys,
            }
            self._save_settings(settings)
            return self.get_prompt_optimizer_public_config()

    def _call_chat_completions(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        messages: list[dict[str, str]],
        max_tokens: int = 512,
        temperature: float = 0.2,
        timeout: int = 20,
    ) -> tuple[str, int]:
        endpoint = self._resolve_chat_endpoint(base_url)
        if not api_key:
            raise ValueError("请先填写 API Key")
        payload = {
            "model": (model or "gpt-4o-mini").strip(),
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"HTTP {exc.code}: {err_body or exc.reason}") from exc
        except Exception as exc:
            raise RuntimeError(f"连接失败: {exc}") from exc
        latency_ms = int((time.monotonic() - t0) * 1000)
        data = json.loads(body)
        choices = data.get("choices") or []
        content = ""
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            content = str(msg.get("content") or "").strip()
        if not content:
            raise RuntimeError("接口未返回有效文本内容")
        return content, latency_ms

    def test_prompt_optimizer_connection(
        self,
        *,
        base_url: str = "",
        api_key: str = "",
        model: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            saved = self._load_settings().get("prompt_optimizer") or {}
            if not isinstance(saved, dict):
                saved = {}
            eff_url = (base_url or "").strip() or str(saved.get("base_url") or "").strip()
            eff_model = (model or "").strip() or str(saved.get("model") or "gpt-4o-mini").strip()
            raw_key = (api_key or "").strip()
            eff_key = raw_key if (raw_key and raw_key != "__KEEP__") else str(saved.get("api_key") or "").strip()
        try:
            reply, latency_ms = self._call_chat_completions(
                base_url=eff_url,
                api_key=eff_key,
                model=eff_model,
                messages=[{"role": "user", "content": "只回复 OK"}],
                max_tokens=12,
                temperature=0.0,
                timeout=15,
            )
            return {
                "ok": True,
                "latency_ms": latency_ms,
                "model": eff_model,
                "reply": reply[:60],
                "error": "",
            }
        except Exception as exc:
            return {
                "ok": False,
                "latency_ms": 0,
                "model": eff_model,
                "reply": "",
                "error": str(exc),
            }

    def optimize_prompt(self, text: str, context_hint: str = "") -> dict[str, Any]:
        raw = (text or "").strip()
        if not raw:
            raise ValueError("请先输入需要优化的口语需求")
        with self._lock:
            saved = self._load_settings().get("prompt_optimizer") or {}
            if not isinstance(saved, dict):
                saved = {}
            eff_url = str(saved.get("base_url") or "").strip()
            eff_key = str(saved.get("api_key") or "").strip()
            eff_model = str(saved.get("model") or "gpt-4o-mini").strip()
            custom_sys = str(saved.get("system_prompt") or "").strip()
        if not eff_url or not eff_key:
            raise RuntimeError("UNCONFIGURED_OPTIMIZER")

        sys_prompt = custom_sys or DEFAULT_OPTIMIZER_SYSTEM_PROMPT
        user_msg = raw if not context_hint.strip() else f"上下文参考：{context_hint.strip()}\n\n用户原话：{raw}"
        optimized, latency_ms = self._call_chat_completions(
            base_url=eff_url,
            api_key=eff_key,
            model=eff_model,
            messages=[
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_msg},
            ],
            max_tokens=480,
            temperature=0.2,
            timeout=45,
        )
        return {"original": raw, "optimized": optimized, "latency_ms": latency_ms}

    # ------------------------------------------------------------------
    # Short Prompt Templates (data/templates.json)
    # ------------------------------------------------------------------
    def list_templates(self) -> list[dict[str, str]]:
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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

    @staticmethod
    def classify_task_mode(task: dict[str, Any]) -> str:
        """Auto-route tasks: dedicated (project/workspace/playbook/tables/forced) | quick | personal."""
        if (
            (task.get("playbook_id") or "").strip()
            or (task.get("workspace_dir") or "").strip()
            or bool(task.get("linked_tables"))
            or bool(task.get("force_dedicated"))
        ):
            return "dedicated"
        if (
            bool(task.get("force_quick"))
            or bool((task.get("linked_todo_id") or "").strip())
            or any(n.get("kind") == "file" for n in task.get("timeline") or [])
        ):
            return "quick"
        return "personal"

    @staticmethod
    def _should_rename_by_dept(task: dict[str, Any]) -> bool:
        """Respect explicit project switch auto_rename_enabled (with legacy fallback)."""
        if "auto_rename_enabled" in task:
            return bool(task.get("auto_rename_enabled"))
        return bool((task.get("workspace_dir") or "").strip()) and not bool(
            (task.get("playbook_id") or "").strip()
        )

    def _target_subtable_dir(self, task: dict[str, Any]) -> Path:
        ws_dir = (task.get("workspace_dir") or "").strip()
        if ws_dir:
            if self.classify_task_mode(task) == "dedicated" or self._should_rename_by_dept(task):
                return Path(ws_dir) / "已收分表"
            return Path(ws_dir) / "附件"
        if self._should_rename_by_dept(task):
            return self.inbox_dir / task["id"] / "已收分表"
        return self.inbox_dir / task["id"] / "附件"

    def _compute_ingested_file_plan(
        self,
        task: dict[str, Any] | None,
        raw_bytes: bytes,
        orig_clean: str,
        now_dt: datetime,
    ) -> dict[str, Any]:
        """Analyze spreadsheet, verify anti-mismatch header similarity against master tables, and compute final stem."""
        ext = Path(orig_clean).suffix or ".bin"
        stamp = _stamp_10(now_dt)
        details = inspect_spreadsheet_details(raw_bytes, orig_clean)
        dept = str(details["dept"] or "")
        row_count = int(details["row_count"] or 0)
        is_sheet = bool(details["is_spreadsheet"])
        headers: list[str] = list(details["headers"] or [])
        rows_matrix: list[list[Any]] = list(details["rows_matrix"] or [])
        header_idx = int(details["header_idx"] or 0)
        col_map: dict[int, str] = dict(details["col_map"] or {})
        rename_enabled = self._should_rename_by_dept(task) if task is not None else False
        orig_stem = Path(orig_clean).stem or f"附件_{stamp}"

        result = {
            "stem": orig_stem,
            "ext": ext,
            "stamp": stamp,
            "dept": dept,
            "row_count": row_count,
            "is_sheet": is_sheet,
            "headers": headers[:8],
            "needs_dept": False,
            "rename_skipped_reason": "",
        }
        if not (rename_enabled and is_sheet):
            return result

        # 1. Anti-mismatch check against master table headers (prevent wrongly renaming unrelated tables)
        if task is not None:
            master_paths = [
                str(t.get("path") or "").strip()
                for t in (task.get("linked_tables") or [])
                if t.get("role") == "master" and str(t.get("path") or "").strip()
            ]
            if not master_paths and (task.get("master_file") or "").strip():
                master_paths = [str(task["master_file"]).strip()]
            new_norm = {re.sub(r"\s+", "", h) for h in headers if h and re.sub(r"\s+", "", h) not in {"序号", "备注"}}
            compared_any = False
            matched_any = False
            for mp in master_paths:
                m_headers = _read_file_headers(mp)
                m_norm = {re.sub(r"\s+", "", h) for h in m_headers if h and re.sub(r"\s+", "", h) not in {"序号", "备注"}}
                if len(m_norm) >= 2 and len(new_norm) >= 2:
                    compared_any = True
                    if len(m_norm & new_norm) >= 2:
                        matched_any = True
                        break
            if compared_any and not matched_any:
                result["rename_skipped_reason"] = "表头与主表不匹配，已保留原名"
                return result

        # 2. Extract placeholders defined in project rename_template
        tpl = (task.get("rename_template") if task else None) or "{部门}{时间}"
        regex_str = (task.get("rename_field_regex") if task else None) or ""
        proj_title = str(task.get("title") or "") if task else ""
        placeholders = [
            m.strip()
            for m in re.findall(r"\{([^{}]+)\}", tpl)
            if m.strip() and m.strip() not in {"时间", "日期", "原名", "项目"}
        ]
        field_values: dict[str, str] = {}
        for ph in placeholders:
            if ph == "部门" and not regex_str:
                val = dept or _extract_dept_from_filename(orig_clean)
            else:
                val = _extract_field_value(rows_matrix, header_idx, col_map, ph, regex_str)
                if not val and ph == "部门":
                    val = dept or _extract_dept_from_filename(orig_clean)
            if val:
                field_values[ph] = val
        if "部门" in field_values and not dept:
            result["dept"] = field_values["部门"]
        elif not result["dept"]:
            for ph, val in field_values.items():
                if val and ("部门" in ph or _parse_col_placeholder(ph) is not None):
                    result["dept"] = val
                    break

        rendered_stem, missing = render_rename_template(
            tpl,
            field_values=field_values,
            orig_name=orig_clean,
            project_title=proj_title,
            dt=now_dt,
        )
        if missing:
            if missing == ["部门"]:
                result["stem"] = f"待补部门_{stamp}"
                result["needs_dept"] = True
            else:
                result["stem"] = orig_stem
                result["rename_skipped_reason"] = f"未提取到字段 {', '.join(missing)}，已保留原名"
            return result

        result["stem"] = rendered_stem
        return result

    def _stage_raw_bytes(
        self,
        *,
        filename: str,
        raw_bytes: bytes,
        task_id: str = "",
        rename_by_dept: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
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
        with self._lock:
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
        if plan["rename_skipped_reason"]:
            self._append_run_log(task, f"{orig_name}：{plan['rename_skipped_reason']}", level="warn")
        return self._normalize_node({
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
        with self._lock:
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

    def rename_node_department(self, task_id: str, node_id: str, dept: str) -> dict[str, Any]:
        """Fill missing department on a file node and rename the actual file on disk using project template."""
        with self._lock:
            clean_dept = _sanitize_token(dept)
            if not clean_dept:
                raise ValueError("部门名称不能为空")
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            node = next((n for n in target["timeline"] if n["id"] == node_id and n["kind"] == "file"), None)
            if node is None:
                raise KeyError(f"File node not found: {node_id}")

            old_path = Path(node["path"])
            ext = old_path.suffix or ".xlsx"
            stamp = str(node.get("stamp") or _stamp_10())
            tpl = (target.get("rename_template") or "{部门}{时间}").strip()
            try:
                dt = datetime.fromisoformat(str(node.get("created_at") or _now_iso()))
            except ValueError:
                dt = _now()
            if "{部门}" in tpl:
                new_stem, _ = render_rename_template(
                    tpl,
                    field_values={"部门": clean_dept},
                    orig_name=str(node.get("orig_name") or old_path.name),
                    project_title=str(target.get("title") or ""),
                    dt=dt,
                )
            else:
                new_stem = f"{clean_dept}{stamp}"
            parent_dir = old_path.parent if old_path.exists() else self._target_subtable_dir(target)
            new_path = _unique_path(parent_dir, new_stem, ext)
            if old_path.exists():
                os.replace(old_path, new_path)

            node["dept"] = clean_dept
            node["needs_dept"] = False
            node["rename_skipped_reason"] = ""
            node["path"] = str(new_path)
            node["name"] = new_path.name
            target["updated_at"] = _now_iso()
            self._save_tasks(tasks)
            return target

    # ------------------------------------------------------------------
    # Dedicated Session Doorbell & Trigger Engine
    # ------------------------------------------------------------------
    def doorbell_launch_command(self, task_id: str) -> str:
        return f'& "{sys.executable}" -u "{self.doorbell_script}" --task-id "{task_id}" --data-dir "{self.data_dir}"'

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
        with self._lock:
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
                "count": count,
                "max": int(st.get("max_tasks_per_session") or QUICK_RUNNER_MAX_TASKS_PER_SESSION),
                "rotated_count": int(st.get("rotated_count") or 0),
                "conversation_id": active_cid,
            }

    # ------------------------------------------------------------------
    # Tasks & Timeline Operations
    # ------------------------------------------------------------------
    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            tasks = self._load_tasks()
            enriched: list[dict[str, Any]] = []
            for t in tasks:
                item = dict(t)
                db = self.get_doorbell_status(t["id"])
                item["task_mode"] = self.classify_task_mode(t)
                item["doorbell_online"] = db["online"]
                item["doorbell_label"] = db["label"] or t.get("session_label", "")
                item["doorbell_cmd"] = self.doorbell_launch_command(t["id"])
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
            }

    def list_tasks(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            tasks = self._load_tasks()
            if status and status in VALID_STATUSES:
                return [t for t in tasks if t["status"] == status]
            return tasks

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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
    ) -> dict[str, Any]:
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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
        with self._lock:
            tasks = self._load_tasks()
            remaining = [t for t in tasks if t["id"] != task_id]
            if len(remaining) == len(tasks):
                return False
            self._save_tasks(remaining)
            return True

    # ------------------------------------------------------------------
    # Personal Notes Reminders & AI Discussion Spawner
    # ------------------------------------------------------------------
    def get_due_reminders(self) -> list[dict[str, Any]]:
        now_key = _now().strftime("%Y-%m-%dT%H:%M")
        with self._lock:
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
        with self._lock:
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

    @staticmethod
    def _build_discussion_prompt(task: dict[str, Any]) -> str:
        itype = str(task.get("item_type") or "todo").lower()
        title = str(task.get("title") or "").strip()
        body = str(task.get("body") or "").strip()
        links = [str(u).strip() for u in (task.get("links") or []) if str(u).strip()]

        if itype == "idea":
            lead = "这是我之前记下的一个想法/思考点，想跟你一起探讨拆解一下（聊聊可行性、盲区和下一步思路）："
        elif itype == "link":
            lead = "这是我随手收藏的网页链接与备注，请帮我一起梳理/阅读分析里面的核心价值与要点，我们聊一聊："
        elif itype == "note":
            lead = "这是我随手记下的一段信息备忘，想请你结合内容帮我理顺思路或补充建议："
        else:
            lead = "这是我日常待办里记下的一件事，想先跟你讨论下怎么处理更妥当："

        lines = [lead, "", f"主题：{title}"]
        if body:
            lines.extend(["", f"详细记录：\n{body}"])
        if links:
            lines.append("")
            lines.append("相关链接：")
            for u in links:
                lines.append(f"- {u}")
        lines.extend(["", "请先简明扼要说说你的看法，或者问我 1~2 个关键澄清问题，我们一步步聊。"])
        return "\n".join(lines).strip()

    @staticmethod
    def _direct_create_conversation(
        *,
        addr: str,
        csrf: str,
        project_id: str,
        title: str,
        model: str,
        prompt: str,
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
                "tags": ["zywoo-note-chat"],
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
        with self._lock:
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
                        res_data = json.loads(res_path.read_text(encoding="utf-8"))
                        res_path.unlink(missing_ok=True)
                        ok = bool(res_data.get("ok"))
                        new_cid = str(res_data.get("conversation_id") or "").strip()
                        used_model = str(res_data.get("model") or target_model).strip()
                        err_msg = str(res_data.get("error") or "").strip()
                    except Exception as exc:
                        err_msg = str(exc)
                    break
                time.sleep(0.15)
            else:
                try:
                    req_path.unlink(missing_ok=True)
                except OSError:
                    pass
                err_msg = "门铃桥接等待超时，已为你复制开场白"
        else:
            err_msg = "当前工作台未获取到本地会话接口且快办门铃离线，已为你复制讨论开场白"

        if ok and new_cid:
            with self._lock:
                tasks = self._load_tasks()
                target = next((t for t in tasks if t["id"] == task_id), None)
                if target is not None:
                    sessions = list(target.get("chat_sessions") or [])
                    sessions.append({
                        "id": new_cid,
                        "title": conv_title,
                        "model": used_model,
                        "created_at": _now_iso(),
                    })
                    target["chat_sessions"] = sessions[-10:]
                    target["updated_at"] = _now_iso()
                    self._save_tasks(tasks)
            return {
                "ok": True,
                "conversation_id": new_cid,
                "title": conv_title,
                "model": used_model,
                "prompt": prompt,
            }

        return {
            "ok": False,
            "error": err_msg or "未能自动拉起新对话",
            "fallback_prompt": prompt,
        }

    def backup_master_file(self, task_id: str) -> str:
        """Create timestamped backups of all master tables before AI modifies them."""
        with self._lock:
            task = self.get_task(task_id)
            if not task:
                return ""
            master_paths: list[Path] = []
            seen: set[str] = set()
            for tbl in task.get("linked_tables") or []:
                if tbl.get("role") == "master" and tbl.get("path"):
                    p = Path(str(tbl["path"]))
                    norm = os.path.normcase(str(p))
                    if norm not in seen:
                        seen.add(norm)
                        master_paths.append(p)
            m_str = (task.get("master_file") or "").strip()
            if m_str:
                p = Path(m_str)
                norm = os.path.normcase(str(p))
                if norm not in seen:
                    seen.add(norm)
                    master_paths.append(p)

            backups: list[str] = []
            ts = _now().strftime("%Y%m%d_%H%M%S")
            for m_path in master_paths:
                if not m_path.exists() or not m_path.is_file():
                    continue
                ref_dir = m_path.parent / f".{m_path.stem}.ref"
                bak_dir = ref_dir if ref_dir.exists() else (m_path.parent / ".history")
                bak_dir.mkdir(parents=True, exist_ok=True)
                bak_path = _unique_path(bak_dir, f"backup_zywoo_{ts}", m_path.suffix)
                shutil.copy2(m_path, bak_path)
                backups.append(str(bak_path))
            if backups:
                tasks = self._load_tasks()
                t_ref = next((t for t in tasks if t["id"] == task_id), None)
                if t_ref is not None and not (t_ref.get("pending_backup_snapshot") or "").strip():
                    t_ref["pending_backup_snapshot"] = backups[0]
                    self._save_tasks(tasks)
            return backups[0] if backups else ""

    def _snapshot_output_artifact(self, artifact_path: str, version_num: int) -> str:
        """Persist an immutable per-version snapshot of the delivered output artifact."""
        raw = str(artifact_path or "").strip()
        if not raw:
            return ""
        m_path = Path(raw)
        if not m_path.exists() or not m_path.is_file():
            return ""
        ref_dir = m_path.parent / f".{m_path.stem}.ref"
        bak_dir = ref_dir if ref_dir.exists() else (m_path.parent / ".history")
        try:
            bak_dir.mkdir(parents=True, exist_ok=True)
            ts = _now().strftime("%Y%m%d_%H%M%S")
            snap_path = _unique_path(bak_dir, f"ver_v{version_num}_{ts}", m_path.suffix)
            shutil.copy2(m_path, snap_path)
            return str(snap_path)
        except OSError:
            return ""

    def scan_workspace_tables(self, workspace_dir: str) -> list[dict[str, Any]]:
        """Scan top-level spreadsheets inside a project directory so user can check & bind multiple tables."""
        ws = (workspace_dir or "").strip()
        if not ws:
            return []
        root = Path(ws)
        if not root.exists() or not root.is_dir():
            return []
        found: list[dict[str, Any]] = []
        for item in sorted(root.iterdir(), key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True):
            if not item.is_file():
                continue
            if item.name.startswith("~$") or item.name.startswith("."):
                continue
            if item.suffix.lower() not in SPREADSHEET_EXTS:
                continue
            st = item.stat()
            found.append({
                "path": str(item.resolve()),
                "name": item.name,
                "size_bytes": st.st_size,
                "mtime_label": datetime.fromtimestamp(st.st_mtime).astimezone().strftime("%m-%d %H:%M"),
            })
        return found

    def list_task_snapshots(self, task_id: str) -> list[dict[str, Any]]:
        """Scan real `.history/` and `.<stem>.ref/` backup snapshots for task master tables."""
        with self._lock:
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            target_tables: list[Path] = []
            seen_targets: set[str] = set()
            for tbl in task.get("linked_tables") or []:
                if tbl.get("path"):
                    p = Path(str(tbl["path"]))
                    norm = os.path.normcase(str(p))
                    if norm not in seen_targets:
                        seen_targets.add(norm)
                        target_tables.append(p)
            if (task.get("master_file") or "").strip():
                p = Path(str(task["master_file"]))
                norm = os.path.normcase(str(p))
                if norm not in seen_targets:
                    seen_targets.add(norm)
                    target_tables.append(p)

            snapshots: list[dict[str, Any]] = []
            seen_snaps: set[str] = set()
            for tgt in target_tables:
                if not tgt.parent.exists():
                    continue
                candidate_dirs: list[tuple[str, Path]] = [
                    ("ref", tgt.parent / f".{tgt.stem}.ref"),
                    ("history", tgt.parent / ".history"),
                ]
                for src_kind, sdir in candidate_dirs:
                    if not sdir.exists() or not sdir.is_dir():
                        continue
                    for f in sdir.iterdir():
                        if not f.is_file() or f.name.startswith("~$"):
                            continue
                        if f.suffix.lower() not in SPREADSHEET_EXTS:
                            continue
                        f_norm = os.path.normcase(str(f.resolve()))
                        if f_norm in seen_snaps:
                            continue
                        seen_snaps.add(f_norm)
                        st = f.stat()
                        dt = datetime.fromtimestamp(st.st_mtime).astimezone()
                        snapshots.append({
                            "id": f"snp_{uuid.uuid4().hex[:8]}",
                            "label": f.name,
                            "snapshot_path": str(f.resolve()),
                            "target_path": str(tgt),
                            "target_name": tgt.name,
                            "mtime": st.st_mtime,
                            "created_at": dt.isoformat(timespec="seconds"),
                            "time_label": dt.strftime("%m-%d %H:%M"),
                            "size_bytes": st.st_size,
                            "source": src_kind,
                        })
            snapshots.sort(key=lambda x: x["mtime"], reverse=True)
            return snapshots[:40]

    def rollback_task_snapshot(self, task_id: str, snapshot_path: str, target_path: str) -> dict[str, Any]:
        """Safely rollback a target table from a historical snapshot, backing up current version first."""
        snap = self.resolve_allowed_local_path(snapshot_path)
        if not snap.is_file():
            raise FileNotFoundError("快照文件不存在")
        with self._lock:
            tasks = self._load_tasks()
            target_task = next((t for t in tasks if t["id"] == task_id), None)
            if target_task is None:
                raise KeyError(f"Task not found: {task_id}")
            tgt_raw = (target_path or "").strip() or str(target_task.get("master_file") or "").strip()
            if not tgt_raw:
                raise ValueError("未指定需要恢复的目标表格路径")
            tgt = Path(tgt_raw).resolve()
            # Ensure target belongs to this task's registered tables or artifacts
            allowed_targets: set[str] = set()
            if target_task.get("master_file"):
                allowed_targets.add(os.path.normcase(str(Path(target_task["master_file"]).resolve())))
            for tbl in target_task.get("linked_tables") or []:
                if tbl.get("path"):
                    allowed_targets.add(os.path.normcase(str(Path(tbl["path"]).resolve())))
            for art in target_task.get("artifacts") or []:
                if art.get("path"):
                    allowed_targets.add(os.path.normcase(str(Path(art["path"]).resolve())))
            if os.path.normcase(str(tgt)) not in allowed_targets:
                raise PermissionError("仅允许回滚当前任务已绑定的主表或产出文件")

            safety_bak = ""
            if tgt.exists() and tgt.is_file():
                bak_dir = tgt.parent / ".history"
                bak_dir.mkdir(parents=True, exist_ok=True)
                ts = _now().strftime("%Y%m%d_%H%M%S")
                bak_file = _unique_path(bak_dir, f"backup_before_rollback_{ts}", tgt.suffix)
                shutil.copy2(tgt, bak_file)
                safety_bak = str(bak_file)

            tgt.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snap, tgt)
            self._append_run_log(
                target_task,
                f"已将「{tgt.name}」回滚至快照 {snap.name}"
                + (f"（回滚前当前版本已自动备份至 {Path(safety_bak).name}）" if safety_bak else ""),
                level="info",
            )
            target_task["updated_at"] = _now_iso()
            self._save_tasks(tasks)
            return {
                "restored_path": str(tgt),
                "snapshot_used": str(snap),
                "safety_backup": safety_bak,
            }

    def build_quick_prompt(
        self,
        task_id: str,
        extra_resolution_note: str = "",
        attach_quick_doorbell: bool = True,
    ) -> str:
        """Ultra-clean prompt for one-off AI tasks routed to the fixed quick-runner session with strict context isolation."""
        with self._lock:
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")

            timeline = task.get("timeline") or []
            pending_nodes = [n for n in timeline if not n.get("merged")]
            merged_nodes = [n for n in timeline if n.get("merged")]
            artifacts = [
                a for a in (task.get("artifacts") or [])
                if str((a or {}).get("path") or "").strip()
            ]
            prior_summary = (task.get("ai_summary") or "").strip()
            is_refinement = bool(pending_nodes) and (
                bool(task.get("versions")) or bool(artifacts) or bool(prior_summary)
            )

            lines: list[str] = []
            if is_refinement:
                req_lines: list[str] = []
                seen_req: set[str] = set()
                new_files: list[tuple[str, str]] = []
                for n in pending_nodes:
                    if n.get("kind") == "file":
                        p_str = str(n.get("path") or "").strip()
                        note_str = str(n.get("note") or "").strip()
                        if p_str:
                            new_files.append((p_str, note_str))
                        if note_str:
                            cleaned = re.sub(r"^微调要求[:：]\s*", "", note_str).strip()
                            if cleaned and cleaned not in seen_req:
                                seen_req.add(cleaned)
                                req_lines.append(cleaned)
                    else:
                        txt = str(n.get("text") or "").strip()
                        cleaned = re.sub(r"^微调要求[:：]\s*", "", txt).strip()
                        if cleaned and cleaned not in seen_req:
                            seen_req.add(cleaned)
                            req_lines.append(cleaned)

                lines.extend([
                    "[独立微调任务 · 与本会话此前处理的其他问题无任何项目关联，请直接基于下方已有产物按本轮要求完成修改]",
                    "",
                ])
                req_joined = "\n".join(req_lines).strip()
                if req_joined:
                    lines.append(f"本轮修改要求：\n{req_joined}")
                elif extra_resolution_note:
                    lines.append(f"本轮修改要求：\n{extra_resolution_note.strip()}")
                else:
                    lines.append("本轮修改要求：请结合本轮附件或当前产物检查并完善输出。")

                if extra_resolution_note and req_joined:
                    lines.extend(["", f"补充说明：{extra_resolution_note}"])

                if artifacts:
                    lines.extend(["", "待修改文件（上一轮成品，请直接读取并在此基础上修改更新）："])
                    art_paths_norm: set[str] = set()
                    for art in artifacts:
                        ap = str(art.get("path") or "").strip()
                        art_paths_norm.add(os.path.normcase(ap))
                        lines.append(f"- `{ap}`")

                    new_paths_norm = {os.path.normcase(p) for p, _ in new_files}
                    ref_files: list[str] = []
                    seen_refs: set[str] = set()
                    for mn in merged_nodes:
                        if mn.get("kind") == "file":
                            rp = str(mn.get("path") or "").strip()
                            rp_norm = os.path.normcase(rp) if rp else ""
                            if rp and rp_norm not in art_paths_norm and rp_norm not in new_paths_norm and rp_norm not in seen_refs:
                                seen_refs.add(rp_norm)
                                ref_files.append(rp)
                    if ref_files:
                        lines.extend(["", "原始参考文件（如需回查原始素材可读取）："])
                        for rp in ref_files:
                            lines.append(f"- `{rp}`")
                elif prior_summary:
                    lines.extend([
                        "",
                        "上一轮结果内容（请直接在此基础上修改，无需重做无关部分）：",
                        prior_summary,
                    ])

                if new_files:
                    lines.extend(["", "本轮新增附件："])
                    for p_str, note_str in new_files:
                        cleaned_n = re.sub(r"^微调要求[:：]\s*", "", note_str).strip() if note_str else ""
                        suffix = f"（{cleaned_n}）" if (cleaned_n and cleaned_n not in req_joined) else ""
                        lines.append(f"- `{p_str}`{suffix}")

                if task.get("file_route") == "inplace":
                    lines.extend(["", "文件路线：原地处理（已勾选保留备份，可直接就地更新目标文件）"])
                elif artifacts or new_files:
                    out_dir = self.inbox_dir / task["id"] / "输出"
                    out_dir.mkdir(parents=True, exist_ok=True)
                    lines.extend(["", f"文件路线：如需另存新副本可写入 `{out_dir}`；若上轮成品本就是输出目录或桌面生成件，可直接更新或保存新版本。"])
            else:
                req_lines = []
                seen_req = set()
                file_items: list[tuple[str, str]] = []

                for n in timeline:
                    if n.get("kind") == "file":
                        p_str = str(n.get("path") or "").strip()
                        note_str = str(n.get("note") or "").strip()
                        if p_str:
                            file_items.append((p_str, note_str))
                        if note_str and note_str not in seen_req:
                            seen_req.add(note_str)
                            req_lines.append(note_str)
                    else:
                        txt = str(n.get("text") or "").strip()
                        if txt and txt not in seen_req:
                            seen_req.add(txt)
                            req_lines.append(txt)

                lines.extend([
                    "[独立一次性任务 · 与本会话此前处理的其他问题无任何项目关联，请忽略上文、仅按下方要求直接完成]",
                    "",
                ])
                title_str = (task.get("title") or "").strip()
                req_joined = "\n".join(req_lines).strip()
                first_orig_stem = ""
                for n in timeline:
                    if n.get("kind") == "file" and n.get("orig_name"):
                        first_orig_stem = Path(str(n["orig_name"])).stem
                        break

                if req_joined:
                    if (
                        title_str
                        and title_str not in req_joined
                        and not (first_orig_stem and title_str in first_orig_stem)
                    ):
                        lines.append(title_str)
                    lines.append(req_joined)
                elif title_str:
                    lines.append(title_str)

                if extra_resolution_note:
                    lines.extend(["", f"补充说明：{extra_resolution_note}"])

                if task.get("file_route") == "inplace":
                    lines.extend(["", "文件路线：原地处理（已勾选保留备份，可直接就地更新输入文件）"])
                elif file_items:
                    out_dir = self.inbox_dir / task["id"] / "输出"
                    out_dir.mkdir(parents=True, exist_ok=True)
                    lines.extend(["", f"文件路线：副本隔离（严禁破坏原文件，成品请输出到 `{out_dir}` 或桌面指定位置）"])

                if file_items:
                    lines.append("")
                    lines.append("文件：")
                    distinct_notes = {note for _, note in file_items if note}
                    show_per_file_note = len(distinct_notes) > 1 or (len(distinct_notes) == 1 and not req_joined)
                    for p_str, note_str in file_items:
                        suffix = f"（{note_str}）" if (show_per_file_note and note_str) else ""
                        lines.append(f"- `{p_str}`{suffix}")

            lines.extend([
                "",
                f"回写：完成后调用 `submit_task_for_review(task_id=\"{task['id']}\", summary=\"简明结果\", artifact_paths=[产出文件绝对路径])`。",
            ])
            if attach_quick_doorbell:
                cmd = self.doorbell_launch_command(QUICK_RUNNER_ID)
                lines.append(
                    f"续挂快办门铃（完成后原地后台运行，`WaitMsBeforeAsync=500`, `IsDaemon=true`，严禁设置 `NotificationTimeoutSeconds`，不新开会话）：`{cmd}`"
                )
            return "\n".join(lines).strip()

    def build_dispatch_prompt(
        self,
        task_id: str,
        extra_resolution_note: str = "",
        attach_doorbell_loop: bool = True,
    ) -> str:
        with self._lock:
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            if self.classify_task_mode(task) == "quick":
                return self.build_quick_prompt(
                    task_id,
                    extra_resolution_note=extra_resolution_note,
                    attach_quick_doorbell=attach_doorbell_loop,
                )
            bak_path = self.backup_master_file(task_id)
            pb = self.get_playbook(task["playbook_id"]) if task.get("playbook_id") else None

            pending_nodes = [n for n in task["timeline"] if not n.get("merged")]
            merged_nodes = [n for n in task["timeline"] if n.get("merged")]

            def fmt_node(n: dict[str, Any]) -> str:
                if n["kind"] == "file":
                    dept_tag = f"{n['dept']} | " if n.get("dept") else ""
                    cnt_tag = f"{n['row_count']}行 | " if n.get("row_count") else ""
                    note_tag = f" —— {n['note']}" if n.get("note") else ""
                    return f"- [{n['created_at']}] `{n['path']}` ({dept_tag}{cnt_tag}原名:{n.get('orig_name','')}){note_tag}"
                return f"- [{n['created_at']}] 补充说明：{n.get('text','')}"

            def fmt_merged_brief(n: dict[str, Any]) -> str:
                if n["kind"] == "file":
                    cnt = f"({n['row_count']}行)" if n.get("row_count") else ""
                    return f"- [{n['time_label']}] {n['name']}{cnt}"
                return f"- [{n['time_label']}] {n.get('text','')}"

            pending_text = "\n".join(fmt_node(n) for n in pending_nodes) or "- （无新增节点）"
            merged_text = "\n".join(fmt_merged_brief(n) for n in merged_nodes[-10:])

            if pb:
                lines = [
                    f"[任务类型：经验继承] {task['title']} (`task_id`: `{task['id']}`)",
                    f"关联经验：`{pb['name']}`（先调用 `get_playbook(\"{pb['id']}\")` 按既有规范执行）",
                ]
            else:
                lines = [
                    f"[任务类型：表单持续汇总] {task['title']} (`task_id`: `{task['id']}`)",
                ]

            if task.get("workspace_dir"):
                lines.append(f"工作目录：`{task['workspace_dir']}`")
            linked = task.get("linked_tables") or []
            masters = [t["path"] for t in linked if t.get("role") == "master" and t.get("path")]
            refs = [
                (t["path"], str(t.get("usage") or "").strip())
                for t in linked
                if t.get("role") == "reference" and t.get("path")
            ]
            if masters:
                if len(masters) == 1:
                    lines.append(f"唯一主表：`{masters[0]}`")
                else:
                    lines.append("关联主表（需维护更新）：")
                    for mp in masters:
                        lines.append(f"  - `{mp}`")
            elif task.get("master_file"):
                lines.append(f"唯一主表：`{task['master_file']}`")
            if refs:
                lines.append("关联参考表（只读底稿）：")
                for rp, r_usage in refs:
                    usage_part = f" —— 用途：{r_usage}" if r_usage else ""
                    lines.append(f"  - `{rp}`{usage_part}")
            if bak_path:
                lines.append(f"自动备份：`{bak_path}`")
            if extra_resolution_note:
                lines.extend(["", f"冲突确认决议：{extra_resolution_note}"])

            lines.extend(["", "本次新增：", pending_text])
            if merged_text:
                lines.extend(["", "已合并记录：", merged_text])

            lines.extend([
                "",
                f"回写：调用 `submit_task_for_review(task_id=\"{task['id']}\", summary=\"...\", stats_delta=\"+增/-减 · 共N人（纯信息修改填 ±0 · 共N人；若为延续解决上一轮冲突，请保留本轮合并净增减人数）\", artifact_paths=[...], conflicts=[...])`。",
                "异常/冲突规范：如有异议或需人工拍板，conflicts 每项建议填写 `desc`、`option_a`/`option_b` 及 `target_name`/`dept`/`meta`/`affected_count`，处理口径严格选用固定短词：`核减`（总表有但新表缺失确认删除）、`保留`、`覆盖`、`重复跳过`、`残缺跳过`。",
            ])
            if attach_doorbell_loop:
                cmd = self.doorbell_launch_command(task["id"])
                lines.extend([
                    f"续挂门铃（完成后原地运行，`WaitMsBeforeAsync=500`, `IsDaemon=true`，禁止设置 `NotificationTimeoutSeconds`）：`{cmd}`",
                ])
            return "\n".join(lines)

    def build_connect_doorbell_prompt(self, task_id: str, also_run: bool = False) -> str:
        with self._lock:
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            if self.classify_task_mode(task) == "quick":
                if also_run:
                    return self.build_quick_prompt(task_id, attach_quick_doorbell=True)
                return self.build_connect_quick_runner_prompt()
            if also_run:
                return self.build_dispatch_prompt(task_id, attach_doorbell_loop=True)
            cmd = self.doorbell_launch_command(task_id)
            lines = [
                f"请将当前会话绑定为「zywoo工作节点」任务【{task['title']}】(`{task_id}`) 的专属固定执行会话：",
                "",
                "请立即调用 `run_command` 在后台启动以下零 Token 本地门铃守护脚本（参数：`WaitMsBeforeAsync=500`, `IsDaemon=true`，禁止设置 `NotificationTimeoutSeconds`），并用一句话确认已在线待命后直接结束本回合：",
                f"`{cmd}`",
                "",
                "此后用户在全屏或任意界面点击汇总/执行时，门铃会自动唤醒本会话原地处理，无需重新读取全部背景。",
            ]
            return "\n".join(lines)

    def ring_doorbell(self, task_id: str, extra_resolution_note: str = "") -> dict[str, Any]:
        """Write trigger file to wake the dedicated session watching via doorbell.py."""
        with self._lock:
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
            trig_path = self.triggers_dir / f"{task_id}.json"
            _atomic_write_json(
                trig_path,
                {
                    "trigger_id": f"trg_{uuid.uuid4().hex[:8]}",
                    "task_id": task_id,
                    "created_at": _now_iso(),
                    "prompt": prompt,
                },
            )
            return self.mark_task_running(task_id)

    def build_connect_quick_runner_prompt(self) -> str:
        cmd = self.doorbell_launch_command(QUICK_RUNNER_ID)
        return "\n".join([
            "请将当前会话设为「zywoo工作节点」的【日常快办通用会话】（统一处理各类零散、一次性的随机问题，不绑定某一个固定项目，也不必反复新开会话）。",
            "",
            "【核心原则 · 严格上下文隔离】",
            "此后门铃每次唤醒发来的任务彼此之间可能毫无关联。每次收到新任务时，请完全忽略此前处理过的历史任务上下文，仅按当次消息里的原话与文件路径独立完成交付、回写工作节点，然后原地续挂同一门铃继续 0 Token 待命。",
            "",
            "请立即调用 `run_command` 在后台启动以下零 Token 通用快办门铃守护脚本（`WaitMsBeforeAsync=500`, `IsDaemon=true`，禁止设置 `NotificationTimeoutSeconds`），用一句话确认已就绪后直接结束本回合：",
            f"`{cmd}`",
        ])

    def ring_quick_runner(self, task_id: str) -> dict[str, Any]:
        """Dispatch a one-off task directly to the fixed quick-runner session, rotating cleanly every N unique cards."""
        with self._lock:
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            db = self.get_doorbell_status(QUICK_RUNNER_ID)
            if not db["online"]:
                raise RuntimeError("日常快办通用会话当前离线，请先在该会话点一次「接入快办会话」待命。")

            st = self._load_quick_runner_state()
            db_cid = str(db.get("conversation_id") or "").strip()
            st_cid = str(st.get("conversation_id") or "").strip()
            if db_cid and st_cid != db_cid:
                st["conversation_id"] = db_cid
                st["handled_task_ids"] = []

            handled = [str(x) for x in (st.get("handled_task_ids") or []) if x]
            max_tasks = max(1, int(st.get("max_tasks_per_session") or QUICK_RUNNER_MAX_TASKS_PER_SESSION))

            if task_id in handled:
                # Follow-up/refinement on an existing card in this shift -> keep in same conversation
                rotate_session = False
                if db_cid and not st_cid:
                    st["conversation_id"] = db_cid
                    self._save_quick_runner_state(st)
            elif len(handled) >= max_tasks:
                # Shift reached max unique cards -> hand off the new card cleanly to a fresh 0-token session
                rotate_session = True
            else:
                rotate_session = False
                handled.append(task_id)
                st["handled_task_ids"] = handled
                if db_cid:
                    st["conversation_id"] = db_cid
                self._save_quick_runner_state(st)

            quick_prompt = self.build_quick_prompt(task_id, attach_quick_doorbell=True)
            trig_path = self.triggers_dir / f"{QUICK_RUNNER_ID}.json"
            _atomic_write_json(
                trig_path,
                {
                    "trigger_id": f"trg_{uuid.uuid4().hex[:8]}",
                    "task_id": QUICK_RUNNER_ID,
                    "target_task_id": task_id,
                    "rotate_session": rotate_session,
                    "session_title": "AI一次性任务专用会话",
                    "max_tasks_per_session": max_tasks,
                    "created_at": _now_iso(),
                    "prompt": quick_prompt,
                },
            )
            return self.mark_task_running(task_id)

    def mark_task_running(
        self,
        task_id: str,
        conversation_id: str | None = None,
        session_label: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")
            now = _now_iso()
            target["status"] = "running"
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
        with self._lock:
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
            if status in VALID_STATUSES:
                target["status"] = status
                if status == "running":
                    if not target.get("running_started_at"):
                        target["running_started_at"] = now
                else:
                    target["running_started_at"] = None
            target["updated_at"] = now
            self._save_tasks(tasks)
            return target

    def cancel_task_running(self, task_id: str) -> dict[str, Any]:
        with self._lock:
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
            trig_path = self.triggers_dir / f"{task_id}.json"
            try:
                trig_path.unlink(missing_ok=True)
            except OSError:
                pass
            target["running_started_at"] = None
            if target["status"] == "running":
                target["status"] = "review" if (target.get("ai_summary") or target.get("conflicts")) else "todo"
            self._append_run_log(target, "已手动中止本次 AI 处理", level="warn")
            target["updated_at"] = _now_iso()
            self._save_tasks(tasks)
            return target

    def submit_task_for_review(
        self,
        task_id: str,
        summary: str,
        artifact_paths: list[str] | None = None,
        stats_delta: str = "",
        conflicts: list[dict[str, str]] | None = None,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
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
                if in_pos > 0 or in_neg > 0:
                    return inc
                # Incoming is ±0 (field-only conflict closure): keep initial round's net +/-
                pos_out, neg_out = ex_pos, ex_neg
                tot_out = in_tot if in_tot is not None else ex_tot
                if in_tot is not None and ex_tot is not None and in_tot != ex_tot:
                    diff = in_tot - ex_tot
                    if diff > 0:
                        pos_out += diff
                    else:
                        neg_out += -diff
                if tot_out is not None:
                    return f"+{pos_out}/-{neg_out} · 共{tot_out}人"
                return f"+{pos_out}/-{neg_out}"

            norm_conflicts: list[dict[str, Any]] = []
            for idx, c in enumerate(conflicts or []):
                if isinstance(c, dict) and c.get("desc"):
                    item_nc: dict[str, Any] = {
                        "id": str(c.get("id") or f"cf_{idx + 1}_{uuid.uuid4().hex[:4]}"),
                        "desc": str(c["desc"]).strip(),
                        "option_a": str(c.get("option_a") or "保留手改").strip(),
                        "option_b": str(c.get("option_b") or "改用新表").strip(),
                    }
                    for opt_k in ("action_tag", "target_name", "dept", "meta"):
                        if c.get(opt_k):
                            item_nc[opt_k] = str(c[opt_k]).strip()
                    if c.get("affected_count"):
                        try:
                            cnt_nc = int(c["affected_count"])
                            if cnt_nc > 0:
                                item_nc["affected_count"] = cnt_nc
                        except (TypeError, ValueError):
                            pass
                    norm_conflicts.append(item_nc)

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
                cur_ver = versions[-1]
                ver_num = int(cur_ver.get("version") or len(versions))
                final_delta = _merge_closing_delta(str(cur_ver.get("stats_delta") or ""), clean_delta)
                cur_ver["updated_at"] = now_iso
                cur_ver["summary"] = clean_summary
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
            target["running_started_at"] = None
            target["runner_pid"] = None
            if conversation_id:
                target["conversation_id"] = conversation_id
            target["updated_at"] = now_iso
            self._save_tasks(tasks)
            return target

    def resolve_conflicts(self, task_id: str, resolutions: list[dict[str, str]]) -> tuple[dict[str, Any], str]:
        """Record user choices for conflicts and generate a concise follow-up instruction."""
        with self._lock:
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")

            choice_map = {str(r.get("id") or ""): str(r.get("choice") or "") for r in resolutions}
            resolved_lines: list[str] = []
            remaining: list[dict[str, str]] = []
            now_iso = _now_iso()

            versions = target.get("versions") or []
            target_ver = next((v for v in reversed(versions) if v.get("status") == "pending_conflict"), None)
            if target_ver is None and versions:
                target_ver = versions[-1]

            for c in target.get("conflicts") or []:
                chosen = choice_map.get(c["id"], "").strip()
                if chosen:
                    resolved_lines.append(f"- 针对「{c['desc']}」→ 用户决定：【{chosen}】")
                    target["resolved_conflicts"].append({
                        "desc": c["desc"],
                        "choice": chosen,
                        "resolved_at": now_iso,
                    })
                    if target_ver is not None:
                        v_cfs = target_ver.setdefault("conflicts", [])
                        hit = next(
                            (vc for vc in v_cfs if (c.get("id") and vc.get("id") == c["id"]) or vc.get("desc") == c["desc"]),
                            None,
                        )
                        tag_val = _infer_conflict_action_tag(chosen, c["desc"])
                        cnt_val = _infer_affected_count(c["desc"], str(c.get("target_name") or ""))
                        if hit is not None:
                            hit["choice"] = chosen
                            hit["resolved_at"] = now_iso
                            if not str(hit.get("action_tag") or "").strip() and tag_val:
                                hit["action_tag"] = tag_val
                            if int(hit.get("affected_count") or 0) <= 0:
                                hit["affected_count"] = cnt_val
                        else:
                            new_vc: dict[str, Any] = {
                                "id": c.get("id", ""),
                                "desc": c["desc"],
                                "choice": chosen,
                                "resolved_at": now_iso,
                            }
                            if tag_val:
                                new_vc["action_tag"] = tag_val
                            if cnt_val > 0:
                                new_vc["affected_count"] = cnt_val
                            for opt_k in ("target_name", "dept", "meta"):
                                if c.get(opt_k):
                                    new_vc[opt_k] = c[opt_k]
                            v_cfs.append(new_vc)
                else:
                    remaining.append(c)

            target["conflicts"] = remaining
            target["updated_at"] = now_iso
            self._save_tasks(tasks)
            return target, "\n".join(resolved_lines)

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

        with self._lock:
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

    def build_gemini_prompt(
        self,
        task_id: str,
        extra_resolution_note: str = "",
        is_resume: bool = False,
    ) -> str:
        """Build clean, self-contained execution prompt for Gemini CLI across all 3 task modes."""
        with self._lock:
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")

            mode = self.classify_task_mode(task)
            pb = self.get_playbook(task["playbook_id"]) if task.get("playbook_id") else None
            out_dir = self.inbox_dir / task_id / "输出"
            out_dir.mkdir(parents=True, exist_ok=True)

            deliver_lines = [
                "",
                "【交付与回写规范（务必严格遵守）】",
                f"1. 如当前环境已挂载 `workdesk` MCP 工具，可直接调用 `submit_task_for_review(task_id=\"{task_id}\", summary=\"简明成果摘要\", stats_delta=\"+增/-减 · 共N人（纯信息修改写 ±0 · 共N人）\", artifact_paths=[\"最终产出文件绝对路径\"], conflicts=[])` 回写；",
                "2. 此外，请务必在最终回复末尾输出一行标准 JSON 结果块（供工作台自动采集成果）：",
                "WORKDESK_RESULT_JSON_START",
                '{"summary": "一句话简明成果说明", "stats_delta": "+增/-减 · 共N人", "artifact_paths": ["最终输出文件的绝对路径"], "conflicts": []}',
                "WORKDESK_RESULT_JSON_END",
                "注意：`artifact_paths` 只放真正交付给用户的主结果文件路径；若报出 `conflicts`（可选带 target_name/dept/meta/affected_count/action_tag），请严格统一使用以下固定短词口径：`核减`（总表有但新表缺失确认删除）、`保留`、`覆盖`、`重复跳过`、`残缺跳过`。",
            ]

            # Mode 1: AI one-off task (quick)
            if mode == "quick":
                req_lines: list[str] = []
                seen_req: set[str] = set()
                file_items: list[tuple[str, str]] = []
                for n in task.get("timeline") or []:
                    if n.get("kind") == "file":
                        p_str = str(n.get("path") or "").strip()
                        note_str = str(n.get("note") or "").strip()
                        if p_str:
                            file_items.append((p_str, note_str))
                        if note_str and note_str not in seen_req:
                            seen_req.add(note_str)
                            req_lines.append(note_str)
                    else:
                        txt = str(n.get("text") or "").strip()
                        if txt and txt not in seen_req:
                            seen_req.add(txt)
                            req_lines.append(txt)

                lines = [
                    "请独立完成以下文档/表格处理任务（严格遵循原表结构、样式与公式，写后回读校验确保无错误值）：",
                    "",
                    f"任务名称：{task['title']}",
                ]
                if req_lines:
                    lines.extend(["", "具体要求：", "\n".join(req_lines)])
                if extra_resolution_note:
                    lines.extend(["", f"补充说明：{extra_resolution_note}"])
                if file_items:
                    lines.extend(["", "输入文件（严禁直接覆盖原始输入文件，请将成品写入下方输出目录）："])
                    distinct_notes = {note for _, note in file_items if note}
                    show_note = len(distinct_notes) > 1 or (len(distinct_notes) == 1 and not req_lines)
                    for p_str, n_str in file_items:
                        suffix = f"（{n_str}）" if (show_note and n_str) else ""
                        lines.append(f"- `{p_str}`{suffix}")
                lines.extend(["", f"指定输出目录：`{out_dir}`"])
                lines.extend(deliver_lines)
                return "\n".join(lines).strip()

            # Mode 2 & 3: Dedicated tasks (session inheritance or playbook inheritance)
            bak_path = self.backup_master_file(task_id)
            linked = task.get("linked_tables") or []
            refs = [
                (t["path"], str(t.get("usage") or "").strip())
                for t in linked
                if t.get("role") == "reference" and t.get("path")
            ]
            pending_nodes = [n for n in task.get("timeline") or [] if not n.get("merged")]
            merged_nodes = [n for n in task.get("timeline") or [] if n.get("merged")]

            def _fmt_node(n: dict[str, Any]) -> str:
                if n.get("kind") == "file":
                    dept_tag = f"{n['dept']} | " if n.get("dept") else ""
                    cnt_tag = f"{n['row_count']}行 | " if n.get("row_count") else ""
                    note_tag = f" —— {n['note']}" if n.get("note") else ""
                    return f"- [{n.get('created_at', '')}] `{n.get('path', '')}` ({dept_tag}{cnt_tag}原名:{n.get('orig_name', '')}){note_tag}"
                return f"- [{n.get('created_at', '')}] 说明：{n.get('text', '')}"

            pending_text = "\n".join(_fmt_node(n) for n in pending_nodes) or "- （无新增未合并节点，请按用户最新要求核验或执行）"

            # Mode 3: Experience / Playbook inheritance
            if pb:
                ws_or_out = (task.get("workspace_dir") or "").strip() or str(out_dir)
                lines = [
                    f"[任务类型：经验继承 · {pb['name']}] {task['title']} (`task_id`: `{task_id}`)",
                    f"工作/输出目录：`{ws_or_out}`",
                ]
                if pb.get("template_path"):
                    lines.append(f"复用母版/参考路径：`{pb['template_path']}`")
                if task.get("master_file"):
                    lines.append(f"当前主表：`{task['master_file']}`")
                if refs:
                    lines.append("关联参考表（只读底稿）：")
                    for rp, r_usage in refs:
                        usage_part = f" —— 用途：{r_usage}" if r_usage else ""
                        lines.append(f"  - `{rp}`{usage_part}")
                if bak_path:
                    lines.append(f"自动备份：`{bak_path}`")
                lines.extend([
                    "",
                    "【红线保护（必须逐条严守）】",
                    pb.get("guardrail") or "严禁修改母版原件与既有公式结构。",
                    "",
                    "【标准操作步骤】",
                ])
                for idx, st_txt in enumerate(pb.get("steps") or [], start=1):
                    lines.append(f"{idx}. {st_txt}")
                lines.extend([
                    "",
                    "【核对与验收标准】",
                    pb.get("verify_spec") or "回读验证无公式报错并汇报核心汇总指标。",
                    "",
                    "【本次输入与增量节点】",
                    pending_text,
                ])
                if extra_resolution_note:
                    lines.extend(["", f"【冲突/补充决议】\n{extra_resolution_note}"])
                lines.extend(deliver_lines)
                return "\n".join(lines).strip()

            # Mode 2: Dedicated持续汇总 (会话继承)
            merged_brief = "\n".join(
                (
                    f"- [{n.get('time_label', '')}] {n.get('name', '')}"
                    if n.get("kind") == "file"
                    else f"- [{n.get('time_label', '')}] {n.get('text', '')}"
                )
                for n in merged_nodes[-10:]
            )

            if is_resume:
                lines = [
                    f"[延续前序会话 · 原位增量汇总] {task['title']} (`task_id`: `{task_id}`)",
                    "请直接延续我们之前的上下文与主表格式，按本次新增投递与时间轴从早到晚原位增量处理（严禁覆盖既有手改格与公式、同部门换版做差量对比不重复累加、手改冲突保留主表值并写入 conflicts）：",
                ]
            else:
                lines = [
                    f"[任务类型：表单持续汇总（会话继承）] {task['title']} (`task_id`: `{task_id}`)",
                    "",
                    "【核心红线】",
                    "1. 单主表原位增量保护：以磁盘最新主表为唯一基准（保留用户手工修改值、公式、样式），严禁推倒重做或生成多个带版本号总表；",
                    "2. 按时间轴严格差量合并：按投递时间戳从早到晚处理；同部门新分表须与主表既有记录做人员集合差量对比（新增/补全/核减存疑排查），严禁重复追加已有人员；较晚的文字说明优先级高于早期表格；",
                    "3. 手改冲突与核减异议：遇到新表与主表手改不一致或存疑删减时，先保留主表原值，并把异议写入 `conflicts`（包含 `desc`、`option_a`: \"保留手改\"、`option_b`: \"改用新表\"）。",
                ]

            if task.get("workspace_dir"):
                lines.append(f"工作目录：`{task['workspace_dir']}`")
            if task.get("master_file"):
                lines.append(f"唯一主表：`{task['master_file']}`")
            if refs:
                lines.append("关联参考表（只读底稿）：")
                for rp, r_usage in refs:
                    usage_part = f" —— 用途：{r_usage}" if r_usage else ""
                    lines.append(f"  - `{rp}`{usage_part}")
            if bak_path:
                lines.append(f"本次操作前自动备份：`{bak_path}`")
            if extra_resolution_note:
                lines.extend(["", f"【用户已确认的冲突决议（请按此改表落地）】\n{extra_resolution_note}"])
            lines.extend(["", "【本次新增待处理节点】", pending_text])
            if merged_brief and not is_resume:
                lines.extend(["", "【历史已合并记录（供差量对照）】", merged_brief])
            lines.extend(deliver_lines)
            return "\n".join(lines).strip()
