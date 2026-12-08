"""Deterministic field-level provenance locks & pre-write validation guardrails.

Priority hierarchy (higher number wins):
  human_verified (40) > formula_valid (30) > agent_enriched (20) > raw_import (10)

Core deterministic rules:
  1. Never overwrite a non-empty value with an empty value (unless explicit delete).
  2. Validate deterministic PII formats (18-digit CN ID checksum, 11-digit mobile).
  3. When a lower-priority source conflicts with a `human_verified` field:
     - If incoming value fails format validation -> auto-block silently (L1).
     - If incoming value is valid but differs -> block write & emit L3 interrupt.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any

from store.file_lock import _atomic_write_json, locked_operation

PROVENANCE_PRIORITY: dict[str, int] = {
    "raw_import": 10,
    "agent_enriched": 20,
    "formula_valid": 30,
    "human_verified": 40,
}

VALID_PROJECT_STAGES = ("L1", "L2", "L3")

STAGE_METADATA: dict[str, dict[str, Any]] = {
    "L1": {
        "code": "L1",
        "label": "L1 汇总",
        "title": "前期 · 汇总收口",
        "focus_fields": ["姓名", "部门", "是否工作人员"],
        "rules": (
            "当前处于【L1 前期汇总收口期】：聚焦分表汇总、查重、格式对齐，以及对照花名册/同表上下文补全非私人公共字段（如部门、是否工作人员）。"
            "不要主动对身份证号、手机号、航班、住宿等后期字段缺失弹阻断拍板（若发现可记入 severity='L2' 静默缺口）。"
        ),
    },
    "L2": {
        "code": "L2",
        "label": "L2 核验",
        "title": "中期 · 基础核验",
        "focus_fields": ["姓名", "部门", "是否工作人员", "性别", "身份证号", "手机号", "去程时间", "返程时间"],
        "rules": (
            "当前处于【L2 中期基础核验期】（完整继承 L1 汇总与查重能力）："
            "叠加核验买票/订房强依赖字段（姓名、性别、身份证号、手机号、去返程时间）。"
            "优先读取 Excel 内置校验公式列结果，并调用 `validate_table_changes` 拦截旧表错误覆盖与保护锁冲突；"
            "单位备注等非关键字段缺失不触发阻断拍板。"
        ),
    },
    "L3": {
        "code": "L3",
        "label": "L3 保障",
        "title": "后期 · 保障排期",
        "focus_fields": [
            "姓名", "部门", "是否工作人员", "性别", "身份证号", "手机号", "去程时间", "返程时间",
            "航班信息", "接送机安排", "住宿安排", "用餐安排",
        ],
        "rules": (
            "当前处于【L3 后期保障排期期】（完整继承 L1 汇总 + L2 核验能力）："
            "叠加处理高频非结构化变更（航班延误/改签、接送机拼车、酒店分房、用餐预留），"
            "主动排查跨模块时间与资源联动冲突，将待确认的调整方案或外发通知草稿以 category='action_approval' / 'exception_alert' 推送至收件箱拍板。"
        ),
    },
}

_CN_ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
_CN_ID_CHECK_MAP = "10X98765432"
_MOBILE_RE = re.compile(r"^1[3-9]\d{9}$")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def normalize_project_stage(raw: Any) -> str:
    s = str(raw or "").strip().upper()
    return s if s in VALID_PROJECT_STAGES else "L1"


def validate_cn_id_number(value: str) -> tuple[bool, str]:
    """Validate 18-digit Mainland China Resident ID (GB 11643-1999)."""
    v = re.sub(r"\s+", "", str(value or "")).upper()
    if not v:
        return False, "身份证号为空"
    if not re.fullmatch(r"\d{17}[\dX]", v):
        return False, f"身份证号格式错误（需18位，当前长度 {len(v)}）"
    try:
        datetime.strptime(v[6:14], "%Y%m%d")
    except ValueError:
        return False, f"身份证号出生日期无效（{v[6:14]}）"
    total = sum(int(v[i]) * _CN_ID_WEIGHTS[i] for i in range(17))
    expected = _CN_ID_CHECK_MAP[total % 11]
    if v[17] != expected:
        return False, f"身份证号末位校验码错误（应为 {expected}，实际 {v[17]}）"
    return True, ""


def validate_mobile_phone(value: str) -> tuple[bool, str]:
    v = re.sub(r"[\s\-]+", "", str(value or ""))
    if v.startswith("+86"):
        v = v[3:]
    if not v:
        return False, "手机号为空"
    if not _MOBILE_RE.fullmatch(v):
        return False, f"手机号格式错误（{v}）"
    return True, ""


def validate_field_format(field_name: str, value: str) -> tuple[bool, str]:
    """Run deterministic format validation for known strict fields."""
    fname = str(field_name or "").strip().lower()
    val = str(value or "").strip()
    if not val:
        return False, f"{field_name}为空"
    if any(k in fname for k in ("身份证", "证件号", "id_card", "idcard")):
        return validate_cn_id_number(val)
    if any(k in fname for k in ("手机", "电话", "联系方式", "mobile", "phone")):
        return validate_mobile_phone(val)
    return True, ""


class FieldLockStore:
    """Sidecar JSON store for per-task field provenance locks (`data/field_locks/<task_id>.json`)."""

    def __init__(self, data_dir: Path, thread_lock: Any) -> None:
        self.locks_dir = data_dir / "field_locks"
        self._thread_lock = thread_lock

    def _path(self, task_id: str) -> Path:
        return self.locks_dir / f"{task_id}.json"

    def _lock_file(self, task_id: str) -> Path:
        return self.locks_dir / f".{task_id}.lock"

    def _load(self, task_id: str) -> dict[str, dict[str, Any]]:
        p = self._path(task_id)
        if not p.exists():
            return {}
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("records"), dict):
                return raw["records"]
        except Exception:
            pass
        return {}

    def _save(self, task_id: str, records: dict[str, dict[str, Any]]) -> None:
        self.locks_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(
            self._path(task_id),
            {"task_id": task_id, "updated_at": _now_iso(), "records": records},
        )

    @staticmethod
    def _make_key(entity_key: str, field: str) -> str:
        return f"{str(entity_key or '').strip()}::{str(field or '').strip()}"

    def list_locks(self, task_id: str) -> list[dict[str, Any]]:
        with locked_operation(self._thread_lock, self._lock_file(task_id)):
            return list(self._load(task_id).values())


    def remove_lock(self, task_id: str, entity_key: str, field: str) -> dict[str, Any]:
        """Unlock a previously locked field."""
        with locked_operation(self._thread_lock, self._lock_file(task_id)):
            records = self._load(task_id)
            k = self._make_key(entity_key, field)
            removed = records.pop(k, None) is not None
            if removed:
                self._save(task_id, records)
            return {"removed": removed, "total_locks": len(records)}

    def upsert_locks(
        self,
        task_id: str,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Record or upgrade field provenance locks."""
        with locked_operation(self._thread_lock, self._lock_file(task_id)):
            records = self._load(task_id)
            now = _now_iso()
            updated = 0
            skipped: list[dict[str, Any]] = []
            for item in items or []:
                if not isinstance(item, dict):
                    continue
                ek = str(item.get("entity_key") or item.get("name") or "").strip()
                fld = str(item.get("field") or "").strip()
                val = str(item.get("value") or "").strip()
                src = str(item.get("source") or "human_verified").strip()
                if src not in PROVENANCE_PRIORITY:
                    src = "human_verified"
                if not ek or not fld or not val:
                    continue
                k = self._make_key(ek, fld)
                existing = records.get(k)
                force = bool(item.get("force", False))
                if existing and not force:
                    ex_prio = PROVENANCE_PRIORITY.get(str(existing.get("source") or ""), 0)
                    new_prio = PROVENANCE_PRIORITY.get(src, 0)
                    if new_prio < ex_prio and existing.get("value") != val:
                        skipped.append({
                            "entity_key": ek,
                            "field": fld,
                            "reason": f"已有更高优先级锁定（{existing.get('source')}）",
                        })
                        continue
                records[k] = {
                    "entity_key": ek,
                    "field": fld,
                    "value": val,
                    "source": src,
                    "note": str(item.get("note") or "").strip(),
                    "updated_at": now,
                }
                updated += 1
            self._save(task_id, records)
            return {"updated": updated, "skipped": skipped, "total_locks": len(records)}

    def validate_changes(
        self,
        task_id: str,
        proposed_changes: list[dict[str, Any]],
        *,
        stage: str = "L1",
    ) -> dict[str, Any]:
        """Deterministic Pre-Write Guard evaluating proposed cell updates."""
        norm_stage = normalize_project_stage(stage)
        with locked_operation(self._thread_lock, self._lock_file(task_id)):
            records = self._load(task_id)

        approved: list[dict[str, Any]] = []
        auto_blocked: list[dict[str, Any]] = []
        interrupts: list[dict[str, Any]] = []
        warnings: list[str] = []

        for idx, ch in enumerate(proposed_changes or []):
            if not isinstance(ch, dict):
                continue
            ek = str(ch.get("entity_key") or ch.get("name") or "").strip()
            fld = str(ch.get("field") or "").strip()
            old_val = str(ch.get("old_value") or "").strip()
            new_val = str(ch.get("new_value") or "").strip()
            src = str(ch.get("source") or "raw_import").strip()
            explicit_delete = bool(ch.get("explicit_delete", False))
            formula_ok = ch.get("formula_valid")  # Optional bool from Excel formula column

            if src not in PROVENANCE_PRIORITY:
                src = "raw_import"

            # Rule 1: Never overwrite non-empty with empty unless explicit_delete
            lock_rec = records.get(self._make_key(ek, fld))
            effective_old = str((lock_rec or {}).get("value") or old_val).strip()
            if not new_val and effective_old and not explicit_delete:
                auto_blocked.append({
                    "entity_key": ek,
                    "field": fld,
                    "kept_value": effective_old,
                    "incoming_value": "",
                    "reason": "空值禁止覆盖已有非空字段",
                    "severity": "L1",
                })
                continue

            # No-op check
            if new_val == effective_old:
                approved.append(ch)
                continue

            # Format validation (Excel formula flag + Python deterministic check)
            fmt_ok, fmt_err = validate_field_format(fld, new_val)
            if formula_ok is False:
                fmt_ok = False
                fmt_err = fmt_err or "Excel 校验公式标记为无效"

            # Rule 2: Collision with higher-priority lock (e.g. human_verified)
            if lock_rec:
                lock_src = str(lock_rec.get("source") or "raw_import")
                lock_prio = PROVENANCE_PRIORITY.get(lock_src, 0)
                new_prio = PROVENANCE_PRIORITY.get(src, 0)
                if new_prio < lock_prio:
                    if not fmt_ok:
                        # Incoming bad data trying to overwrite good locked value -> silent L1 auto-block
                        auto_blocked.append({
                            "entity_key": ek,
                            "field": fld,
                            "kept_value": effective_old,
                            "incoming_value": new_val,
                            "reason": f"已拦截低优先级错误覆盖（锁定来源：{lock_src}；新值校验失败：{fmt_err}）",
                            "severity": "L1",
                        })
                    else:
                        # Both valid, different values -> L3 interrupt for human decision
                        interrupts.append({
                            "id": f"grd_{idx}_{ek}_{fld}",
                            "category": "data_conflict",
                            "severity": "L3",
                            "target_name": ek,
                            "desc": (
                                f"「{ek}」的【{fld}】曾由 {lock_src} 锁定为「{effective_old}」，"
                                f"新来源（{src}）提交了合法但不同的值「{new_val}」"
                            ),
                            "option_a": f"保留原值（{effective_old}）",
                            "option_b": f"改用新值（{new_val}）",
                        })
                    continue

            # Rule 3: No lock conflict, check format validity based on stage
            if not fmt_ok:
                if norm_stage in ("L2", "L3") or src == "human_verified":
                    interrupts.append({
                        "id": f"fmt_{idx}_{ek}_{fld}",
                        "category": "missing_info" if not new_val else "data_conflict",
                        "severity": "L3",
                        "target_name": ek,
                        "desc": f"「{ek}」的【{fld}】校验未通过：{fmt_err}（提交值：{new_val or '空'}）",
                        "option_a": "暂不写入并催补",
                        "option_b": "强制保留原样",
                    })
                else:
                    # L1 stage: record passive warning, do not block
                    warnings.append(f"[L1静默提醒] {ek}·{fld}: {fmt_err}")
                    approved.append(ch)
                continue

            approved.append(ch)

        return {
            "stage": norm_stage,
            "approved": approved,
            "auto_blocked": auto_blocked,
            "interrupts": interrupts,
            "warnings": warnings,
        }
