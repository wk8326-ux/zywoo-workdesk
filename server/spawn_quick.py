"""Launch an independent conversation for a one-off quick task (zywoo工作节点 v0.5).

Reads pre-staged `data/quick_prompts/<task_id>.json`, invokes the local Antigravity
`ConversationService/CreateConversation` HTTP API using active LS environment tokens,
marks the task running with the spawned conversation ID, and cleans up the prompt file.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import urllib.request

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from storage import WorkdeskStorage  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="zywoo工作节点 一次性快办会话启动器")
    parser.add_argument("--task-id", required=True, help="一次性任务 ID")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=SERVER_DIR.parent / "data",
        help="工作节点数据目录",
    )
    args = parser.parse_args()

    task_id = args.task_id.strip()
    data_dir = args.data_dir.resolve()
    prompt_file = data_dir / "quick_prompts" / f"{task_id}.json"
    if not prompt_file.exists():
        print(f"ERROR: quick prompt not found: {prompt_file}", file=sys.stderr)
        sys.exit(1)

    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not addr or not csrf:
        print("ERROR: ANTIGRAVITY_LS_ADDRESS or ANTIGRAVITY_CSRF_TOKEN is missing.", file=sys.stderr)
        sys.exit(1)

    payload = json.loads(prompt_file.read_text(encoding="utf-8"))
    title = str(payload.get("title") or f"快办 {task_id}")[:60]
    prompt_text = str(payload.get("prompt") or "").strip()
    if not prompt_text:
        print(f"ERROR: empty prompt in {prompt_file}", file=sys.stderr)
        sys.exit(1)

    body: dict = {
        "title": title,
        "tags": ["zywoo-quick"],
        "prompt": [{"text": prompt_text}],
    }
    proj = os.environ.get("ANTIGRAVITY_PROJECT_ID", "").strip()
    if proj:
        body["projectId"] = proj

    req = urllib.request.Request(
        f"http://{addr}/product.v1.ConversationService/CreateConversation",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        res_data = json.loads(resp.read().decode("utf-8"))
        conv = res_data.get("conversation") or {}
        conv_id = str(conv.get("id") or "").strip()

    storage = WorkdeskStorage(data_dir)
    storage.mark_task_running(task_id=task_id, conversation_id=conv_id or None)

    try:
        prompt_file.unlink(missing_ok=True)
    except OSError:
        pass

    print(f"SPAWNED_CONVERSATION_ID={conv_id}")


if __name__ == "__main__":
    main()
