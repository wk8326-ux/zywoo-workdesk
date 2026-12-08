"""Human-in-the-loop (HITL) interrupt & conflict resolution module for zywoo工作节点."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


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



class InterruptsMixin:
    """Conflict / HITL interrupt resolution with persistent pending_resolutions."""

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
        """Record user choices for conflicts and persist pending resolutions until executed."""
        with self._tasks_lock():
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

            pending_res: list[dict[str, str]] = [
                dict(p) for p in (target.get("pending_resolutions") or []) if isinstance(p, dict)
            ]

            for c in target.get("conflicts") or []:
                chosen = choice_map.get(c["id"], "").strip()
                if chosen:
                    res_line = f"- 针对「{c['desc']}」→ 用户决定：【{chosen}】"
                    resolved_lines.append(res_line)
                    target["resolved_conflicts"].append({
                        "desc": c["desc"],
                        "choice": chosen,
                        "resolved_at": now_iso,
                    })
                    # Persist pending resolution so offline bell never loses user decision
                    cid = str(c.get("id") or "").strip()
                    pending_res = [
                        p for p in pending_res
                        if not ((cid and p.get("id") == cid) or p.get("desc") == c["desc"])
                    ]
                    pending_res.append({
                        "id": cid,
                        "desc": c["desc"],
                        "choice": chosen,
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
                            for opt_k in ("target_name", "dept", "meta"):
                                if c.get(opt_k):
                                    new_vc[opt_k] = c[opt_k]
                            v_cfs.append(new_vc)
                else:
                    remaining.append(c)

            target["conflicts"] = remaining
            target["pending_resolutions"] = pending_res
            target["updated_at"] = now_iso
            self._save_tasks(tasks)
            return target, "\n".join(resolved_lines)
