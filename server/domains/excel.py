"""Excel & spreadsheet domain utilities and mixin for zywoo工作节点."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Any
import uuid
import xml.etree.ElementTree as ET
import zipfile

SPREADSHEET_EXTS = {".xlsx", ".xlsm", ".xls"}

EXACT_DEPT_HEADERS = {"部门", "所属部门", "部局", "部门名称", "申报部门", "报名部门", "所在部门"}
GENERIC_FILENAME_WORDS = (
    "2026年度", "2026年", "2026", "红薯节", "报名汇总表", "报名表", "邀请名单", "名单", "统计表", "汇总表", "新", "修改版", "更新版"
)


def _now() -> datetime:
    return datetime.now().astimezone()

def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")

def _stamp_10(dt_iso: str = "") -> str:
    try:
        dt = datetime.fromisoformat(dt_iso) if dt_iso else datetime.now().astimezone()
        return dt.strftime("%y%m%d%H%M")
    except Exception:
        return datetime.now().astimezone().strftime("%y%m%d%H%M")

def _sanitize_token(text: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "", (text or "").strip())
    return cleaned[:24]

def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (name or "file").strip())
    cleaned = cleaned.strip(" ._")
    return cleaned or "file"

def _unique_path(directory: Path, stem: str, ext: str = "") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if ext:
        base_stem, suffix = stem, ext
        candidate = directory / f"{base_stem}{suffix}"
    else:
        base_stem, suffix = Path(stem).stem, Path(stem).suffix
        candidate = directory / stem
    if not candidate.exists():
        return candidate
    idx = 2
    while True:
        alt = directory / f"{base_stem}_{idx}{suffix}"
        if not alt.exists():
            return alt
        idx += 1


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


class ExcelDomainMixin:
    """Spreadsheet ingestion, department extraction, workspace scan & snapshot rollback."""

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

    def rename_node_department(self, task_id: str, node_id: str, dept: str) -> dict[str, Any]:
        """Fill missing department on a file node and rename the actual file on disk using project template."""
        with self._tasks_lock():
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

    def backup_master_file(self, task_id: str) -> str:
        """Create timestamped backups of all master tables before AI modifies them."""
        with self._tasks_lock():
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
                try:
                    cur_hash = hashlib.sha256(m_path.read_bytes()).hexdigest()
                    existing_baks = sorted(
                        bak_dir.glob(f"backup_zywoo_*{m_path.suffix}"),
                        key=lambda x: x.stat().st_mtime,
                        reverse=True,
                    )
                    if existing_baks and hashlib.sha256(existing_baks[0].read_bytes()).hexdigest() == cur_hash:
                        bak_path = existing_baks[0]
                    else:
                        bak_path = _unique_path(bak_dir, f"backup_zywoo_{ts}", m_path.suffix)
                        shutil.copy2(m_path, bak_path)
                    backups.append(str(bak_path))
                except OSError:
                    continue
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
        with self._tasks_lock():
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
        with self._tasks_lock():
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
            try:
                shutil.copy2(snap, tgt)
            except PermissionError:
                raise PermissionError(f"无法覆盖「{tgt.name}」，请先关闭正在占用该表格的 WPS / Excel 窗口。")
            restored_version: int | None = None
            undone_count = 0
            is_master_tgt = bool(target_task.get("master_file")) and (
                os.path.normcase(str(tgt)) == os.path.normcase(str(Path(target_task["master_file"]).resolve()))
            )
            if is_master_tgt:
                snap_norm = os.path.normcase(str(snap))
                versions = list(target_task.get("versions") or [])
                cut_idx: int | None = None
                for idx in range(len(versions) - 1, -1, -1):
                    v = versions[idx]
                    b_s = str(v.get("backup_snapshot") or "").strip()
                    o_s = str(v.get("output_snapshot") or "").strip()
                    if b_s and os.path.normcase(str(Path(b_s).resolve())) == snap_norm:
                        cut_idx = idx
                        break
                    if o_s and os.path.normcase(str(Path(o_s).resolve())) == snap_norm:
                        cut_idx = idx + 1
                        break

                rb_row_count: int | None = None
                try:
                    from domains.table_audit import read_sheet_table
                    _, rb_rows = read_sheet_table(tgt)
                    rb_row_count = len(rb_rows)
                except Exception:
                    rb_row_count = None

                if cut_idx is not None:
                    kept = versions[:cut_idx]
                    undone = versions[cut_idx:]
                    undone_count = len(undone)
                    # Re-open timeline nodes belonging to undone versions so user inputs return to "待汇总"
                    undone_node_ids: set[str] = set()
                    for uv in undone:
                        for nid in uv.get("timeline_node_ids") or []:
                            if nid:
                                undone_node_ids.add(str(nid))
                    if undone_node_ids:
                        for node in target_task.get("timeline") or []:
                            if str(node.get("id") or "") in undone_node_ids:
                                node["merged"] = False

                    target_task["versions"] = kept
                    if kept:
                        prev_v = kept[-1]
                        restored_version = int(prev_v.get("version") or len(kept))
                        target_task["ai_summary"] = str(prev_v.get("summary") or "")
                        target_task["stats_delta"] = str(prev_v.get("stats_delta") or (f"共{rb_row_count}人" if rb_row_count is not None else ""))
                        target_task["artifacts"] = list(prev_v.get("artifacts") or [])
                        target_task["status"] = "review"
                    else:
                        restored_version = 0
                        target_task["ai_summary"] = ""
                        target_task["stats_delta"] = f"共{rb_row_count}人" if rb_row_count is not None else ""
                        target_task["artifacts"] = [{"name": tgt.name, "path": str(tgt)}]
                        target_task["status"] = "todo"
                else:
                    target_task["stats_delta"] = f"已回滚 · 共{rb_row_count}人" if rb_row_count is not None else "已回滚"
                    target_task["ai_summary"] = f"已回滚至历史快照「{snap.name}」" + (f"（当前共 {rb_row_count} 人）" if rb_row_count is not None else "")

                # Sync linked_tables master stats_delta
                for tbl in target_task.get("linked_tables") or []:
                    if tbl.get("role") == "master" and os.path.normcase(str(Path(tbl.get("path") or "").resolve())) == os.path.normcase(str(tgt)):
                        tbl["stats_delta"] = target_task["stats_delta"]
                        break

                target_task["conflicts"] = []
                target_task["pending_resolutions"] = []
                target_task["post_write_audit"] = {}
                target_task["pending_backup_snapshot"] = ""
                target_task["latest_is_query"] = False

            ver_hint = (
                f"（时光回滚至 v{restored_version}，撤销 {undone_count} 个版本）"
                if restored_version is not None and restored_version > 0
                else ("（已回滚至初始状态）" if restored_version == 0 else "")
            )
            self._append_run_log(
                target_task,
                f"已将「{tgt.name}」回滚至快照 {snap.name}{ver_hint}"
                + (f"（回滚前当前版本已自动备份至 {Path(safety_bak).name}）" if safety_bak else ""),
                level="info",
            )
            target_task["updated_at"] = _now_iso()
            self._save_tasks(tasks)
            return {
                "restored_path": str(tgt),
                "snapshot_used": str(snap),
                "safety_backup": safety_bak,
                "restored_version": restored_version,
                "undone_count": undone_count,
            }
