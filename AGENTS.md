# zywoo工作节点 — 本地数据与 Agent 协作契约 (v0.3)

本项目是本地优先的极简个人工作节点（Antigravity MCP App 插件），所有数据以纯本地 UTF-8 文件保存在 `data/` 目录下。

## 目录结构

- `server/storage.py`：原子写入（临时文件 + `os.replace`）、v1/v2 → v3 无损迁移、Excel `部门` 列极速 XML 解析自动重命名引擎，以及中文排期排序与门铃触发写入。
- `server/doorbell.py`：零 Token 专属会话本地门铃脚本（每 4 秒本地心跳、每 0.5 秒检查触发信号，收到唤醒后打印指令并正常退出以拉起所属原生会话）。
- `server/main.py`：FastMCP 服务入口（暴露模型协作工具含 `start_task_run` 与 `app_*` 前端专属工具）。
- `ui/` & `dist/app.html`：单文件自包含 MCP App 前端（哑光石墨黑 + 琥珀微点缀 + 纸墨浅色一键切换，自适应侧栏与移动端）。
- `data/tasks.json`：任务主库（Schema v3：单流 `todo` / `running` / `review` / `done` + 按时间排序的 `timeline` 节点流 + `conflicts` 异议拍板）。
- `<workspace_dir>/已收分表/`（未绑定工作目录时默认落入 `data/inbox/<task_id>/已收分表/`）：拖入表格按 `<部门><YYMMDDHHMM>.xlsx` 自动重命名归档目录，保持外层工作目录仅留唯一主汇总表。
- `data/playbooks/*.md`：可复用经验池（YAML Frontmatter + 分段 Markdown）。

## 推荐协作方式

- **在 Antigravity 会话内**：优先调用 `workdesk_workdesk` MCP 工具（`open_workdesk`、`list_tasks`、`get_task`、`create_task`、`complete_task`、`submit_task_for_review`、`list_playbooks`、`get_playbook`、`save_playbook`）。
- **外部脚本 / 终端 Agent**：可直接读写 `data/tasks.json` 和 `data/playbooks/*.md`，请使用临时文件 + `os.replace` 原子写入。

## 任务状态与时间轴模型

- **单流状态**：`todo`（进行中 / 有新增待汇总节点） → `running`（后台会话处理中） → `review`（已回写变更账单或待确认冲突） → `done`（勾选完成归入底部折叠区，随时可反勾选恢复）。
- **时间轴节点（`timeline`）**：每条投递记录包含精确时间戳 `created_at`、`time_label`（`MM-DD HH:mm`）、`merged`（是否已合并入主表），支持 `file`（含自动识别的 `dept`、`row_count`、`needs_dept`）与 `note`（补充文字说明）。

## UI 视觉与交互规范

- 所有涉及前端界面的调整与新增组件，必须先查阅并严格遵守 [UI_DESIGN_PRINCIPLES.md](docs/UI_DESIGN_PRINCIPLES.md)。
- **防回归硬约束**：新建输入域须接入 `data-resize-key` 高度持久化；同排图标按钮严格保持框体一致（零特例硬边框）；侧栏收放与主题切换必须在原 DOM 上切类保留真动效，且不得重建正在编辑中的随笔节点。
- **快捷任务微调规范**：拼装快捷任务微调提示词时，严禁重喂 `merged=True` 的旧指令，必须基于上一轮产物路径或 `ai_summary` 执行增量修改。
