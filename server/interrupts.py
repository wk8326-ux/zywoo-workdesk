"""Human-in-the-loop (HITL) interrupt & conflict resolution module for zywoo工作节点."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

VALID_INTERRUPT_CATEGORIES = (
    "data_conflict",
    "missing_info",
    "action_approval",
    "exception_alert",
)
VALID_INTERRUPT_SEVERITIES = ("L1", "L2", "L3")

CATEGORY_LABELS: dict[str, str] = {
    "data_conflict": "数据冲突",
    "missing_info": "信息缺失",
    "action_approval": "动作审批",
    "exception_alert": "异常预警",
}


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _infer_conflict_action_tag(choice: str, desc: str = "") -> str:
    """Infer standardized short conflict tag from user choice or description."""
    c = (choice or "").strip()
    if not c:
        return ""
    for kws, tag in (
        (("核减", "退出", "删除", "移除"), "核减"),
        (("覆盖", "改用新表", "改用新值", "更新"), "覆盖"),
        (("残缺", "草稿", "空行"), "残缺跳过"),
        (("重复", "暂不录入", "跳过", "忽略"), "重复跳过"),
        (("保留", "维持", "保持"), "保留"),
        (("放行", "批准", "同意"), "放行"),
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


def infer_interrupt_category(raw_cat: str, desc: str = "") -> str:
    c = str(raw_cat or "").strip().lower()
    if c in VALID_INTERRUPT_CATEGORIES:
        return c
    d = str(desc or "").strip()
    if any(k in d for k in ("审批", "放行", "通知", "草稿", "派车", "分房", "方案")):
        return "action_approval"
    if any(k in d for k in ("延误", "取消", "超时", "预警", "冲突时间", "撞车")):
        return "exception_alert"
    if any(k in d for k in ("缺失", "未填", "缺少", "空缺", "补全", "催补")):
        return "missing_info"
    return "data_conflict"


def infer_interrupt_severity(raw_sev: str, category: str = "", stage: str = "L1", desc: str = "") -> str:
    s = str(raw_sev or "").strip().upper()
    if s in VALID_INTERRUPT_SEVERITIES:
        return s
    # Stage-gated noise suppression: in L1, missing late-stage PII/logistics fields default to L2 passive gap
    if stage == "L1" and category == "missing_info":
        if any(k in str(desc or "") for k in ("身份证", "手机号", "电话", "航班", "接机", "送机", "住宿", "用餐", "单位")):
            return "L2"
    return "L3"


def triage_interrupts(
    raw_items: list[dict[str, Any]] | None,
    *,
    stage: str = "L1",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Classify incoming interrupts into (l3_blocking, l2_passive_gaps, l1_auto_resolved)."""
    l3_blocking: list[dict[str, Any]] = []
    l2_passive: list[dict[str, Any]] = []
    l1_auto: list[dict[str, Any]] = []

    for idx, c in enumerate(raw_items or []):
        if not isinstance(c, dict):
            continue
        desc = str(c.get("desc") or c.get("description") or "").strip()
        if not desc:
            continue
        cat = infer_interrupt_category(str(c.get("category") or ""), desc)
        sev = infer_interrupt_severity(str(c.get("severity") or ""), cat, stage, desc)
        opt_a = str(c.get("option_a") or (c.get("options")[0] if isinstance(c.get("options"), list) and c.get("options") else "") or "保留手改").strip()
        opt_b = str(c.get("option_b") or (c.get("options")[1] if isinstance(c.get("options"), list) and len(c.get("options")) > 1 else "") or "改用新表").strip()
        item: dict[str, Any] = {
            "id": str(c.get("id") or f"cf_{idx + 1}").strip(),
            "desc": desc,
            "option_a": opt_a,
            "option_b": opt_b,
            "category": cat,
            "category_label": CATEGORY_LABELS.get(cat, "数据冲突"),
            "severity": sev,
        }
        for opt_k in ("action_tag", "target_name", "dept", "meta"):
            v = str(c.get(opt_k) or "").strip()
            if v:
                item[opt_k] = v
        if c.get("affected_count"):
            try:
                item["affected_count"] = int(c["affected_count"])
            except Exception:
                pass
        if sev == "L1":
            l1_auto.append(item)
        elif sev == "L2":
            l2_passive.append(item)
        else:
            l3_blocking.append(item)

    return l3_blocking, l2_passive, l1_auto


class InterruptsMixin:
    """Conflict / HITL interrupt resolution with persistent pending_resolutions & 4-way actions."""

    @staticmethod
    def get_pending_resolution_lines(task: dict[str, Any]) -> list[str]:
        lines_out: list[str] = []
        seen: set[str] = set()
        for item in task.get("pending_resolutions") or []:
            if not isinstance(item, dict):
                continue
            line = str(item.get("line") or "").strip()
            if not line:
                desc = str(item.get("desc") or "").strip()
                choice = str(item.get("choice") or "").strip()
                if desc and choice:
                    line = f"- 针对「{desc}」→ 用户决定：【{choice}】"
            if line and line not in seen:
                seen.add(line)
                lines_out.append(line)
        return lines_out

    def resolve_conflicts(self, task_id: str, resolutions: list[dict[str, str]]) -> tuple[dict[str, Any], str]:
        """Record user choices (accept/edit/respond/ignore) and persist pending resolutions until executed."""
        with self._tasks_lock():
            tasks = self._load_tasks()
            target = next((t for t in tasks if t["id"] == task_id), None)
            if target is None:
                raise KeyError(f"Task not found: {task_id}")

            res_map: dict[str, dict[str, str]] = {}
            for r in resolutions or []:
                if not isinstance(r, dict):
                    continue
                rid = str(r.get("id") or "").strip()
                if rid:
                    res_map[rid] = {
                        "choice": str(r.get("choice") or "").strip(),
                        "action": str(r.get("action") or "").strip().lower(),
                        "note": str(r.get("note") or "").strip(),
                    }

            resolved_lines: list[str] = []
            remaining: list[dict[str, Any]] = []
            now_iso = _now_iso()

            versions = target.get("versions") or []
            target_ver = next((v for v in reversed(versions) if v.get("status") == "pending_conflict"), None)
            if target_ver is None and versions:
                target_ver = versions[-1]

            pending_res: list[dict[str, str]] = [
                dict(p) for p in (target.get("pending_resolutions") or []) if isinstance(p, dict)
            ]

            for c in target.get("conflicts") or []:
                rec = res_map.get(c["id"])
                if not rec:
                    remaining.append(c)
                    continue
                action = rec["action"]
                chosen = rec["choice"]
                note = rec["note"]
                if action == "ignore" and not chosen:
                    chosen = "忽略（保持现状）"
                elif action == "respond" and note:
                    chosen = f"补充指令重跑：{note}"
                elif action == "edit" and note:
                    chosen = f"微调后放行：{note}"
                elif note and chosen:
                    chosen = f"{chosen}（补充：{note}）"

                if not chosen:
                    remaining.append(c)
                    continue

                is_ignore = action == "ignore" or chosen.startswith("忽略")
                res_line = f"- 针对「{c['desc']}」→ 用户决定：【{chosen}】"
                target["resolved_conflicts"].append({
                    "desc": c["desc"],
                    "choice": chosen,
                    "action": action or ("ignore" if is_ignore else "accept"),
                    "category": c.get("category", "data_conflict"),
                    "resolved_at": now_iso,
                })

                # Ignored items do not need to be re-dispatched to AGY
                if not is_ignore:
                    resolved_lines.append(res_line)
                    cid = str(c.get("id") or "").strip()
                    pending_res = [
                        p for p in pending_res
                        if not ((cid and p.get("id") == cid) or p.get("desc") == c["desc"])
                    ]
                    pending_res.append({
                        "id": cid,
                        "desc": c["desc"],
                        "choice": chosen,
                        "action": action or "accept",
                        "resolved_at": now_iso,
                        "line": res_line,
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
                        for opt_k in ("target_name", "dept", "meta", "category"):
                            if c.get(opt_k):
                                new_vc[opt_k] = c[opt_k]
                        v_cfs.append(new_vc)

            if not remaining and not pending_res and target_ver is not None and target_ver.get("status") == "pending_conflict":
                target_ver["status"] = "done"
                target_ver["updated_at"] = now_iso
                target["pending_backup_snapshot"] = ""
            target["conflicts"] = remaining
            target["pending_resolutions"] = pending_res
            target["updated_at"] = now_iso
            self._save_tasks(tasks)
            return target, "\n".join(resolved_lines)
