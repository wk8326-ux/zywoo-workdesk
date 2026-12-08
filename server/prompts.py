"""Prompt assembly & optimizer client module for zywoo工作节点."""

from __future__ import annotations

import json
from pathlib import Path
import urllib.error
import urllib.request
from typing import Any

from domains.guardrails import STAGE_METADATA, normalize_project_stage

DEFAULT_DISCUSSION_MODEL = "gemini-4-hydrogen-high"
QUICK_RUNNER_ID = "__quick_runner__"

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

INTERNAL_DISTILL_INSTRUCTION = (
    "请回顾我们当前会话已经完成并验证通过的全部工作，直接将这套成熟做法提炼并沉淀进「zywoo工作节点」经验池："
    "\n1. 梳理复用底稿/输出目录与红线保护（严禁破坏的公式、表结构或格式细节）；"
    "\n2. 梳理下次所需输入、3~5 步标准执行动作、核对勾稽标准以及 3~6 个触发关键词；"
    "\n3. 直接调用 MCP 工具 `save_playbook` 保存经验文件，并用几句话向我简明汇报已保存的经验名称与关键约束。"
)


class PromptsMixin:
    """Prompt builders for AGY dispatch, Gemini CLI, and prompt optimizer."""

    def _build_stage_guidance_lines(self, task: dict[str, Any]) -> list[str]:
        stage_code = normalize_project_stage(task.get("project_stage"))
        meta = STAGE_METADATA[stage_code]
        locks_cnt = len(self.field_locks.list_locks(task["id"])) if hasattr(self, "field_locks") else 0
        lines = [
            f"【阶段门控 · {meta['title']}（{stage_code}）】{meta['rules']}",
            "【P0 显式指令穿透】若用户在本次新增备注/消息中明确指定修改某字段（例如 L1 阶段要求修改身份证号），用户指令拥有最高优先级，立即穿透阶段限制执行，并调用 `lock_field_values` 写入 `source='human_verified'` 保护锁。",
            "【数据通路与防误覆】修改关键字段时可调用 `validate_table_changes` 快速核对格式与人工锁定项；回写 `submit_task_for_review` 时将非当前阶段缺口标为 `severity='L2'`（静默记录不打扰用户），真正需要人拍板的事项标为 `severity='L3'` 并注明 `category`。",
        ]
        from domains.table_audit import normalize_stage_columns, visible_columns_for_stage
        sc = normalize_stage_columns(task.get("stage_columns"))
        if any(sc.values()):
            v_cols, v_checks = visible_columns_for_stage(sc, stage_code)
            if v_cols:
                tid_val = task["id"]
                lines.append(f"【本阶段披露列（{stage_code}）】重点关注：{', '.join(v_cols)}；优先调用 `inspect_master_table(task_id=\"{tid_val}\")` 读取本阶段视图与 Excel 校验公式结果。")
            if v_checks:
                lines.append(f"【本阶段校验公式列】{', '.join(v_checks)}（直接采信结构化校验结果，不必肉眼逐行复算）。")
        lines.append("【交付展示规范（Markdown 结构化输出）】看板 `summary` 原生支持 Markdown 排版（表格、列表、加粗）：1) 首句用 1 句话交代结论与结果；2) 凡涉及多部门/多分类/多人员的统计、核对或明细（≥3 项），必须直接输出紧凑 Markdown 表格（如 `| 部门 | 客户 | 工作人员 | 合计 |`），严禁把统计数据挤成一整段纯文字；3) 面向业务阅读，不要把大段 Excel 公式源码或单元格坐标（如 `COUNTIFS(...)`、`R2~R9`）贴进正文，除非用户明确追问公式写法。")
        if locks_cnt > 0:
            lines.append(f"当前已沉淀 {locks_cnt} 条字段级保护锁（`human_verified` 等高优记录严禁被旧分表静默覆盖）。")
        return lines

    def build_stage_handoff_prompt(self, task_id: str, target_stage: str) -> str:
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            stage_code = normalize_project_stage(target_stage)
            meta = STAGE_METADATA[stage_code]
            cmd = self.doorbell_launch_command(task_id)
            master = str(task.get("master_file") or "").strip()
            ws = str(task.get("workspace_dir") or "").strip()
            summary = str(task.get("ai_summary") or "").strip()
            locks_cnt = len(self.field_locks.list_locks(task_id)) if hasattr(self, "field_locks") else 0
            pending_res = self.get_pending_resolution_lines(task)

            lines = [
                f"请接管项目「{task['title']}」（`task_id`: `{task_id}`）的全新阶段会话：**{meta['title']}（{stage_code}）**。",
                "",
                "【阶段交接摘要（本地真值，无需回翻旧聊天记录）】",
            ]
            if ws:
                lines.append(f"- 工作目录：`{ws}`")
            if master:
                lines.append(f"- 当前主表：`{master}`")
            if summary:
                lines.append(f"- 上一阶段最新交付摘要：{summary[:260]}")
            if locks_cnt > 0:
                lines.append(f"- 已锁定保护字段：{locks_cnt} 条（执行修改前调用 `validate_table_changes` 自动校验）")
            if pending_res:
                lines.append("- 待落地的历史拍板决议：\n" + "\n".join(pending_res))
            lines.extend([
                "",
                *self._build_stage_guidance_lines(task),
                "",
                "请立即调用 `run_command` 在后台启动本项目本阶段的零 Token 本地门铃（`WaitMsBeforeAsync=500`, `IsDaemon=true`，禁止设置 `NotificationTimeoutSeconds`），简短确认已接管本阶段后结束本回合：",
                f"`{cmd}`",
            ])
            return "\n".join(lines)


    def _merge_resolution_note(self, task: dict[str, Any], extra_resolution_note: str = "") -> str:
        parts: list[str] = []
        seen: set[str] = set()
        for line in self.get_pending_resolution_lines(task):
            if line not in seen:
                seen.add(line)
                parts.append(line)
        for raw_l in (extra_resolution_note or "").splitlines():
            clean_l = raw_l.strip()
            if clean_l and clean_l not in seen:
                seen.add(clean_l)
                parts.append(raw_l.rstrip())
        return "\n".join(parts).strip()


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
        with self._tasks_lock():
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
        with self._tasks_lock():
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
        with self._tasks_lock():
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
        with self._tasks_lock():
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

    def build_quick_prompt(
        self,
        task_id: str,
        extra_resolution_note: str = "",
        attach_quick_doorbell: bool = True,
    ) -> str:
        """Ultra-clean prompt for one-off AI tasks routed to the fixed quick-runner session with strict context isolation."""
        with self._tasks_lock():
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
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            extra_resolution_note = self._merge_resolution_note(task, extra_resolution_note)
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

            lines.extend(["", *self._build_stage_guidance_lines(task)])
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
        with self._tasks_lock():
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

    def build_gemini_prompt(
        self,
        task_id: str,
        extra_resolution_note: str = "",
        is_resume: bool = False,
    ) -> str:
        """Build clean, self-contained execution prompt for Gemini CLI across all 3 task modes."""
        with self._tasks_lock():
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            extra_resolution_note = self._merge_resolution_note(task, extra_resolution_note)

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
