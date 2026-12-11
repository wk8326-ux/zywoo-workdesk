"""Deterministic Excel stage-column classification, formula check reading & post-write audit."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import re
from typing import Any

from domains.excel import _detect_header_row, _read_rows_matrix
from domains.guardrails import (
    normalize_project_stage,
    validate_cn_id_number,
    validate_mobile_phone,
)

STAGE_COLUMN_BUCKETS = ("L1", "L2", "L3", "check", "ignore")

_OK_TOKENS = {"正确", "一致", "正常", "完整", "通过", "合格", "ok", "true", "pass", "✓", "√"}

_CHECK_KEYWORDS = ("校验", "核验", "检查", "验证", "查重", "异常标记", "状态检查")
_L3_KEYWORDS = (
    "航班", "车次", "机票", "接机", "送机", "接送", "司机", "车辆", "拼车",
    "酒店", "住宿", "房型", "房号", "入住", "退房", "合住", "拼房",
    "用餐", "餐饮", "忌口", "桌次", "席位", "晚宴", "早餐", "午餐", "晚餐",
)
_L2_KEYWORDS = (
    "身份证", "证件号", "证件", "性别", "手机", "电话", "联系方式", "联系电话",
    "去程", "返程", "到达", "出发", "抵离", "出行", "购票", "买票",
)
_L1_KEYWORDS = (
    "序号", "姓名", "名字", "部门", "部局", "邀请人", "工作人员", "是否工作",
    "类别", "人员类型", "身份类别", "组别", "批次",
)
_IGNORE_KEYWORDS = ("单位", "公司", "机构", "职务", "职称", "岗位", "备注", "说明", "其他")


def empty_stage_columns() -> dict[str, list[str]]:
    return {k: [] for k in STAGE_COLUMN_BUCKETS}


def normalize_stage_columns(raw: Any) -> dict[str, list[str]]:
    out = empty_stage_columns()
    if not isinstance(raw, dict):
        return out
    seen: set[str] = set()
    for bucket in STAGE_COLUMN_BUCKETS:
        vals = raw.get(bucket)
        if not isinstance(vals, list):
            continue
        for item in vals:
            name = str(item or "").strip()
            if name and name not in seen:
                seen.add(name)
                out[bucket].append(name)
    return out


def classify_header_bucket(col_name: str) -> str:
    """Classify a spreadsheet header name into L1 / L2 / L3 / check / ignore."""
    c = str(col_name or "").strip()
    if not c:
        return "ignore"
    low = c.lower()
    if any(k in c for k in _CHECK_KEYWORDS) or low.startswith(("check_", "chk_", "valid_")):
        return "check"
    if any(k in c for k in _L3_KEYWORDS):
        return "L3"
    if any(k in c for k in _L2_KEYWORDS):
        return "L2"
    if any(k in c for k in _L1_KEYWORDS):
        return "L1"
    if any(k in c for k in _IGNORE_KEYWORDS):
        return "ignore"
    return "ignore"


def auto_classify_stage_columns(headers: list[str]) -> dict[str, list[str]]:
    out = empty_stage_columns()
    seen: set[str] = set()
    for h in headers or []:
        name = str(h or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        bucket = classify_header_bucket(name)
        out[bucket].append(name)
    return out


def visible_columns_for_stage(
    stage_columns: dict[str, list[str]],
    stage: str,
    *,
    include_all: bool = False,
) -> tuple[list[str], list[str]]:
    """Return (visible_data_cols, visible_check_cols) under cumulative L1 <= L2 <= L3 rules."""
    sc = normalize_stage_columns(stage_columns)
    code = normalize_project_stage(stage)
    if include_all or code == "L3":
        data_cols = sc["L1"] + sc["L2"] + sc["L3"]
        check_cols = list(sc["check"])
    elif code == "L2":
        data_cols = sc["L1"] + sc["L2"]
        check_cols = [
            c for c in sc["check"]
            if not any(k in c for k in _L3_KEYWORDS)
        ]
    else:  # L1
        data_cols = list(sc["L1"])
        check_cols = [
            c for c in sc["check"]
            if any(k in c for k in ("部门", "查重", "重复", "花名册", "工作人员", "姓名"))
        ]
    return data_cols, check_cols


def _cell_to_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d %H:%M") if (val.hour or val.minute) else val.strftime("%Y-%m-%d")
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def read_sheet_table(file_path: str | Path, max_rows: int = 5000) -> tuple[list[str], list[dict[str, Any]]]:
    """Read header list and structured row dicts from an Excel file (data_only=True)."""
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return [], []

    matrix: list[list[str]] = []
    # Prefer openpyxl data_only=True when available to read cached formula values cleanly
    if p.suffix.lower() in {".xlsx", ".xlsm"}:
        try:
            import openpyxl  # type: ignore

            wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
            try:
                best_ws = wb.active
                best_score = -10**9
                for ws_cand in wb.worksheets:
                    preview: list[list[str]] = []
                    sample_rows: list[list[str]] = []
                    for r_idx, row_vals in enumerate(ws_cand.iter_rows(values_only=True)):
                        if r_idx >= 60:
                            break
                        row_strs = [_cell_to_str(v) for v in row_vals]
                        if r_idx < 12:
                            preview.append(row_strs)
                        sample_rows.append(row_strs)
                    h_idx, hdrs, _ = _detect_header_row(preview)
                    has_name_like = any(any(k in h for k in ("姓名", "部门", "身份证", "手机", "性别")) for h in hdrs)
                    data_rows = sum(1 for r in sample_rows[h_idx + 1:] if any(c for c in r))
                    score = len(hdrs) + min(30, data_rows)
                    if has_name_like:
                        score += 20
                    sname = str(ws_cand.title or "")
                    if any(k in sname for k in ("统计", "说明", "模板", "配置")):
                        score -= 12
                    elif "汇总" in sname and not has_name_like:
                        score -= 12
                    if score > best_score:
                        best_score = score
                        best_ws = ws_cand
                if best_ws is not None:
                    for r_idx, row_vals in enumerate(best_ws.iter_rows(values_only=True)):
                        if r_idx >= max_rows:
                            break
                        matrix.append([_cell_to_str(val) for val in row_vals])
            finally:
                wb.close()
        except PermissionError:
            raise PermissionError(f"表格「{p.name}」正被 WPS/Excel 占用锁定，请先关闭或保存后重试。")
        except Exception:
            matrix = []

    if not matrix:
        try:
            raw_b = p.read_bytes()
        except PermissionError:
            raise PermissionError(f"表格「{p.name}」正被 WPS/Excel 占用锁定，请先关闭或保存后重试。")
        matrix = _read_rows_matrix(raw_b, p.name, max_rows=max_rows)

    if not matrix:
        return [], []

    header_idx, headers, header_col_map = _detect_header_row(matrix)
    if header_idx < 0 or not headers:
        return [], []

    rows: list[dict[str, Any]] = []
    for r_pos in range(header_idx + 1, len(matrix)):
        row_list = matrix[r_pos]
        if not row_list:
            continue
        rec: dict[str, Any] = {"_row_num": r_pos + 1}
        non_empty = 0
        for c_idx, col_name in header_col_map.items():
            raw_cell = row_list[c_idx] if c_idx < len(row_list) else ""
            val = _cell_to_str(raw_cell)
            rec[col_name] = val
            if val:
                non_empty += 1
        if non_empty > 0:
            rows.append(rec)

    return headers, rows


def _find_col(headers: list[str], keywords: tuple[str, ...]) -> str:
    for h in headers:
        if any(k in h for k in _CHECK_KEYWORDS):
            continue
        if any(k in h for k in keywords):
            return h
    return ""


def _parse_date_loose(text: str) -> datetime | None:
    s = str(text or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%m-%d", "%m/%d"):
        try:
            dt = datetime.strptime(s[:16], fmt)
            if dt.year == 1900:
                dt = dt.replace(year=datetime.now().year)
            return dt
        except ValueError:
            continue
    m = re.search(r"(\d{1,2})月(\d{1,2})日", s)
    if m:
        try:
            return datetime(datetime.now().year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def _fallback_evaluate_check_col(
    check_col: str,
    row: dict[str, Any],
    *,
    headers: list[str],
    name_counts: Counter[str],
    id_counts: Counter[str],
) -> str:
    """Mirror deterministic Excel formula evaluation when cached formula cell is empty."""
    id_col = _find_col(headers, ("身份证", "证件号"))
    sex_col = _find_col(headers, ("性别",))
    mob_col = _find_col(headers, ("手机", "电话", "联系方式"))
    dep_col = _find_col(headers, ("部门", "部局"))
    name_col = _find_col(headers, ("姓名", "名字"))
    go_col = _find_col(headers, ("去程", "到达"))
    back_col = _find_col(headers, ("返程", "离开", "回程"))

    if any(k in check_col for k in ("身份证", "证件")):
        val = str(row.get(id_col, "")).strip() if id_col else ""
        if not val:
            return "未填"
        ok, err = validate_cn_id_number(val)
        if ok:
            return "正确"
        if "长度" in err:
            return "位数不对"
        if "校验码" in err:
            return "校验码错"
        if "出生日期" in err:
            return "出生日期错"
        return "格式错"

    if "性别" in check_col:
        sex = str(row.get(sex_col, "")).strip() if sex_col else ""
        idv = re.sub(r"\s+", "", str(row.get(id_col, "")).strip()) if id_col else ""
        if not sex:
            return "未填"
        if len(idv) == 18 and idv[16].isdigit():
            expected = "男" if int(idv[16]) % 2 == 1 else "女"
            return "一致" if expected in sex else "性别不符"
        return "正确"

    if any(k in check_col for k in ("手机", "电话")):
        val = str(row.get(mob_col, "")).strip() if mob_col else ""
        if not val:
            return "未填"
        ok, _ = validate_mobile_phone(val)
        return "正确" if ok else "格式错"

    if any(k in check_col for k in ("时间", "日期", "去返", "行程")):
        g_dt = _parse_date_loose(str(row.get(go_col, ""))) if go_col else None
        b_dt = _parse_date_loose(str(row.get(back_col, ""))) if back_col else None
        if not g_dt and not b_dt:
            return "未填"
        if g_dt and b_dt and b_dt < g_dt:
            return "时间倒挂"
        return "正常"

    if any(k in check_col for k in ("查重", "重复")):
        nm = str(row.get(name_col, "")).strip() if name_col else ""
        idv = str(row.get(id_col, "")).strip() if id_col else ""
        if (idv and id_counts[idv] > 1) or (nm and name_counts[nm] > 1):
            return "重复报名"
        return "正常"

    if "部门" in check_col:
        dep = str(row.get(dep_col, "")).strip() if dep_col else ""
        return "完整" if dep else "缺部门"

    return ""


def _is_check_ok(status_val: str) -> bool:
    s = str(status_val or "").strip()
    if not s:
        return True
    return s.lower() in _OK_TOKENS


def inspect_master_table_for_stage(
    file_path: str | Path,
    *,
    stage: str = "L1",
    stage_columns: dict[str, list[str]] | None = None,
    include_all_columns: bool = False,
    field_locks: list[dict[str, Any]] | None = None,
    sample_limit: int = 25,
) -> dict[str, Any]:
    """Read master table under stage-gated progressive disclosure & structured check aggregation."""
    headers, rows = read_sheet_table(file_path)
    if not headers:
        return {"error": f"未能读取主表表头或文件不存在：{file_path}"}

    effective_sc = normalize_stage_columns(stage_columns)
    if not any(effective_sc.values()):
        effective_sc = auto_classify_stage_columns(headers)
    else:
        # Auto-classify any newly added columns not yet in saved stage_columns
        known = {c for cols in effective_sc.values() for c in cols}
        for h in headers:
            if h not in known:
                effective_sc[classify_header_bucket(h)].append(h)

    vis_data_cols, vis_check_cols = visible_columns_for_stage(
        effective_sc, stage, include_all=include_all_columns
    )
    hidden_cols = [h for h in headers if h not in vis_data_cols and h not in vis_check_cols]

    name_col = _find_col(headers, ("姓名", "名字"))
    dept_col = _find_col(headers, ("部门", "部局"))
    id_col = _find_col(headers, ("身份证", "证件号"))

    name_counts: Counter[str] = Counter()
    id_counts: Counter[str] = Counter()
    dept_counts: Counter[str] = Counter()
    for r in rows:
        if name_col and r.get(name_col):
            name_counts[r[name_col]] += 1
        if id_col and r.get(id_col):
            id_counts[r[id_col]] += 1
        dep_v = str(r.get(dept_col, "")).strip() if dept_col else ""
        dept_counts[dep_v or "（未填部门）"] += 1

    # Aggregate structured Excel check column statuses (with empty-cache fallback)
    by_column: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    by_dept: dict[str, list[str]] = defaultdict(list)
    issue_samples: list[dict[str, Any]] = []
    fallback_used_count = 0

    for r in rows:
        entity = str(r.get(name_col, "")).strip() if name_col else f"第{r['_row_num']}行"
        dept = str(r.get(dept_col, "")).strip() if dept_col else "（未分部门）"
        for ccol in vis_check_cols:
            raw_val = str(r.get(ccol, "")).strip()
            used_fb = False
            if not raw_val:
                raw_val = _fallback_evaluate_check_col(
                    ccol, r, headers=headers, name_counts=name_counts, id_counts=id_counts
                )
                if raw_val:
                    used_fb = True
                    fallback_used_count += 1
            if not _is_check_ok(raw_val):
                by_column[ccol][raw_val] += 1
                msg = f"{entity}({ccol}:{raw_val})"
                if len(by_dept[dept]) < 15:
                    by_dept[dept].append(msg)
                if len(issue_samples) < sample_limit:
                    issue_samples.append({
                        "row": r["_row_num"],
                        "entity": entity,
                        "dept": dept,
                        "check_col": ccol,
                        "status": raw_val,
                        "from_fallback": used_fb,
                    })

    # Check human_verified field locks against current master table
    lock_mismatches: list[dict[str, Any]] = []
    if field_locks and name_col:
        row_by_name = {str(r.get(name_col, "")).strip(): r for r in rows if r.get(name_col)}
        for lk in field_locks:
            if str(lk.get("source") or "") != "human_verified":
                continue
            ek = str(lk.get("entity_key") or "").strip()
            fld = str(lk.get("field") or "").strip()
            expected = str(lk.get("value") or "").strip()
            row = row_by_name.get(ek)
            if row and fld in row:
                actual = str(row.get(fld) or "").strip()
                if actual != expected:
                    lock_mismatches.append({
                        "entity_key": ek,
                        "field": fld,
                        "locked_value": expected,
                        "table_value": actual,
                    })

    total_issues = sum(sum(cnts.values()) for cnts in by_column.values())
    return {
        "stage": normalize_project_stage(stage),
        "include_all_columns": bool(include_all_columns),
        "total_rows": len(rows),
        "visible_columns": vis_data_cols,
        "visible_check_columns": vis_check_cols,
        "hidden_columns_count": len(hidden_cols),
        "stage_columns": effective_sc,
        "dept_counts": dict(dept_counts.most_common(30)),
        "check_summary": {
            "total_issues": total_issues,
            "fallback_evaluated_cells": fallback_used_count,
            "by_column": {k: dict(v) for k, v in by_column.items()},
            "by_dept": dict(by_dept),
            "samples": issue_samples,
        },
        "lock_mismatches": lock_mismatches,
    }


def audit_master_diff(
    before_path: str | Path,
    after_path: str | Path,
    *,
    field_locks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministic post-write diff between pre-run backup and updated master spreadsheet."""
    b_headers, b_rows = read_sheet_table(before_path)
    a_headers, a_rows = read_sheet_table(after_path)
    if not a_headers:
        return {"ok": False, "reason": "无法读取更新后的主表"}

    b_name_col = _find_col(b_headers, ("姓名", "名字"))
    a_name_col = _find_col(a_headers, ("姓名", "名字"))
    b_dept_col = _find_col(b_headers, ("部门", "部局"))
    a_dept_col = _find_col(a_headers, ("部门", "部局"))
    b_id_col = _find_col(b_headers, ("身份证", "证件号"))
    a_id_col = _find_col(a_headers, ("身份证", "证件号"))

    def _row_map(
        rows: list[dict[str, Any]],
        ncol: str,
        dcol: str,
        icol: str,
    ) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
        out: dict[str, dict[str, Any]] = {}
        labels: dict[str, str] = {}
        for idx, r in enumerate(rows):
            nm = str(r.get(ncol, "")).strip() if ncol else ""
            dp = str(r.get(dcol, "")).strip() if dcol else ""
            idv = str(r.get(icol, "")).strip() if icol else ""
            if nm and dp:
                key = f"{dp}::{nm}"
                label = f"{nm}({dp})"
            elif nm:
                key = nm
                label = nm
            elif idv:
                key = idv
                label = idv
            else:
                key = f"row_{r.get('_row_num', idx + 1)}"
                label = key
            if key in out:
                key = f"{key}#{r.get('_row_num', idx + 1)}"
            out[key] = r
            labels[key] = label
        return out, labels

    b_map, b_labels = _row_map(b_rows, b_name_col, b_dept_col, b_id_col) if b_headers else ({}, {})
    a_map, a_labels = _row_map(a_rows, a_name_col, a_dept_col, a_id_col)

    added_keys = sorted(set(a_map.keys()) - set(b_map.keys()))
    removed_keys = sorted(set(b_map.keys()) - set(a_map.keys()))
    added = [a_labels.get(k, k) for k in added_keys]
    removed = [b_labels.get(k, k) for k in removed_keys]
    common_keys = set(a_map.keys()) & set(b_map.keys())
    shared_cols = [c for c in a_headers if c in b_headers and not any(k in c for k in _CHECK_KEYWORDS)]

    modified_cells = 0
    for k in common_keys:
        br = b_map[k]
        ar = a_map[k]
        for c in shared_cols:
            if str(br.get(c, "")).strip() != str(ar.get(c, "")).strip():
                modified_cells += 1

    # Detect human_verified lock violations in the new master file
    lock_violations: list[dict[str, Any]] = []
    for lk in field_locks or []:
        if str(lk.get("source") or "") != "human_verified":
            continue
        ek = str(lk.get("entity_key") or "").strip()
        fld = str(lk.get("field") or "").strip()
        expected = str(lk.get("value") or "").strip()
        ar = a_map.get(ek)
        if ar is None and a_name_col:
            ar = next((r for r in a_rows if str(r.get(a_name_col, "")).strip() == ek), None)
        if ar is not None and fld in ar:
            actual = str(ar.get(fld) or "").strip()
            if actual != expected:
                lock_violations.append({
                    "entity_key": ek,
                    "field": fld,
                    "locked_value": expected,
                    "table_value": actual,
                })

    pos = len(added)
    neg = len(removed)
    total = len(a_rows)
    if pos == 0 and neg == 0:
        computed_delta = f"±0 · 共{total}人"
    elif pos > 0 and neg > 0:
        computed_delta = f"+{pos}/-{neg} · 共{total}人"
    elif pos > 0:
        computed_delta = f"+{pos} · 共{total}人"
    else:
        computed_delta = f"-{neg} · 共{total}人"

    return {
        "ok": True,
        "before_count": len(b_rows),
        "after_count": total,
        "added_count": pos,
        "removed_count": neg,
        "added_names": added[:20],
        "removed_names": removed[:20],
        "modified_cells": modified_cells,
        "computed_delta": computed_delta,
        "lock_violations": lock_violations,
    }
