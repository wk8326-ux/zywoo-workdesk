"""FastMCP server for zywoo工作节点 (v0.5)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any
import webbrowser

import mcp.types as types
from mcp.server.fastmcp import FastMCP

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from gemini_runner import GeminiCliRunner  # noqa: E402
from web_bridge import DEFAULT_WEB_PORT, LocalWebBridge  # noqa: E402
from storage import (  # noqa: E402
    DEFAULT_DISCUSSION_MODEL,
    WorkdeskStorage,
    render_rename_template,
    send_windows_toast,
)

APP_URI = "ui://workdesk/app-v1.0.19.html"
PANE_META = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "zywoo工作节点"},
            {"type": "global", "title": "zywoo工作节点"},
        ]
    },
}
APP_ONLY_META = {"ui": {"visibility": ["app"]}}


def _ok_result(summary: str, payload: dict[str, Any]) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=summary)],
        structuredContent=payload,
    )


def _error_result(message: str) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=message)],
        isError=True,
    )


def create_server(data_dir: Path, html_path: Path, web_port: int = DEFAULT_WEB_PORT) -> tuple[FastMCP, WorkdeskStorage]:
    storage = WorkdeskStorage(data_dir)
    runner = GeminiCliRunner(storage)
    mcp = FastMCP("workdesk")

    tool_registry: dict[str, Any] = {}
    web_bridge = LocalWebBridge(
        html_path=html_path,
        tool_registry=tool_registry,
        storage=storage,
        data_dir=data_dir,
        preferred_port=web_port,
    )
    setattr(mcp, "_web_bridge", web_bridge)

    _orig_mcp_tool = mcp.tool

    def _register_tool(*d_args: Any, **d_kwargs: Any) -> Any:
        inner = _orig_mcp_tool(*d_args, **d_kwargs)
        explicit_name = d_kwargs.get("name")

        def _wrap(fn: Any) -> Any:
            tname = str(explicit_name or getattr(fn, "__name__", ""))
            if tname:
                tool_registry[tname] = fn
            return inner(fn)

        return _wrap

    mcp.tool = _register_tool  # type: ignore[assignment]

    @mcp.resource(
        APP_URI,
        name="zywoo工作节点",
        title="zywoo工作节点",
        mime_type="text/html;profile=mcp-app",
        meta={"ui": {"prefersBorder": False}},
    )
    def workdesk_app_html() -> str:
        if not html_path.exists():
            return "<!doctype html><html><body>zywoo工作节点 UI 未构建</body></html>"
        return html_path.read_text(encoding="utf-8")

    # ------------------------------------------------------------------
    # UI Entrypoint Tool
    # ------------------------------------------------------------------
    @mcp.tool(
        name="open_workdesk",
        title="打开 zywoo工作节点",
        description="打开 zywoo工作节点（极简待办流、微信表格自动识别部门重命名归档、原位增量汇总与经验池）。",
        meta=PANE_META,
    )
    def open_workdesk(view: str | None = None, task_id: str | None = None) -> types.CallToolResult:
        snap = storage.get_snapshot()
        snap["requested_view"] = view
        snap["requested_task_id"] = task_id
        active = sum(1 for t in snap["tasks"] if t.get("status") != "done")
        return _ok_result(
            f"zywoo工作节点已打开：进行中 {active} 项，经验池 {len(snap['playbooks'])} 项。",
            snap,
        )

    # ------------------------------------------------------------------
    # Model-Facing Tools
    # ------------------------------------------------------------------
    @mcp.tool(
        name="list_tasks",
        title="列出工作节点任务",
        description="读取 zywoo工作节点中的任务列表，可按 status 过滤（todo/running/review/done）。",
    )
    def list_tasks(status: str | None = None) -> str:
        tasks = storage.list_tasks(status)
        rows = [
            {
                "id": t["id"],
                "title": t["title"],
                "status": t["status"],
                "due_at": t.get("due_at", ""),
                "playbook_id": t.get("playbook_id", ""),
                "workspace_dir": t.get("workspace_dir", ""),
                "master_file": t.get("master_file", ""),
                "pending_nodes": sum(1 for n in t.get("timeline", []) if not n.get("merged")),
                "conflicts": len(t.get("conflicts", [])),
                "updated_at": t.get("updated_at", ""),
            }
            for t in tasks
        ]
        return json.dumps({"tasks": rows, "count": len(rows)}, ensure_ascii=False, indent=2)

    @mcp.tool(
        name="get_task",
        title="读取单条任务及完整时间轴",
        description="按 task_id 读取任务的完整信息，包括按时间排序的 timeline 投递记录、主表路径及已确认冲突决议。",
    )
    def get_task(task_id: str) -> str:
        t = storage.get_task(task_id)
        if t is None:
            return json.dumps({"error": f"Task not found: {task_id}"}, ensure_ascii=False)
        return json.dumps({"task": t}, ensure_ascii=False, indent=2)

    @mcp.tool(
        name="create_task",
        title="新增待办任务",
        description="向 zywoo工作节点添加一条新待办，自动按标题与文件匹配经验池。",
    )
    def create_task(
        title: str,
        notes: str = "",
        inputs: list[str] | None = None,
        playbook_id: str = "",
        workspace_dir: str = "",
        due_at: str = "",
    ) -> str:
        task = storage.create_task(
            title=title,
            note=notes,
            workspace_dir=workspace_dir,
            playbook_id=playbook_id,
            due_at=due_at,
            inputs=inputs,
            auto_match=True,
        )
        return json.dumps({"created": task}, ensure_ascii=False, indent=2)

    @mcp.tool(
        name="complete_task",
        title="标记任务已完成",
        description="将指定 task_id 的任务标记为已完成（done）。",
    )
    def complete_task(task_id: str) -> str:
        try:
            task = storage.complete_task(task_id)
            return json.dumps({"completed": task}, ensure_ascii=False, indent=2)
        except KeyError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @mcp.tool(
        name="start_task_run",
        title="点亮任务处理中状态",
        description="专属会话开始执行任务前调用，立即在工作节点卡片亮起处理中进度线与实时计时。",
    )
    def start_task_run(task_id: str, session_label: str = "") -> str:
        try:
            task = storage.mark_task_running(task_id=task_id, session_label=session_label, ack=True)
            return json.dumps({"running": task}, ensure_ascii=False, indent=2)
        except KeyError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @mcp.tool(
        name="submit_task_for_review",
        title="回写任务汇总结果与待确认冲突",
        description=(
            "AI 完成汇总或经验执行后调用此工具回写结果：传入 task_id、简明摘要 summary（默认用自然段或短列表直接汇报，仅在用户明确要求出表或写 @表格 时输出 Markdown 表格，不堆公式源码）、"
            "主汇总表/产出文件绝对路径列表 artifact_paths、简短增减数字标签 stats_delta（如 '+6 · 共333人' 或纯修改 '±0 · 共333人'），"
            "以及可选待确认异议 conflicts（建议含 desc/option_a/option_b 及 target_name/dept/meta/affected_count/action_tag；"
            "口径统一使用 核减/保留/覆盖/重复跳过/残缺跳过）。"
        ),
    )
    def submit_task_for_review(
        task_id: str,
        summary: str,
        artifact_paths: list[str] | None = None,
        stats_delta: str = "",
        conflicts: list[dict[str, str]] | None = None,
        conversation_id: str | None = None,
    ) -> str:
        try:
            task = storage.submit_task_for_review(
                task_id=task_id,
                summary=summary,
                artifact_paths=artifact_paths,
                stats_delta=stats_delta,
                conflicts=conflicts,
                conversation_id=conversation_id,
            )
            return json.dumps({"submitted": task}, ensure_ascii=False, indent=2)
        except KeyError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)


    @mcp.tool(
        name="lock_field_values",
        title="写入字段级来源保护锁",
        description=(
            "将人工显式更正（human_verified）或规则补全（agent_enriched）的字段写入本地保护锁账本，"
            "防止后续旧分表用空值或旧错值静默覆盖。records 每项含 entity_key、field、value、source。"
        ),
    )
    def lock_field_values(task_id: str, records: list[dict[str, Any]]) -> str:
        try:
            res = storage.lock_field_values(task_id=task_id, records=records)
            return json.dumps(res, ensure_ascii=False, indent=2)
        except KeyError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)


    @mcp.tool(
        name="inspect_master_table",
        title="按当前阶段读取主表视图与校验公式结果",
        description=(
            "按项目当前阶段（L1/L2/L3）的渐进式披露配置读取主汇总表，直接聚合 Excel 校验公式列结果"
            "（空缓存自动兜底复算）并按部门汇总异常，同时核对 human_verified 字段保护锁。"
            "仅当用户发出 P0 显式指令需要操作跨阶段字段时，传 include_all_columns=True。"
        ),
    )
    def inspect_master_table(task_id: str, include_all_columns: bool = False) -> str:
        try:
            res = storage.inspect_master_table(task_id=task_id, include_all_columns=bool(include_all_columns))
            return json.dumps(res, ensure_ascii=False, indent=2)
        except KeyError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @mcp.tool(
        name="validate_table_changes",
        title="写前确定性强检验与保护锁守卫",
        description=(
            "修改主汇总表前调用：校验空值不可覆盖非空、身份证18位校验码与手机号格式、以及 human_verified 保护锁冲突。"
            "返回 approved / auto_blocked（L1静默拦截）/ interrupts（L3阻断拍板）/ warnings。"
        ),
    )
    def validate_table_changes(task_id: str, proposed_changes: list[dict[str, Any]]) -> str:
        try:
            res = storage.validate_table_changes(task_id=task_id, proposed_changes=proposed_changes)
            return json.dumps(res, ensure_ascii=False, indent=2)
        except KeyError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)


    @mcp.tool(
        name="logistics_sync_guests",
        title="从主表同步嘉宾主档到保障台账",
        description="直接将项目主汇总表人员同步至本地 SQLite 保障台账（不限 L1/L3 阶段，自动保护人工已调项）。",
    )
    def logistics_sync_guests(task_id: str) -> str:
        try:
            return json.dumps(storage.sync_logistics_guests(task_id), ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @mcp.tool(
        name="logistics_import_trips",
        title="批量导入航班/车次表格",
        description="由确定性规则引擎从 Excel 批量导入去程/返程航班与车次，不覆盖人工已锁定的黄色项。",
    )
    def logistics_import_trips(task_id: str, excel_path: str) -> str:
        try:
            return json.dumps(storage.import_logistics_trips(task_id, excel_path), ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @mcp.tool(
        name="logistics_upsert",
        title="结构化写入非规范接待信息（标记待过目蓝）",
        description=(
            "将散乱聊天记录或截图整理为规范的 guests/trips/transfers/rooms/meals 记录写入规则库，"
            "自动标记为 agent_pending（蓝色待一键通过），绝不覆盖人工已调的黄色项，并立即返回规则引擎检出的红色冲突。"
        ),
    )
    def logistics_upsert(task_id: str, kind: str, items: list[dict[str, Any]]) -> str:
        try:
            return json.dumps(storage.upsert_logistics_items(task_id, kind, items, actor="agent"), ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @mcp.tool(
        name="logistics_auto_assign",
        title="规则自动粗排住宿或餐桌",
        description="由确定性规则引擎对未分配嘉宾进行粗排（kind='rooms' 按同部门同性别分房，kind='meals' 按同部门分桌），自动绕开人工黄色锁定项。",
    )
    def logistics_auto_assign(
        task_id: str,
        kind: str,
        hotel_name: str = "主酒店",
        room_type: str = "标间",
        meal_date: str = "",
        meal_slot: str = "晚餐",
        capacity: int = 0,
    ) -> str:
        try:
            res = storage.auto_assign_logistics(
                task_id,
                kind,
                hotel_name=hotel_name,
                room_type=room_type,
                meal_date=meal_date,
                meal_slot=meal_slot,
                capacity=capacity,
            )
            return json.dumps(res, ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @mcp.tool(
        name="logistics_get_board",
        title="查询保障台账总览与冲突",
        description="读取当前项目的航班、接送机、住宿、用餐台账，含蓝/黄/红计数与全部规则冲突清单。",
    )
    def logistics_get_board(task_id: str, view: str = "overview") -> str:
        try:
            return json.dumps(storage.get_logistics_board(task_id, view=view), ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @mcp.tool(
        name="logistics_export_excel",
        title="导出派车单/分房表/排桌表 Excel",
        description="将保障台账导出为独立外发 Excel（kind: all/transfers/rooms/meals），不覆盖项目主表。",
    )
    def logistics_export_excel(task_id: str, kind: str = "all") -> str:
        try:
            return json.dumps(storage.export_logistics_excel(task_id, kind=kind), ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @mcp.tool(
        name="list_playbooks",
        title="列出经验池",
        description="列出 zywoo工作节点本地经验池（data/playbooks/*.md）中的所有已沉淀经验。",
    )
    def list_playbooks() -> str:
        pbs = storage.list_playbooks()
        brief = [
            {
                "id": p["id"],
                "name": p["name"],
                "mode": p["mode"],
                "template_path": p.get("template_path", ""),
                "keywords": p.get("keywords", []),
                "updated_at": p.get("updated_at", ""),
            }
            for p in pbs
        ]
        return json.dumps({"playbooks": brief, "count": len(brief)}, ensure_ascii=False, indent=2)

    @mcp.tool(
        name="get_playbook",
        title="读取经验详情",
        description="按 playbook_id 读取完整经验规范（含红线保护、母版路径、操作步骤与验收标准）。",
    )
    def get_playbook(playbook_id: str) -> str:
        pb = storage.get_playbook(playbook_id)
        if pb is None:
            return json.dumps({"error": f"Playbook not found: {playbook_id}"}, ensure_ascii=False)
        return json.dumps({"playbook": pb}, ensure_ascii=False, indent=2)

    @mcp.tool(
        name="save_playbook",
        title="沉淀保存经验到经验池",
        description="将成熟会话的处理经验写入 zywoo工作节点经验池（data/playbooks/*.md）。",
    )
    def save_playbook(
        name: str,
        mode: str = "template_fill",
        template_path: str = "",
        guardrail: str = "",
        input_spec: str = "",
        steps: list[str] | None = None,
        verify_spec: str = "",
        keywords: list[str] | None = None,
        playbook_id: str | None = None,
    ) -> str:
        pb = storage.save_playbook(
            playbook_id=playbook_id,
            name=name,
            mode=mode,
            template_path=template_path,
            guardrail=guardrail,
            input_spec=input_spec,
            steps=steps,
            verify_spec=verify_spec,
            keywords=keywords,
        )
        return json.dumps({"saved_playbook": pb}, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------
    # App-Only Tools (invoked exclusively by the UI)
    # ------------------------------------------------------------------
    @mcp.tool(name="app_get_state", meta=APP_ONLY_META)
    def app_get_state() -> types.CallToolResult:
        return _ok_result("ok", storage.get_snapshot())

    @mcp.tool(name="app_stage_file", meta=APP_ONLY_META)
    def app_stage_file(
        filename: str,
        content_base64: str,
        task_id: str = "",
    ) -> types.CallToolResult:
        try:
            staged = storage.stage_uploaded_file(
                filename=filename,
                content_base64=content_base64,
                task_id=task_id,
            )
            snap = storage.get_snapshot()
            snap["staged_file"] = staged
            return _ok_result("staged", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_unstage_file", meta=APP_ONLY_META)
    def app_unstage_file(stage_path: str) -> types.CallToolResult:
        storage.unstage_uploaded_file(stage_path=stage_path)
        return _ok_result("unstaged", storage.get_snapshot())

    @mcp.tool(name="app_create_task", meta=APP_ONLY_META)
    def app_create_task(
        title: str,
        note: str = "",
        workspace_dir: str = "",
        playbook_id: str = "",
        due_at: str = "",
        start_at: str = "",
        staged_files: list[dict[str, Any]] | None = None,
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
    ) -> types.CallToolResult:
        try:
            task = storage.create_task(
                title=title,
                note=note,
                workspace_dir=workspace_dir,
                playbook_id=playbook_id,
                due_at=due_at,
                start_at=start_at,
                staged_files=staged_files,
                auto_match=not force_quick,
                linked_tables=linked_tables,
                auto_rename_enabled=auto_rename_enabled,
                rename_template=rename_template,
                rename_field_regex=rename_field_regex,
                session_label=session_label,
                linked_todo_id=linked_todo_id,
                original_prompt=original_prompt,
                file_route=file_route,
                force_dedicated=force_dedicated,
                force_quick=force_quick,
                item_type=item_type,
                body=body,
                links=links,
                tags=tags,
                pinned=pinned,
                remind_at=remind_at,
            )
            snap = storage.get_snapshot()
            snap["created_task_id"] = task["id"]
            return _ok_result("created", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_drop_files_to_task", meta=APP_ONLY_META)
    def app_drop_files_to_task(task_id: str, files: list[dict[str, str]]) -> types.CallToolResult:
        try:
            storage.ingest_files_to_task(task_id=task_id, files=files)
            return _ok_result("ingested", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_add_note", meta=APP_ONLY_META)
    def app_add_note(
        task_id: str,
        text: str = "",
        staged_files: list[dict[str, Any]] | None = None,
    ) -> types.CallToolResult:
        try:
            storage.append_to_task(task_id=task_id, text=text, staged_files=staged_files)
            return _ok_result("added_note", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_remove_node", meta=APP_ONLY_META)
    def app_remove_node(task_id: str, node_id: str) -> types.CallToolResult:
        try:
            storage.remove_timeline_node(task_id=task_id, node_id=node_id)
            return _ok_result("removed_node", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_rename_node_dept", meta=APP_ONLY_META)
    def app_rename_node_dept(task_id: str, node_id: str, dept: str) -> types.CallToolResult:
        try:
            storage.rename_node_department(task_id=task_id, node_id=node_id, dept=dept)
            return _ok_result("renamed", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_update_task_meta", meta=APP_ONLY_META)
    def app_update_task_meta(
        task_id: str,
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
    ) -> types.CallToolResult:
        try:
            storage.update_task_meta(
                task_id=task_id,
                title=title,
                workspace_dir=workspace_dir,
                master_file=master_file,
                linked_tables=linked_tables,
                playbook_id=playbook_id,
                start_at=start_at,
                due_at=due_at,
                force_dedicated=force_dedicated,
                auto_rename_enabled=auto_rename_enabled,
                rename_template=rename_template,
                rename_field_regex=rename_field_regex,
                session_label=session_label,
                conversation_id=conversation_id,
                file_route=file_route,
                item_type=item_type,
                body=body,
                links=links,
                tags=tags,
                pinned=pinned,
                remind_at=remind_at,
                reminded=reminded,
                stage_columns=stage_columns,
            )
            return _ok_result("updated", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_set_task_status", meta=APP_ONLY_META)
    def app_set_task_status(task_id: str, status: str) -> types.CallToolResult:
        try:
            storage.set_task_status(task_id=task_id, status=status)
            return _ok_result("status_updated", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_toggle_done", meta=APP_ONLY_META)
    def app_toggle_done(task_id: str) -> types.CallToolResult:
        try:
            storage.toggle_done(task_id=task_id)
            return _ok_result("toggled", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_delete_task", meta=APP_ONLY_META)
    def app_delete_task(task_id: str) -> types.CallToolResult:
        storage.delete_task(task_id=task_id)
        return _ok_result("deleted", storage.get_snapshot())

    @mcp.tool(name="app_ring_doorbell", meta=APP_ONLY_META)
    def app_ring_doorbell(task_id: str, resolution_notes: str = "") -> types.CallToolResult:
        try:
            storage.ring_doorbell(task_id=task_id, extra_resolution_note=resolution_notes)
            return _ok_result("rung", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_prepare_connect", meta=APP_ONLY_META)
    def app_prepare_connect(task_id: str, also_run: bool = False) -> types.CallToolResult:
        try:
            prompt_text = storage.build_connect_doorbell_prompt(task_id=task_id, also_run=also_run)
            snap = storage.get_snapshot()
            snap["connect_prompt"] = prompt_text
            return _ok_result("connect_prepared", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_ring_quick_runner", meta=APP_ONLY_META)
    def app_ring_quick_runner(task_id: str) -> types.CallToolResult:
        try:
            storage.ring_quick_runner(task_id=task_id)
            return _ok_result("quick_rung", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_prepare_connect_quick_runner", meta=APP_ONLY_META)
    def app_prepare_connect_quick_runner() -> types.CallToolResult:
        try:
            prompt_text = storage.build_connect_quick_runner_prompt()
            snap = storage.get_snapshot()
            snap["connect_prompt"] = prompt_text
            return _ok_result("quick_connect_prepared", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_cancel_running", meta=APP_ONLY_META)
    def app_cancel_running(task_id: str) -> types.CallToolResult:
        try:
            storage.cancel_task_running(task_id=task_id)
            return _ok_result("cancelled", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_prepare_dispatch", meta=APP_ONLY_META)
    def app_prepare_dispatch(
        task_id: str,
        resolution_notes: str = "",
        attach_doorbell_loop: bool = True,
    ) -> types.CallToolResult:
        try:
            task = storage.get_task(task_id)
            if task is None:
                return _error_result(f"Task not found: {task_id}")
            prompt_text = storage.build_dispatch_prompt(
                task_id,
                extra_resolution_note=resolution_notes,
                attach_doorbell_loop=attach_doorbell_loop,
            )
            snap = storage.get_snapshot()
            snap["dispatch_prompt"] = prompt_text
            return _ok_result("prepared", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_mark_running", meta=APP_ONLY_META)
    def app_mark_running(task_id: str, conversation_id: str | None = None) -> types.CallToolResult:
        try:
            storage.mark_task_running(task_id=task_id, conversation_id=conversation_id)
            return _ok_result("running", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))





    @mcp.tool(name="app_get_logistics_board", meta=APP_ONLY_META)
    def app_get_logistics_board(task_id: str, view: str = "overview") -> types.CallToolResult:
        try:
            board = storage.get_logistics_board(task_id, view=view)
            return _ok_result("ok", {"logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_sync_logistics_guests", meta=APP_ONLY_META)
    def app_sync_logistics_guests(task_id: str) -> types.CallToolResult:
        try:
            sync_res = storage.sync_logistics_guests(task_id)
            board = storage.get_logistics_board(task_id)
            return _ok_result("synced", {"sync_result": sync_res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_approve_logistics_blue", meta=APP_ONLY_META)
    def app_approve_logistics_blue(task_id: str, kinds: list[str] | None = None) -> types.CallToolResult:
        try:
            res = storage.approve_logistics_blue(task_id, kinds=kinds)
            board = storage.get_logistics_board(task_id)
            return _ok_result("approved", {"approve_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_set_logistics_colors", meta=APP_ONLY_META)
    def app_set_logistics_colors(task_id: str, colors: dict[str, str]) -> types.CallToolResult:
        try:
            saved = storage.set_logistics_colors(task_id, colors)
            return _ok_result("saved", {"colors": saved})
        except Exception as exc:
            return _error_result(str(exc))


    @mcp.tool(name="app_auto_assign_logistics", meta=APP_ONLY_META)
    def app_auto_assign_logistics(
        task_id: str,
        kind: str,
        hotel_name: str = "主酒店",
        room_type: str = "标间",
        meal_date: str = "",
        meal_slot: str = "晚餐",
        capacity: int = 0,
    ) -> types.CallToolResult:
        try:
            res = storage.auto_assign_logistics(
                task_id,
                kind,
                hotel_name=hotel_name,
                room_type=room_type,
                meal_date=meal_date,
                meal_slot=meal_slot,
                capacity=capacity,
            )
            board = storage.get_logistics_board(task_id)
            return _ok_result("assigned", {"assign_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))


    @mcp.tool(name="app_dispatch_logistics_note", meta=APP_ONLY_META)
    def app_dispatch_logistics_note(
        task_id: str,
        focus_tab: str,
        text: str = "",
        staged_files: list[dict[str, Any]] | None = None,
    ) -> types.CallToolResult:
        try:
            focus_map = {
                "trips": (
                    "【保障专属通路 · 行程与接送】请将用户发来的文字/截图/表格规范整理后，直接调用 "
                    "`logistics_upsert(task_id, kind='trips'|'transfers', items=[...])` 入库"
                    "（去程/返程优先按标准 YYYY-MM-DD 填写 trip_date 与标准航班/车次号 transport_no，其余信息写入 remark，时刻与航线可留空由一键补齐从 Worker/12306 统一抓取），"
                    "写入后向用户简明汇报新增/更新了几条记录及是否有冲突。"
                ),
                "rooms": (
                    "【保障专属通路 · 住宿分房】请将用户的住宿/合住/单住/房号要求规范整理后，调用 "
                    "`logistics_upsert(task_id, kind='rooms', items=[...])` 入库（单住需求可配 placeholder 槽），并简明汇报。"
                ),
                "meals": (
                    "【保障专属通路 · 用餐排桌】请将用户的用餐/排桌/忌口要求规范整理后，调用 "
                    "`logistics_upsert(task_id, kind='meals', items=[...])` 入库（预留空位可配 placeholder 槽），并简明汇报。"
                ),
            }
            hint = focus_map.get(str(focus_tab or "").strip(), focus_map["trips"])
            clean_txt = (text or "").strip()
            if clean_txt or staged_files:
                storage.append_to_task(
                    task_id=task_id,
                    text=clean_txt,
                    staged_files=staged_files,
                )
            rung_online = False
            prompt_text = ""
            if storage.get_doorbell_status(task_id)["online"]:
                storage.ring_doorbell(task_id=task_id, extra_resolution_note=hint)
                rung_online = True
            else:
                prompt_text = storage.build_dispatch_prompt(
                    task_id,
                    extra_resolution_note=hint,
                    attach_doorbell_loop=True,
                )
            snap = storage.get_snapshot()
            snap["rung_online"] = rung_online
            snap["dispatch_prompt"] = prompt_text
            return _ok_result("dispatched", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_export_logistics_excel", meta=APP_ONLY_META)
    def app_export_logistics_excel(task_id: str, kind: str = "all") -> types.CallToolResult:
        try:
            res = storage.export_logistics_excel(task_id, kind=kind)
            return _ok_result("exported", res)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_human_update_logistics", meta=APP_ONLY_META)
    def app_human_update_logistics(task_id: str, kind: str, items: list[dict[str, Any]]) -> types.CallToolResult:
        try:
            res = storage.upsert_logistics_items(task_id, kind, items, actor="human")
            board = storage.get_logistics_board(task_id)
            return _ok_result("updated", {"update_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_sync_trips_from_master", meta=APP_ONLY_META)
    def app_sync_trips_from_master(
        task_id: str,
        column_map: dict[str, str] | None = None,
    ) -> types.CallToolResult:
        try:
            res = storage.sync_logistics_trips_from_master(task_id, column_map=column_map)
            board = storage.get_logistics_board(task_id)
            return _ok_result("synced_trips", {"sync_trips_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_apply_flight_templates", meta=APP_ONLY_META)
    def app_apply_flight_templates(
        task_id: str,
        fetch_remote: bool = True,
        nocache: bool = False,
    ) -> types.CallToolResult:
        try:
            res = storage.apply_logistics_flight_templates(
                task_id,
                fetch_remote=fetch_remote,
                nocache=nocache,
            )
            board = storage.get_logistics_board(task_id)
            return _ok_result("applied", {"template_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_save_flight_worker_config", meta=APP_ONLY_META)
    def app_save_flight_worker_config(
        task_id: str = "",
        worker_url: str = "",
        worker_token: str = "__KEEP__",
        proxy_url: str = "http://127.0.0.1:10808",
        enable_12306: bool = True,
        insecure_ssl: bool = True,
        train_worker_url: str | None = None,
        train_worker_token: str = "__KEEP__",
    ) -> types.CallToolResult:
        try:
            cfg = storage.save_logistics_worker_config(
                worker_url=worker_url,
                worker_token=worker_token,
                proxy_url=proxy_url,
                enable_12306=enable_12306,
                insecure_ssl=insecure_ssl,
                train_worker_url=train_worker_url,
                train_worker_token=train_worker_token,
            )
            payload: dict[str, Any] = {"worker_config": cfg}
            if task_id:
                payload["logistics_board"] = storage.get_logistics_board(task_id)
            return _ok_result("worker_config_saved", payload)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_test_flight_worker", meta=APP_ONLY_META)
    def app_test_flight_worker(
        worker_url: str | None = None,
        worker_token: str | None = None,
        proxy_url: str | None = None,
        insecure_ssl: bool | None = None,
        kind: str = "flight",
    ) -> types.CallToolResult:
        try:
            health = storage.test_logistics_worker(
                worker_url=worker_url,
                worker_token=worker_token,
                proxy_url=proxy_url,
                insecure_ssl=insecure_ssl,
                kind=kind,
            )
            return _ok_result("worker_ok", {"health": health})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_select_flight_segment", meta=APP_ONLY_META)
    def app_select_flight_segment(
        task_id: str,
        transport_no: str,
        dep_station: str,
        arr_station: str,
        dep_time: str,
        arr_time: str,
    ) -> types.CallToolResult:
        try:
            res = storage.select_logistics_flight_segment(
                task_id=task_id,
                transport_no=transport_no,
                dep_station=dep_station,
                arr_station=arr_station,
                dep_time=dep_time,
                arr_time=arr_time,
            )
            payload: dict[str, Any] = {"segment_result": res}
            if task_id:
                payload["logistics_board"] = storage.get_logistics_board(task_id)
            return _ok_result("flight_segment_selected", payload)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_refresh_cached_flight", meta=APP_ONLY_META)
    def app_refresh_cached_flight(
        task_id: str,
        transport_no: str,
        trip_date: str = "",
    ) -> types.CallToolResult:
        try:
            res = storage.refresh_logistics_cached_flight(
                task_id=task_id,
                transport_no=transport_no,
                trip_date=trip_date,
            )
            payload: dict[str, Any] = {"refresh_result": res}
            if task_id:
                payload["logistics_board"] = storage.get_logistics_board(task_id)
            return _ok_result("cached_flight_refreshed", payload)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_update_guest_attendance", meta=APP_ONLY_META)
    def app_update_guest_attendance(
        task_id: str,
        guest_id: str,
        attendance_status: str,
        release_assignments: bool = False,
    ) -> types.CallToolResult:
        try:
            res = storage.update_logistics_guest_attendance(
                task_id,
                guest_id,
                attendance_status,
                release_assignments=release_assignments,
            )
            board = storage.get_logistics_board(task_id)
            return _ok_result("attendance_updated", {"attendance_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_sync_master_live", meta=APP_ONLY_META)
    def app_sync_master_live(
        task_id: str,
        force: bool = False,
        allow_mass_change: bool = False,
    ) -> types.CallToolResult:
        try:
            sync_info = storage.check_and_sync_master(
                task_id,
                force=bool(force),
                allow_mass_change=bool(allow_mass_change),
            )
            payload: dict[str, Any] = {"sync_info": sync_info}
            if sync_info.get("changed") or sync_info.get("blocked") or sync_info.get("warning") or force or allow_mass_change:
                payload["logistics_board"] = storage.logistics.get_board(task_id)
                payload["task"] = storage.get_task(task_id)
            return _ok_result("master_live_checked", payload)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_resolve_sync_alert", meta=APP_ONLY_META)
    def app_resolve_sync_alert(
        task_id: str,
        alert_id: str,
        note: str = "",
    ) -> types.CallToolResult:
        try:
            res = storage.resolve_logistics_sync_alert(task_id, alert_id, note=note)
            board = storage.get_logistics_board(task_id)
            return _ok_result("sync_alert_resolved", {"resolve_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_resolve_backfill", meta=APP_ONLY_META)
    def app_resolve_backfill(
        task_id: str,
        item_id: str,
    ) -> types.CallToolResult:
        try:
            res = storage.resolve_logistics_backfill(task_id, item_id)
            board = storage.get_logistics_board(task_id)
            return _ok_result("backfill_resolved", {"resolve_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_archive_logistics_guests", meta=APP_ONLY_META)
    def app_archive_logistics_guests(
        task_id: str,
        guest_ids: list[str],
    ) -> types.CallToolResult:
        try:
            res = storage.archive_logistics_guests(task_id, guest_ids)
            board = storage.get_logistics_board(task_id)
            return _ok_result("guests_archived", {"archive_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_save_hotels_config", meta=APP_ONLY_META)
    def app_save_hotels_config(
        task_id: str,
        hotels_config: list[dict[str, Any]],
        sync_rooms: bool = True,
    ) -> types.CallToolResult:
        try:
            res = storage.save_logistics_hotels_config(task_id, hotels_config, sync_rooms=sync_rooms)
            board = storage.get_logistics_board(task_id)
            return _ok_result("hotels_saved", {"hotels_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_logistics_room_action", meta=APP_ONLY_META)
    def app_logistics_room_action(
        task_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> types.CallToolResult:
        try:
            res = storage.logistics_room_action(task_id, action, payload=payload)
            board = storage.get_logistics_board(task_id)
            return _ok_result("room_updated", {"action_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_logistics_transfer_action", meta=APP_ONLY_META)
    def app_logistics_transfer_action(
        task_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> types.CallToolResult:
        try:
            res = storage.logistics_transfer_action(task_id, action, payload=payload)
            board = storage.get_logistics_board(task_id)
            return _ok_result("transfer_updated", {"action_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_logistics_report_action", meta=APP_ONLY_META)
    def app_logistics_report_action(
        task_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> types.CallToolResult:
        try:
            res = storage.logistics_report_action(task_id, action, payload=payload)
            board = storage.get_logistics_board(task_id)
            return _ok_result("report_updated", {"action_result": res, "logistics_board": board})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_clean_dirty_trips_with_agy", meta=APP_ONLY_META)
    def app_clean_dirty_trips_with_agy(task_id: str) -> types.CallToolResult:
        try:
            board = storage.get_logistics_board(task_id)
            g_map = {g["guest_id"]: g for g in board.get("guests", [])}
            dirty = [
                tr for tr in board.get("trips", [])
                if tr.get("parse_status") == "dirty" and tr.get("raw_text")
            ]
            if not dirty:
                return _ok_result("none_dirty", {"dirty_count": 0})
            lines = [
                "【行程残余非规范项清洗（不动原表）】以下仅列出 Python 正则未能拆解的少数原始行程文本。",
                "请逐条拆解出 trip_date（YYYY-MM-DD 或 MM-DD）、transport_no（航班号/车次）、trip_time（HH:MM）、route（出发-到达）、remark（备注），",
                "然后直接调用 `logistics_upsert(task_id, kind='trips', items=[...])` 回写入库（每条务必带上对应的 trip_id、guest_id、direction），严禁修改原 Excel 主表：",
            ]
            for tr in dirty[:60]:
                g = g_map.get(tr["guest_id"], {})
                dir_cn = "返程" if tr.get("direction") == "departure" else "去程"
                lines.append(
                    f"- trip_id={tr['trip_id']} | guest_id={tr['guest_id']} | {g.get('name', '')}({g.get('dept', '')}) | {dir_cn} | 原文：{tr.get('raw_text', '')}"
                )
            hint = "\n".join(lines)
            rung_online = False
            prompt_text = ""
            if storage.get_doorbell_status(task_id)["online"]:
                storage.ring_doorbell(task_id=task_id, extra_resolution_note=hint)
                rung_online = True
            else:
                prompt_text = storage.build_dispatch_prompt(
                    task_id,
                    extra_resolution_note=hint,
                    attach_doorbell_loop=True,
                )
            snap = storage.get_snapshot()
            snap["rung_online"] = rung_online
            snap["dispatch_prompt"] = prompt_text
            snap["dirty_count"] = len(dirty)
            return _ok_result("dispatched_clean", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_unlock_field", meta=APP_ONLY_META)
    def app_unlock_field(task_id: str, entity_key: str, field: str) -> types.CallToolResult:
        try:
            res = storage.unlock_field_value(task_id=task_id, entity_key=entity_key, field=field)
            snap = storage.get_snapshot()
            snap["unlock_result"] = res
            return _ok_result("unlocked", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_detect_stage_columns", meta=APP_ONLY_META)
    def app_detect_stage_columns(task_id: str) -> types.CallToolResult:
        try:
            res = storage.detect_stage_columns(task_id=task_id, save=True)
            snap = storage.get_snapshot()
            snap["detected_stage_columns"] = res
            return _ok_result("detected", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_switch_project_stage", meta=APP_ONLY_META)
    def app_switch_project_stage(
        task_id: str,
        stage: str,
        spawn_new_session: bool = False,
    ) -> types.CallToolResult:
        try:
            res = storage.switch_project_stage(
                task_id=task_id,
                target_stage=stage,
                spawn_new_session=bool(spawn_new_session),
            )
            snap = storage.get_snapshot()
            snap["stage_switch"] = res
            return _ok_result("switched", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_resolve_conflicts", meta=APP_ONLY_META)
    def app_resolve_conflicts(
        task_id: str,
        resolutions: list[dict[str, str]],
        ring_if_online: bool = True,
    ) -> types.CallToolResult:
        try:
            task, res_text = storage.resolve_conflicts(task_id=task_id, resolutions=resolutions)
            prompt_text = ""
            rung_online = False
            if res_text and ring_if_online:
                if storage.get_engine_mode() == "gemini_cli":
                    runner.start_task(task_id, extra_resolution_note=res_text)
                    rung_online = True
                elif storage.get_doorbell_status(task_id)["online"]:
                    storage.ring_doorbell(task_id=task_id, extra_resolution_note=res_text)
                    rung_online = True
                else:
                    prompt_text = storage.build_dispatch_prompt(
                        task_id,
                        extra_resolution_note=res_text,
                        attach_doorbell_loop=True,
                    )
            elif res_text:
                prompt_text = storage.build_dispatch_prompt(
                    task_id,
                    extra_resolution_note=res_text,
                    attach_doorbell_loop=True,
                )
            snap = storage.get_snapshot()
            snap["dispatch_prompt"] = prompt_text
            snap["rung_online"] = rung_online
            return _ok_result("resolved", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_set_engine_mode", meta=APP_ONLY_META)
    def app_set_engine_mode(mode: str) -> types.CallToolResult:
        try:
            storage.set_engine_mode(mode)
            return _ok_result("engine_updated", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_run_gemini_task", meta=APP_ONLY_META)
    def app_run_gemini_task(task_id: str, resolution_notes: str = "") -> types.CallToolResult:
        try:
            runner.start_task(task_id, extra_resolution_note=resolution_notes)
            return _ok_result("gemini_started", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_open_gemini_terminal", meta=APP_ONLY_META)
    def app_open_gemini_terminal(task_id: str = "") -> types.CallToolResult:
        try:
            info = runner.open_interactive_terminal(task_id)
            return _ok_result("terminal_opened", info)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_save_playbook", meta=APP_ONLY_META)
    def app_save_playbook(
        name: str,
        mode: str = "template_fill",
        template_path: str = "",
        guardrail: str = "",
        input_spec: str = "",
        steps: list[str] | None = None,
        verify_spec: str = "",
        keywords: list[str] | None = None,
        playbook_id: str | None = None,
    ) -> types.CallToolResult:
        try:
            storage.save_playbook(
                playbook_id=playbook_id,
                name=name,
                mode=mode,
                template_path=template_path,
                guardrail=guardrail,
                input_spec=input_spec,
                steps=steps,
                verify_spec=verify_spec,
                keywords=keywords,
            )
            return _ok_result("saved_playbook", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_delete_playbook", meta=APP_ONLY_META)
    def app_delete_playbook(playbook_id: str) -> types.CallToolResult:
        storage.delete_playbook(playbook_id=playbook_id)
        return _ok_result("deleted_playbook", storage.get_snapshot())

    @mcp.tool(name="app_scan_workspace_tables", meta=APP_ONLY_META)
    def app_scan_workspace_tables(workspace_dir: str) -> types.CallToolResult:
        try:
            tables = storage.scan_workspace_tables(workspace_dir)
            return _ok_result("scanned", {"tables": tables})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_list_snapshots", meta=APP_ONLY_META)
    def app_list_snapshots(task_id: str) -> types.CallToolResult:
        try:
            snapshots = storage.list_task_snapshots(task_id)
            return _ok_result("snapshots", {"task_id": task_id, "snapshots": snapshots})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_rollback_snapshot", meta=APP_ONLY_META)
    def app_rollback_snapshot(task_id: str, snapshot_path: str, target_path: str = "") -> types.CallToolResult:
        try:
            res = storage.rollback_task_snapshot(task_id=task_id, snapshot_path=snapshot_path, target_path=target_path)
            snap = storage.get_snapshot()
            snap["rollback_result"] = res
            snap["snapshots"] = storage.list_task_snapshots(task_id)
            return _ok_result("rolled_back", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_save_template", meta=APP_ONLY_META)
    def app_save_template(name: str, content: str, template_id: str = "") -> types.CallToolResult:
        try:
            storage.save_template(name=name, content=content, template_id=template_id or None)
            return _ok_result("saved_template", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_delete_template", meta=APP_ONLY_META)
    def app_delete_template(template_id: str) -> types.CallToolResult:
        storage.delete_template(template_id=template_id)
        return _ok_result("deleted_template", storage.get_snapshot())

    @mcp.tool(name="app_save_optimizer_settings", meta=APP_ONLY_META)
    def app_save_optimizer_settings(
        base_url: str,
        api_key: str = "",
        model: str = "",
        clear_api_key: bool = False,
        system_prompt: str | None = None,
    ) -> types.CallToolResult:
        try:
            storage.save_prompt_optimizer_config(
                base_url=base_url,
                api_key=api_key,
                model=model,
                clear_api_key=clear_api_key,
                system_prompt=system_prompt,
            )
            return _ok_result("optimizer_saved", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_test_optimizer_connection", meta=APP_ONLY_META)
    def app_test_optimizer_connection(
        base_url: str = "",
        api_key: str = "",
        model: str = "",
    ) -> types.CallToolResult:
        res = storage.test_prompt_optimizer_connection(
            base_url=base_url,
            api_key=api_key,
            model=model,
        )
        return _ok_result("tested", res)

    @mcp.tool(name="app_optimize_prompt", meta=APP_ONLY_META)
    def app_optimize_prompt(text: str, context_hint: str = "") -> types.CallToolResult:
        try:
            res = storage.optimize_prompt(text=text, context_hint=context_hint)
            return _ok_result("optimized", res)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_preview_rename", meta=APP_ONLY_META)
    def app_preview_rename(
        template: str,
        project_title: str = "",
        sample_dept: str = "公益三部一局",
        orig_name: str = "报名表.xlsx",
    ) -> types.CallToolResult:
        stem, missing = render_rename_template(
            template,
            field_values={"部门": sample_dept},
            orig_name=orig_name,
            project_title=project_title,
        )
        ext = Path(orig_name).suffix or ".xlsx"
        return _ok_result("preview", {"preview_name": f"{stem}{ext}", "missing": missing})

    @mcp.tool(name="app_open_local_path", meta=APP_ONLY_META)
    def app_open_local_path(path: str, reveal: bool = False) -> types.CallToolResult:
        try:
            target = storage.resolve_allowed_local_path(path)
            if sys.platform == "win32":
                if reveal and target.is_file():
                    subprocess.Popen(["explorer", "/select,", str(target)])
                else:
                    os.startfile(str(target))
            elif sys.platform == "darwin":
                cmd = ["open", "-R", str(target)] if (reveal and target.is_file()) else ["open", str(target)]
                subprocess.Popen(cmd)
            else:
                open_target = str(target.parent) if (reveal and target.is_file()) else str(target)
                subprocess.Popen(["xdg-open", open_target])
            return _ok_result("opened", {"opened_path": str(target), "reveal": bool(reveal)})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_snooze_reminder", meta=APP_ONLY_META)
    def app_snooze_reminder(task_id: str, minutes: int = 15) -> types.CallToolResult:
        try:
            storage.snooze_reminder(task_id=task_id, minutes=minutes)
            return _ok_result("snoozed", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_dismiss_reminder", meta=APP_ONLY_META)
    def app_dismiss_reminder(task_id: str) -> types.CallToolResult:
        try:
            storage.dismiss_reminder(task_id=task_id)
            return _ok_result("dismissed", storage.get_snapshot())
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_test_reminder_toast", meta=APP_ONLY_META)
    def app_test_reminder_toast(
        title: str = "载物随笔 · 提醒测试",
        body: str = "Windows 右下角弹窗提醒已正常工作",
    ) -> types.CallToolResult:
        res = send_windows_toast(title=title, body=body)
        return _ok_result("toast_tested", res)

    @mcp.tool(name="app_open_external_url", meta=APP_ONLY_META)
    def app_open_external_url(url: str) -> types.CallToolResult:
        clean = (url or "").strip()
        if not clean.lower().startswith(("http://", "https://")):
            return _error_result("仅支持打开 http:// 或 https:// 网页链接")
        try:
            webbrowser.open(clean, new=2)
            return _ok_result("url_opened", {"url": clean})
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_spawn_ai_discussion", meta=APP_ONLY_META)
    def app_spawn_ai_discussion(
        task_id: str,
        model: str = DEFAULT_DISCUSSION_MODEL,
    ) -> types.CallToolResult:
        try:
            res = storage.spawn_ai_discussion(task_id=task_id, model=model)
            snap = storage.get_snapshot()
            snap["spawn_result"] = res
            return _ok_result("spawned", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_pick_project_files", meta=APP_ONLY_META)
    def app_pick_project_files(task_id: str) -> types.CallToolResult:
        init_dir = storage.resolve_project_initial_dir(task_id)
        if not init_dir:
            return _ok_result("fallback", {"ok": False, "fallback_browser": True, "staged_files": [], "errors": []})
        task = storage.get_task(task_id) or {}
        title_str = f"选择分表文件 - {task.get('title', '')}".strip(" -")
        ok, paths, err = _open_native_file_dialog(init_dir, title=title_str)
        if not ok:
            return _ok_result("fallback", {"ok": False, "fallback_browser": True, "error": err, "staged_files": [], "errors": []})

        staged_files: list[dict[str, Any]] = []
        errors: list[str] = []
        for p in paths:
            try:
                staged_files.append(storage.stage_local_file(p, task_id=task_id))
            except Exception as exc:
                errors.append(f"{Path(p).name}: {exc}")
        return _ok_result(
            "picked",
            {
                "ok": True,
                "fallback_browser": False,
                "initial_dir": init_dir,
                "staged_files": staged_files,
                "errors": errors,
            },
        )

    @mcp.tool(name="app_open_local_web", meta=APP_ONLY_META)
    def app_open_local_web(project_id: str = "", subtab: str = "") -> types.CallToolResult:
        url = web_bridge.open_in_browser(
            project_id=str(project_id or "").strip(),
            subtab=str(subtab or "").strip(),
        )
        return _ok_result(
            f"已在本地浏览器打开：{url}",
            {"ok": True, "url": url, "port": web_bridge.port},
        )

    @mcp.tool(name="app_save_lan_access", meta=APP_ONLY_META)
    def app_save_lan_access(
        enabled: bool | None = None,
        accounts_json: str = "",
    ) -> types.CallToolResult:
        try:
            accs: list[dict[str, Any]] | None = None
            if accounts_json:
                parsed = json.loads(accounts_json)
                if not isinstance(parsed, list):
                    return _error_result("accounts_json 必须为数组")
                accs = parsed
            cfg = storage.save_lan_access_config(enabled=enabled, accounts=accs)
            try:
                web_bridge.reconfigure_bind(bool(cfg.get("enabled", False)))
            except Exception:
                pass
            snap = storage.get_snapshot()
            snap["lan_runtime"] = {
                "enabled": bool(cfg.get("enabled", False)),
                "bind_host": web_bridge.bind_host,
                "port": web_bridge.port,
                "lan_urls": web_bridge.get_lan_urls(),
            }
            return _ok_result("局域网共享与权限配置已保存", snap)
        except Exception as exc:
            return _error_result(str(exc))

    @mcp.tool(name="app_get_lan_runtime", meta=APP_ONLY_META)
    def app_get_lan_runtime() -> types.CallToolResult:
        if not web_bridge.port:
            try:
                web_bridge.start()
            except Exception:
                pass
        return _ok_result(
            "ok",
            {
                "lan_runtime": {
                    "enabled": web_bridge.is_lan_enabled(),
                    "bind_host": web_bridge.bind_host,
                    "port": web_bridge.port,
                    "lan_urls": web_bridge.get_lan_urls(),
                }
            },
        )

    return mcp, storage


def _open_native_file_dialog(initial_dir: str, title: str = "选择分表文件") -> tuple[bool, list[str], str]:
    """Launch an isolated topmost native file picker locked to initial_dir (cross-platform stdlib tkinter)."""
    script = (
        "import json, sys, tkinter as tk\n"
        "from tkinter import filedialog\n"
        "cfg = json.loads(sys.stdin.read())\n"
        "root = tk.Tk()\n"
        "root.withdraw()\n"
        "try:\n"
        "    root.attributes('-topmost', True)\n"
        "except Exception:\n"
        "    pass\n"
        "root.update()\n"
        "paths = filedialog.askopenfilenames(\n"
        "    parent=root,\n"
        "    initialdir=cfg['initialdir'],\n"
        "    title=cfg['title'],\n"
        "    filetypes=[\n"
        "        ('常用办公文件', '*.xlsx *.xlsm *.xls *.csv *.docx *.doc *.pdf *.txt'),\n"
        "        ('所有文件', '*.*'),\n"
        "    ],\n"
        ")\n"
        "root.destroy()\n"
        "print(json.dumps(list(paths) if paths else [], ensure_ascii=False))\n"
    )
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    payload = json.dumps({"initialdir": os.path.normpath(initial_dir), "title": title}, ensure_ascii=False)
    try:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            [sys.executable, "-c", script],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
            env=env,
            creationflags=creation_flags,
        )
        if res.returncode != 0:
            return False, [], (res.stderr or f"exit={res.returncode}").strip()[:200]
        raw_out = (res.stdout or "").strip()
        lines = [ln.strip() for ln in raw_out.splitlines() if ln.strip()]
        picked = json.loads(lines[-1]) if lines else []
        if not isinstance(picked, list):
            return False, [], "invalid picker output"
        return True, [str(x) for x in picked if str(x).strip()], ""
    except Exception as exc:
        return False, [], str(exc)[:200]


def _start_reminder_daemon(storage: WorkdeskStorage, interval_sec: float = 15.0) -> None:
    def _loop() -> None:
        time.sleep(2.0)
        while True:
            try:
                due_list = storage.scan_and_mark_due_reminders()
                for item in due_list:
                    title = str(item.get("title") or "载物随笔提醒").strip()
                    body = str(item.get("body") or f"定于 {str(item.get('remind_at') or '').replace('T', ' ')} 提醒").strip()
                    send_windows_toast(title=f"载物随笔 · {title[:40]}", body=body[:160])
            except Exception:
                pass
            time.sleep(interval_sec)

    t = threading.Thread(target=_loop, name="zywoo-reminder-watcher", daemon=True)
    t.start()


def main() -> None:
    root_dir = SERVER_DIR.parent
    parser = argparse.ArgumentParser(description="zywoo工作节点 MCP App Server")
    parser.add_argument("--data-dir", type=Path, default=root_dir / "data")
    parser.add_argument("--html-path", type=Path, default=root_dir / "dist" / "app.html")
    parser.add_argument("--web-port", type=int, default=int(os.environ.get("ZYWOO_WEB_PORT") or DEFAULT_WEB_PORT), help="本地全屏网页工作台监听端口（仅 127.0.0.1）")
    parser.add_argument("--web-only", action="store_true", help="仅启动本地全屏网页工作台（不启动 MCP stdio）")
    parser.add_argument("--no-open", action="store_true", help="配合 --web-only 使用，启动时不自动打开浏览器")
    args = parser.parse_args()

    mcp, storage = create_server(args.data_dir, args.html_path, web_port=args.web_port)
    _start_reminder_daemon(storage)
    web_bridge: LocalWebBridge | None = getattr(mcp, "_web_bridge", None)

    if args.web_only:
        assert web_bridge is not None
        url = web_bridge.start()
        print(f"[zywoo工作节点] 本地全屏工作台已启动：{url}", flush=True)
        print(f"[zywoo工作节点] 共享本地数据目录：{args.data_dir.resolve()}", flush=True)
        print("[zywoo工作节点] 按 Ctrl+C 停止服务（关闭窗口即退出）", flush=True)
        if not args.no_open:
            web_bridge.open_in_browser()
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass
        finally:
            web_bridge.stop()
        return

    if web_bridge is not None:
        try:
            web_bridge.start()
        except Exception:
            pass
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
