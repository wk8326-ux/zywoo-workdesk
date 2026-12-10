"""Unit tests for zywoo-workdesk modular storage, Outbox queue, HITL persistence & locks."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

import doorbell  # noqa: E402
from dispatch.agy_adapter import QUICK_RUNNER_ID, enqueue_trigger  # noqa: E402
from storage import WorkdeskStorage  # noqa: E402
from store.file_lock import _atomic_write_json  # noqa: E402


class WorkdeskCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name) / "data"
        self.storage = WorkdeskStorage(self.data_dir)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _make_online_doorbell(self, task_id: str, conv_id: str = "conv_1") -> None:
        _atomic_write_json(
            self.storage.doorbells_dir / f"{task_id}.json",
            {
                "task_id": task_id,
                "instance_id": "inst_test",
                "pid": 99999,
                "conversation_id": conv_id,
                "heartbeat_at": "2026-12-08T05:00:00+08:00",
                "heartbeat_ts": time.time(),
            },
        )

    def test_outbox_fifo_no_overwrite_and_doorbell_pop(self) -> None:
        t = self.storage.create_task(title="测试项目", workspace_dir=str(self.tmp.name))
        tid = t["id"]
        self._make_online_doorbell(tid)

        r1 = self.storage.ring_doorbell(tid, extra_resolution_note="第一条")
        self.assertEqual(r1["status"], "running")
        self.assertEqual(r1["dispatch_ack"], "queued")

        time.sleep(0.01)
        self.storage.ring_doorbell(tid, extra_resolution_note="第二条")

        p1 = doorbell._pop_next_trigger(self.storage.triggers_dir, tid)
        p2 = doorbell._pop_next_trigger(self.storage.triggers_dir, tid)
        p3 = doorbell._pop_next_trigger(self.storage.triggers_dir, tid)
        self.assertIsNotNone(p1)
        self.assertIsNotNone(p2)
        self.assertIsNone(p3)
        self.assertIn("第一条", p1["prompt"])
        self.assertIn("第二条", p2["prompt"])

    def test_quick_runner_cancel_recalls_queued_trigger_and_batch_count(self) -> None:
        t1 = self.storage.create_task(title="快办一", note="整理一下", force_quick=True)
        t2 = self.storage.create_task(title="快办二", note="再整理一下", force_quick=True)
        self._make_online_doorbell(QUICK_RUNNER_ID, conv_id="conv_quick")

        self.storage.ring_quick_runner(t1["id"])
        self.storage.ring_quick_runner(t2["id"])
        info_before = self.storage.get_quick_runner_batch_info()
        self.assertEqual(info_before["handled_count"], 2)

        # Cancel t2 before doorbell consumes it
        cancelled = self.storage.cancel_task_running(t2["id"])
        self.assertEqual(cancelled["status"], "todo")
        self.assertEqual(cancelled["dispatch_ack"], "")

        info_after = self.storage.get_quick_runner_batch_info()
        self.assertEqual(info_after["handled_count"], 1)

        # Only t1 should remain in __quick_runner__ queue
        popped = doorbell._pop_next_trigger(self.storage.triggers_dir, QUICK_RUNNER_ID)
        self.assertIsNotNone(popped)
        self.assertEqual(popped["target_task_id"], t1["id"])
        self.assertIsNone(doorbell._pop_next_trigger(self.storage.triggers_dir, QUICK_RUNNER_ID))

    def test_offline_conflict_resolution_persists_until_review_submitted(self) -> None:
        t = self.storage.create_task(title="红薯节", workspace_dir=str(self.tmp.name))
        tid = t["id"]
        self.storage.submit_task_for_review(
            task_id=tid,
            summary="首轮汇总完成",
            conflicts=[{"id": "cf_1", "desc": "张三身份证号不一致", "options": ["保留旧表", "采信新表"]}],
        )

        # Resolve while doorbell is OFFLINE
        resolved_task, res_text = self.storage.resolve_conflicts(
            tid,
            [{"id": "cf_1", "choice": "采信新表"}],
        )
        self.assertIn("采信新表", res_text)
        self.assertEqual(len(resolved_task["conflicts"]), 0)
        self.assertEqual(len(resolved_task["pending_resolutions"]), 1)

        # Even if user never copied one-shot prompt, next build_dispatch_prompt includes it!
        prompt = self.storage.build_dispatch_prompt(tid)
        self.assertIn("张三身份证号不一致", prompt)
        self.assertIn("采信新表", prompt)

        # After AGY submits review, pending_resolutions is cleared
        self.storage.mark_task_running(tid, ack=True)
        acked = self.storage.get_task(tid)
        self.assertEqual(acked["dispatch_ack"], "acked")

        done_task = self.storage.submit_task_for_review(task_id=tid, summary="已按决议落盘")
        self.assertEqual(done_task["pending_resolutions"], [])
        self.assertEqual(done_task["dispatch_ack"], "")

    def test_concurrent_task_creates_do_not_lose_updates(self) -> None:
        errors: list[Exception] = []

        def worker(idx: int) -> None:
            try:
                s = WorkdeskStorage(self.data_dir)
                s.create_task(title=f"并发任务_{idx}", force_quick=True)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=15)

        self.assertEqual(errors, [])
        all_tasks = self.storage.list_tasks()
        titles = {t["title"] for t in all_tasks}
        for i in range(8):
            self.assertIn(f"并发任务_{i}", titles)


    def test_get_snapshot_and_discussion_prompt_smoke(self) -> None:
        proj = self.storage.create_task(title="红薯节名单", workspace_dir=str(self.tmp.name))
        todo = self.storage.create_task(title="签字盖章", item_type="todo")
        snap = self.storage.get_snapshot()
        ids = {t["id"] for t in snap["tasks"]}
        self.assertIn(proj["id"], ids)
        self.assertIn(todo["id"], ids)
        self.assertIn("prompt_optimizer", snap)
        prompt = self.storage._build_discussion_prompt(todo)
        self.assertIn("签字盖章", prompt)

    def test_doorbell_hot_compat_and_live_ack_transition(self) -> None:
        t = self.storage.create_task(title="实时接单测试", workspace_dir=str(self.tmp.name))
        tid = t["id"]
        self._make_online_doorbell(tid)

        self.storage.ring_doorbell(tid, extra_resolution_note="测试唤醒")
        # First trigger uses legacy single file so even old running doorbell.py sees it
        self.assertTrue((self.storage.triggers_dir / f"{tid}.json").exists())
        snap1 = self.storage.get_snapshot()
        t1 = next(x for x in snap1["tasks"] if x["id"] == tid)
        self.assertEqual(t1["dispatch_ack"], "queued")

        # Once doorbell pops the trigger, snapshot automatically flips to acked (处理中)
        popped = doorbell._pop_next_trigger(self.storage.triggers_dir, tid)
        self.assertIsNotNone(popped)
        snap2 = self.storage.get_snapshot()
        t2 = next(x for x in snap2["tasks"] if x["id"] == tid)
        self.assertEqual(t2["dispatch_ack"], "acked")


    def test_v1112_server_no_bom_and_main_ast_signature_contract(self) -> None:
        import ast
        import inspect
        import gemini_runner
        from storage import WorkdeskStorage

        server_dir = Path(__file__).resolve().parent.parent / "server"
        for py_file in sorted(server_dir.rglob("*.py")):
            raw = py_file.read_bytes()
            self.assertFalse(
                raw.startswith(b"\xef\xbb\xbf"),
                f"UTF-8 BOM detected in {py_file}",
            )
            ast.parse(raw.decode("utf-8"), filename=str(py_file))

        runner_cls = next(
            v for v in vars(gemini_runner).values() if isinstance(v, type) and "Runner" in v.__name__
        )
        main_src = (server_dir / "main.py").read_text(encoding="utf-8")
        tree = ast.parse(main_src)
        checked = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id in ("storage", "runner"):
                    obj_name = node.func.value.id
                    cls = WorkdeskStorage if obj_name == "storage" else runner_cls
                    fn = getattr(cls, node.func.attr, None)
                    self.assertIsNotNone(fn, f"server/main.py:{node.lineno} calls missing {obj_name}.{node.func.attr}")
                    sig = inspect.signature(fn)
                    params = sig.parameters
                    has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
                    for kw in node.keywords:
                        if kw.arg is None:
                            continue
                        if not has_varkw:
                            self.assertIn(
                                kw.arg,
                                params,
                                f"server/main.py:{node.lineno} passes invalid kwarg '{kw.arg}' to {obj_name}.{node.func.attr}",
                            )
                    checked += 1
        self.assertGreater(checked, 100)

    def test_v1112_dispatch_logistics_note_append_and_prompt(self) -> None:
        t = self.storage.create_task(title="保障通路闭环测试", workspace_dir=str(self.tmp.name))
        tid = t["id"]
        res = self.storage.append_to_task(task_id=tid, text="张三改签为12-25 CZ8949", staged_files=None)
        self.assertIsNotNone(res)
        prompt = self.storage.build_dispatch_prompt(
            tid,
            extra_resolution_note="【保障专属通路 · 行程与接送】",
            attach_doorbell_loop=True,
        )
        self.assertIn("张三改签为12-25 CZ8949", prompt)
        self.assertIn("保障专属通路", prompt)

    def test_v1116_prompts_optimizer_and_stdlib_imports(self) -> None:
        from unittest.mock import patch

        # 1. _resolve_chat_endpoint exercises re.search for versioned URLs
        self.assertEqual(
            WorkdeskStorage._resolve_chat_endpoint("https://api.example.com/v2"),
            "https://api.example.com/v2/chat/completions",
        )
        self.assertEqual(
            WorkdeskStorage._resolve_chat_endpoint("https://api.example.com"),
            "https://api.example.com/v1/chat/completions",
        )

        # 2. _call_openai_compat_chat exercises time.monotonic() and JSON parsing
        class _FakeResp:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return b'{"choices":[{"message":{"content":"polished text"}}]}'

        with patch("urllib.request.urlopen", return_value=_FakeResp()):
            content, latency_ms = self.storage._call_chat_completions(
                base_url="https://api.example.com/v1",
                api_key="sk-test",
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": "hi"}],
            )
        self.assertEqual(content, "polished text")
        self.assertIsInstance(latency_ms, int)
        self.assertGreaterEqual(latency_ms, 0)

    def test_v1137_local_web_bridge_serves_html_and_dispatches_tools(self) -> None:
        import urllib.request
        from web_bridge import LocalWebBridge

        fake_html = self.data_dir.parent / "app.html"
        fake_html.write_text("<!doctype html><html><head><title>t</title></head><body>ok</body></html>", encoding="utf-8")

        def _fake_get_state() -> dict:
            return {
                "isError": False,
                "content": [{"type": "text", "text": "ok"}],
                "structuredContent": self.storage.get_snapshot(),
            }

        bridge = LocalWebBridge(
            html_path=fake_html,
            tool_registry={"app_get_state": _fake_get_state},
            data_dir=self.data_dir,
            preferred_port=0,
        )
        base_url = bridge.start()
        try:
            self.assertTrue(base_url.startswith("http://127.0.0.1:"))

            with urllib.request.urlopen(f"{base_url}/api/health", timeout=5) as resp:
                health = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(health["ok"])
            self.assertEqual(health["mode"], "standalone_web")
            self.assertEqual(health["tools"], 1)

            with urllib.request.urlopen(f"{base_url}/?project=p1&tab=transfers", timeout=5) as resp:
                html_out = resp.read().decode("utf-8")
            self.assertIn("window.__ZYWOO_STANDALONE_WEB__=true;", html_out)

            req = urllib.request.Request(
                f"{base_url}/api/tool",
                data=json.dumps({"name": "app_get_state", "arguments": {}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                tool_res = json.loads(resp.read().decode("utf-8"))
            self.assertFalse(tool_res["isError"])
            self.assertIn("tasks", tool_res["structuredContent"])

            bad_req = urllib.request.Request(
                f"{base_url}/api/tool",
                data=json.dumps({"name": "nonexistent_tool", "arguments": {}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(bad_req, timeout=5) as resp:
                bad_res = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(bad_res["isError"])
            self.assertIn("未知工具", bad_res["content"][0]["text"])
        finally:
            bridge.stop()


    def test_v1138_local_web_bridge_port_collision_auto_steps(self) -> None:
        import socket
        from web_bridge import DEFAULT_WEB_PORT, LocalWebBridge

        self.assertEqual(DEFAULT_WEB_PORT, 28765)
        fake_html = self.data_dir.parent / "app.html"
        fake_html.write_text("<!doctype html><html><head></head><body>ok</body></html>", encoding="utf-8")

        occupier = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        occupier.bind(("127.0.0.1", 0))
        occupier.listen(1)
        busy_port = occupier.getsockname()[1]
        bridge = LocalWebBridge(
            html_path=fake_html,
            tool_registry={},
            data_dir=self.data_dir,
            preferred_port=busy_port,
        )
        try:
            url = bridge.start()
            self.assertTrue(url.startswith("http://127.0.0.1:"))
            self.assertNotEqual(bridge.port, busy_port)
        finally:
            bridge.stop()
            occupier.close()


    def test_v1139_lan_rbac_auth_hotel_visibility_and_master_download(self) -> None:
        import urllib.request
        from http.cookiejar import CookieJar
        from web_bridge import LocalWebBridge, authorize_lan_tool_call, filter_lan_tool_result

        # Create two projects + one quick task
        ws1 = self.data_dir.parent / "ws_heihe"
        ws2 = self.data_dir.parent / "ws_other"
        ws1.mkdir(exist_ok=True)
        ws2.mkdir(exist_ok=True)
        p1 = self.storage.create_task("2026黑河活动", workspace_dir=str(ws1))
        p2 = self.storage.create_task("其他内部项目", workspace_dir=str(ws2))
        _q = self.storage.create_task("临时快办")

        # Save two hotels on p1 and verify list_project_hotels_summary discovers them
        self.storage.logistics.save_hotels_config(p1["id"], [
            {"id": "h1", "name": "国际大酒店", "rooms": []},
            {"id": "h2", "name": "商贸酒店", "rooms": []},
        ])
        ph = self.storage.list_project_hotels_summary()
        self.assertIn(p1["id"], ph)
        self.assertEqual([h["name"] for h in ph[p1["id"]]], ["国际大酒店", "商贸酒店"])

        # Bind a fake master file to p1
        master_file = self.data_dir.parent / "黑河总表.xlsx"
        master_file.write_bytes(b"FAKE-XLSX-BYTES")
        self.storage.update_task_meta(
            p1["id"],
            linked_tables=[{"path": str(master_file), "name": "黑河总表.xlsx", "role": "master"}],
        )

        # Configure LAN account restricted to p1, overview=read, trips=read, rooms=edit (hotel h1 only), transfers=edit
        cfg = self.storage.save_lan_access_config(
            enabled=True,
            accounts=[
                {
                    "username": "hotel_a",
                    "display_name": "国际大酒店",
                    "password": "secret123",
                    "enabled": True,
                    "allowed_projects": [p1["id"]],
                    "permissions": {
                        "overview": "edit",  # must auto-cap to read
                        "trips": "read",
                        "rooms": "edit",
                        "transfers": "edit",
                        "meals": "none",
                    },
                    "allowed_hotels": ["h1"],
                }
            ],
        )
        self.assertTrue(cfg["enabled"])
        self.assertEqual(len(cfg["accounts"]), 1)
        acc = cfg["accounts"][0]
        self.assertEqual(acc["permissions"]["overview"], "read")
        self.assertIsNotNone(self.storage.verify_lan_account("hotel_a", "secret123"))
        self.assertIsNone(self.storage.verify_lan_account("hotel_a", "wrong"))

        # Unit check hard RBAC authorization
        self.assertIsNotNone(authorize_lan_tool_call("app_prepare_dispatch", {"task_id": p1["id"]}, acc))
        self.assertIsNotNone(authorize_lan_tool_call("app_save_lan_access", {}, acc))
        self.assertIsNotNone(authorize_lan_tool_call("app_human_update_logistics", {"task_id": p1["id"]}, acc))
        self.assertIsNotNone(authorize_lan_tool_call("app_get_logistics_board", {"task_id": p2["id"]}, acc))
        self.assertIsNotNone(authorize_lan_tool_call("app_logistics_room_action", {"task_id": p1["id"], "action": "clear_rooms", "payload_json": json.dumps({"scope": "day_all"})}, acc))
        self.assertIsNotNone(authorize_lan_tool_call("app_logistics_room_action", {"task_id": p1["id"], "action": "assign_hotel_batch", "payload_json": json.dumps({"hotel_id": "h2"})}, acc))
        self.assertIsNone(authorize_lan_tool_call("app_logistics_room_action", {"task_id": p1["id"], "action": "assign_hotel_batch", "payload_json": json.dumps({"hotel_id": "h1"})}, acc))
        self.assertIsNone(authorize_lan_tool_call("app_logistics_transfer_action", {"task_id": p1["id"], "action": "save_plan"}, acc))

        # Unit check hotel visibility filter preserves all_hotel_names & other_hotel_locked_guests
        fake_board = {
            "hotels": [{"id": "h1", "name": "国际大酒店"}, {"id": "h2", "name": "商贸酒店"}],
            "rooms": [{"room_id": "r1", "hotel_id": "h1"}, {"room_id": "r2", "hotel_id": "h2", "locked": True}],
            "room_stays": [{"guest_id": "g1", "room_id": "r1"}, {"guest_id": "g2", "room_id": "r2", "locked": True}],
            "guests": [{"guest_id": "g1"}, {"guest_id": "g2"}, {"guest_id": "g3"}],
        }
        filtered = filter_lan_tool_result("app_get_logistics_board", {"isError": False, "structuredContent": {"logistics_board": fake_board}}, acc)
        fb = filtered["structuredContent"]["logistics_board"]
        self.assertEqual([h["id"] for h in fb["hotels"]], ["h1"])
        self.assertEqual([r["room_id"] for r in fb["rooms"]], ["r1"])
        self.assertEqual(len(fb["guests"]), 3)
        self.assertEqual(fb["all_hotel_names"]["h2"], "商贸酒店")
        self.assertEqual(fb["other_hotel_locked_guests"].get("g2"), "商贸酒店")

        # End-to-end HTTP login + cookie session + filtered state + master download
        fake_html = self.data_dir.parent / "app.html"
        fake_html.write_text("<!doctype html><html><head></head><body>ok</body></html>", encoding="utf-8")

        bridge = LocalWebBridge(
            html_path=fake_html,
            tool_registry={
                "app_get_state": lambda: {"isError": False, "content": [], "structuredContent": self.storage.get_snapshot()},
                "app_prepare_dispatch": lambda task_id="": {"isError": False, "content": [], "structuredContent": {"ran": True}},
            },
            storage=self.storage,
            data_dir=self.data_dir,
            preferred_port=0,
        )
        base_url = bridge.start(bind_host="127.0.0.1")
        try:
            cj = CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

            # Login as hotel_a
            login_req = urllib.request.Request(
                f"{base_url}/api/auth/login",
                data=json.dumps({"username": "hotel_a", "password": "secret123"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(login_req, timeout=5) as resp:
                lres = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(lres["ok"])

            # /api/tool app_get_state only returns p1 (no p2, no quick task)
            st_req = urllib.request.Request(
                f"{base_url}/api/tool",
                data=json.dumps({"name": "app_get_state", "arguments": {}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(st_req, timeout=5) as resp:
                st_res = json.loads(resp.read().decode("utf-8"))
            self.assertEqual([t["id"] for t in st_res["structuredContent"]["tasks"]], [p1["id"]])

            # AI tool hard blocked
            ai_req = urllib.request.Request(
                f"{base_url}/api/tool",
                data=json.dumps({"name": "app_prepare_dispatch", "arguments": {"task_id": p1["id"]}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(ai_req, timeout=5) as resp:
                ai_res = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(ai_res["isError"])
            self.assertIn("权限不足", ai_res["content"][0]["text"])

            # Download master table works for p1
            with opener.open(f"{base_url}/api/download/master?task_id={p1['id']}&index=0", timeout=5) as resp:
                self.assertEqual(resp.read(), b"FAKE-XLSX-BYTES")
        finally:
            bridge.stop()


if __name__ == "__main__":
    unittest.main()


def test_transfers_v1_1_41_vehicle_edit_delete_and_excel_export(tmp_path):
    from openpyxl import load_workbook
    from server.domains.logistics import LogisticsStore

    dom = LogisticsStore(tmp_path)
    tid = "proj_tf_41"
    with dom._connect(tid) as conn:
        conn.execute(
            "INSERT INTO guests (guest_id, name, dept, mobile, is_staff, inviter, inviter_phone, attendance_status, status, updated_at) "
            "VALUES ('g1', '王总', '客户部', '13800001111', 0, '李四', '13900002222', 'confirmed', 'active', '2026-12-10')"
        )
        conn.execute(
            "INSERT INTO guests (guest_id, name, dept, mobile, is_staff, inviter, inviter_phone, attendance_status, status, updated_at) "
            "VALUES ('g2', '赵经理', '市场部', '13700003333', 1, '', '', 'confirmed', 'active', '2026-12-10')"
        )
        conn.execute(
            "INSERT INTO trips (trip_id, guest_id, direction, transport_no, trip_date, trip_time, route, updated_at) "
            "VALUES ('t1', 'g1', 'arrival', 'CA1234', '2026-12-24', '14:30', '北京-黑河瑷珲机场', '2026-12-10')"
        )
        conn.execute(
            "INSERT INTO trips (trip_id, guest_id, direction, transport_no, trip_date, trip_time, route, updated_at) "
            "VALUES ('t2', 'g2', 'arrival', 'CA1234', '2026-12-24', '14:30', '北京-黑河瑷珲机场', '2026-12-10')"
        )
        conn.execute(
            "INSERT INTO rooms (room_id, hotel_name, room_type, room_no, capacity, slots_json, updated_at) "
            'VALUES ("r1", "黑河国际饭店", "标间", "801", 2, \'[{"type":"guest","guest_id":"g1"}]\', "2026-12-10")'
        )

    added = dom.transfer_action(tid, "add_vehicle", {
        "name": "1号大巴", "seats": 45, "plate": "黑N·11111", "driver": "张师傅", "phone": "13611112222"
    })
    vid = added["vehicle"]["id"]
    upd = dom.transfer_action(tid, "update_vehicle", {
        "id": vid, "name": "1号主大巴", "seats": 49, "plate": "黑N·99999", "driver": "张师傅", "phone": "13699998888"
    })
    assert upd["vehicle"]["seats"] == 49
    assert upd["vehicle"]["phone"] == "13699998888"

    bid = "2026-12-24|arrival|黑河瑷珲机场|CA1234"
    dom.transfer_action(tid, "save_block_plan", {
        "block_id": bid, "mode": "bus", "bus_ids": [vid], "depart_time": "15:00", "leader": "小陈"
    })

    out_files = dom.export_excel(tid, kind="transfers", out_dir=tmp_path / "exports")
    assert len(out_files) == 1
    wb = load_workbook(out_files[0])
    ws_batch = wb["大巴批次派车单"]
    ws_scatter = wb["零散及特殊接送明细表"]
    batch_headers = [c.value for c in ws_batch[1]]
    assert "司机及电话" in batch_headers
    assert "涉及酒店" in batch_headers
    batch_row = [c.value for c in ws_batch[2]]
    assert "13699998888" in str(batch_row[batch_headers.index("司机及电话")])
    assert "黑河国际饭店" in str(batch_row[batch_headers.index("涉及酒店")])
    # <6 person block explicitly assigned to bus must NOT appear in scatter sheet
    assert ws_scatter.max_row == 1

    deleted = dom.transfer_action(tid, "delete_vehicle", {"id": vid})
    assert deleted["affected_blocks"] == [bid]


def test_v1_1_42_data_consistency_hotel_close_reports_and_rbac(tmp_path):
    from server.domains.logistics import LogisticsStore
    from server.web_bridge import authorize_lan_tool_call

    dom = LogisticsStore(tmp_path)
    tid = "proj_v42"
    with dom._connect(tid) as conn:
        conn.execute(
            "INSERT INTO guests (guest_id, name, dept, mobile, is_staff, attendance_status, status, updated_at) "
            "VALUES ('g1', '张三', '一部', '13800001111', 0, 'confirmed', 'active', '2026-12-10')"
        )
        conn.execute(
            "INSERT INTO trips (trip_id, guest_id, direction, transport_no, trip_date, trip_time, route, updated_at) "
            "VALUES ('t1', 'g1', 'arrival', 'CA1234', '2026-12-24', '14:30', '北京-黑河机场', '2026-12-10')"
        )
        conn.execute(
            "INSERT INTO rooms (room_id, hotel_id, hotel_name, room_type, room_no, capacity, slots_json, updated_at) "
            "VALUES ('r_a', 'h_a', '酒店A', '标间', '101', 2, '[]', '2026-12-10')"
        )
        conn.execute(
            "INSERT INTO rooms (room_id, hotel_id, hotel_name, room_type, room_no, capacity, slots_json, updated_at) "
            "VALUES ('r_b', 'h_b', '酒店B', '标间', '201', 2, '[]', '2026-12-10')"
        )

    # 1. New transfer_plans assignment reflected in transfer_assigned_gids & unassigned_pickup
    bid = "2026-12-24|arrival|黑河机场|CA1234"
    dom.transfer_action(tid, "save_block_plan", {"block_id": bid, "mode": "bus", "custom_vehicle": "1号大巴"})
    board = dom.get_board(tid)
    assert "g1" in board["transfer_assigned_gids"]["arrival"]
    assert board["counts"]["unassigned_pickup"] == 0

    # 2. Per-hotel close_day only closes h_a, NOT h_b
    res_close = dom.room_action(tid, "close_day", {"day": "2026-12-24", "hotel_id": "h_a", "force": True})
    assert res_close["status"] == "closed"
    board2 = dom.get_board(tid)
    assert "2026-12-24" in (board2["closed_days_by_hotel"].get("h_a") or [])
    assert "2026-12-24" not in (board2["closed_days_by_hotel"].get("h_b") or [])
    assert "2026-12-24" not in board2["closed_days"]

    # 3. Field report submit -> resolve with apply_cancel -> updates guest attendance
    sub = dom.report_action(tid, "submit", {
        "guest_id": "g1", "category": "cancelled", "note": "客户临时取消行程", "reporter": "接机组老王"
    })
    rid = sub["report"]["id"]
    dom.transfer_action(tid, "set_guest_override", {"block_id": bid, "guest_id": "g1", "mode": "car", "note": "专车"})
    dom.report_action(tid, "resolve", {"id": rid, "apply_cancel": True})
    board3 = dom.get_board(tid)
    assert any(c["guest_id"] == "g1" for c in board3["cancelled_occupied"])
    dom.update_guest_attendance(tid, "g1", "cancelled", release_assignments=True)
    board4 = dom.get_board(tid)
    assert not any(c["guest_id"] == "g1" for c in board4["cancelled_occupied"])

    # 4. LAN RBAC: hotel-restricted blocked from all_all clear; read-only allowed to submit report but not resolve
    acc = {
        "username": "hotel_a",
        "display_name": "A酒店负责人",
        "allowed_projects": [tid],
        "allowed_hotels": ["h_a"],
        "permissions": {"trips": "read", "rooms": "edit", "transfers": "read", "meals": "none"},
    }
    err_clear = authorize_lan_tool_call("app_logistics_room_action", {"task_id": tid, "action": "clear_rooms", "payload": {"scope": "all_all"}}, acc)
    assert err_clear is not None
    err_close_no_hid = authorize_lan_tool_call("app_logistics_room_action", {"task_id": tid, "action": "close_day", "payload": {"day": "2026-12-24"}}, acc)
    assert err_close_no_hid is not None
    payload_rpt = {"guest_id": "g1", "category": "other", "note": "测试上报"}
    assert authorize_lan_tool_call("app_logistics_report_action", {"task_id": tid, "action": "submit", "payload": payload_rpt}, acc) is None
    assert payload_rpt["reporter"] == "A酒店负责人"
    assert authorize_lan_tool_call("app_logistics_report_action", {"task_id": tid, "action": "resolve", "payload": {"id": rid}}, acc) is not None


def test_v1143_per_hotel_seal_guard_and_trip_mismatch(tmp_path: Path) -> None:
    storage = WorkdeskStorage(tmp_path)
    t = storage.create_task(title="2026黑河活动")
    tid = t["id"]
    storage.logistics.save_hotels_config(tid, [
        {"id": "h_a", "name": "国际大酒店", "roomTypes": [{"id": "std", "name": "标间", "cap": 2, "count": 2, "unit_price": 300}]},
        {"id": "h_b", "name": "黑河宾馆", "roomTypes": [{"id": "std", "name": "标间", "cap": 2, "count": 2, "unit_price": 260}]},
    ], sync_rooms=True)
    storage.upsert_logistics_items(tid, "guests", [
        {"guest_id": "g_1", "name": "张三", "dept": "一部", "gender": "男"},
    ], actor="human")
    storage.upsert_logistics_items(tid, "trips", [
        {"guest_id": "g_1", "direction": "arrival", "trip_date": "2026-12-15", "transport_no": "CA101", "trip_time": "10:00"},
        {"guest_id": "g_1", "direction": "departure", "trip_date": "2026-12-17", "transport_no": "CA102", "trip_time": "16:00"},
    ], actor="human")
    board = storage.get_logistics_board(tid, view="rooms")
    rm_a = next(r for r in board["rooms"] if r["hotel_id"] == "h_a")
    # Place stay on 12-14..12-18 (wider than trip window 12-15..12-17)
    res_p = storage.logistics.room_action(tid, "place_guest_stay", {
        "guest_id": "g_1", "room_id": rm_a["room_id"], "check_in": "2026-12-14", "check_out": "2026-12-18",
    })
    sid = res_p["stay_id"]
    b2 = storage.get_logistics_board(tid, view="rooms")
    trip_cfs = [c for c in b2["stay_conflicts"] if c["kind"] == "trip_mismatch"]
    assert len(trip_cfs) == 1
    assert trip_cfs[0]["trip_check_in"] == "2026-12-15"
    assert trip_cfs[0]["trip_check_out"] == "2026-12-17"

    # Seal 2026-12-15 ONLY for Hotel A
    storage.logistics.room_action(tid, "close_day", {"day": "2026-12-15", "hotel_id": "h_a", "force": True})
    import pytest
    with pytest.raises(ValueError, match="已封账锁定"):
        storage.logistics.room_action(tid, "clear_unlocked", {"hotel_id": "h_a", "day": "2026-12-15"})
    # Hotel B is NOT sealed on 2026-12-15
    res_b = storage.logistics.room_action(tid, "clear_unlocked", {"hotel_id": "h_b", "day": "2026-12-15"})
    assert res_b["status"] == "ok"

    # Align stay to trip window preserves sealed night 12-15 and trims 12-14 & 12-17
    res_al = storage.logistics.room_action(tid, "align_stay_to_trip", {
        "stay_id": sid, "check_in": "2026-12-15", "check_out": "2026-12-17",
    })
    assert res_al["check_in"] == "2026-12-15"
    assert res_al["check_out"] == "2026-12-17"


def test_v1143_web_bridge_rbac_and_export_isolation(tmp_path: Path) -> None:
    from server.web_bridge import authorize_lan_tool_call, _filter_logistics_board_for_account
    storage = WorkdeskStorage(tmp_path)
    t = storage.create_task(title="2026黑河活动")
    tid = t["id"]
    storage.logistics.save_hotels_config(tid, [
        {"id": "h_a", "name": "国际大酒店", "roomTypes": [{"id": "std", "name": "标间", "cap": 2, "count": 1, "unit_price": 300}]},
        {"id": "h_b", "name": "黑河宾馆", "roomTypes": [{"id": "std", "name": "标间", "cap": 2, "count": 1, "unit_price": 260}]},
    ], sync_rooms=True)
    storage.upsert_logistics_items(tid, "guests", [
        {"guest_id": "g_b", "name": "李四", "dept": "二部", "gender": "女"},
    ], actor="human")
    board = storage.get_logistics_board(tid, view="rooms")
    rm_b = next(r for r in board["rooms"] if r["hotel_id"] == "h_b")
    st_res = storage.logistics.room_action(tid, "place_guest_stay", {
        "guest_id": "g_b", "room_id": rm_b["room_id"], "check_in": "2026-12-15", "check_out": "2026-12-16",
    })
    acc_a = {
        "username": "hotel_a",
        "allowed_projects": [tid],
        "permissions": {"overview": "read", "trips": "read", "rooms": "edit", "transfers": "none", "meals": "none"},
        "allowed_hotels": ["h_a"],
    }
    assert authorize_lan_tool_call("app_logistics_room_action", {"task_id": tid, "action": "undo", "payload": {}}, acc_a, storage)
    assert authorize_lan_tool_call("app_logistics_room_action", {"task_id": tid, "action": "clear_unlocked", "payload": {"scope": "all_all"}}, acc_a, storage)
    assert authorize_lan_tool_call("app_logistics_room_action", {"task_id": tid, "action": "remove_stay", "payload": {"stay_id": st_res["stay_id"]}}, acc_a, storage)
    assert authorize_lan_tool_call("app_logistics_room_action", {"task_id": tid, "action": "assign_guests_hotel", "payload": {"hotel_id": "h_b", "guest_ids": ["g_b"]}}, acc_a, storage)

    # Filtered board must hide Hotel B conflicts
    b_full = storage.get_logistics_board(tid, view="rooms")
    b_full["stay_conflicts"] = [{"conflict_id": "c1", "hotel_id": "h_b", "room_id": rm_b["room_id"]}]
    b_a = _filter_logistics_board_for_account(b_full, acc_a)
    assert b_a["stay_conflicts"] == []

    # Export filtered by allowed_hotel_ids
    out_paths = storage.logistics.export_excel(tid, tmp_path / "exp", kind="rooms", allowed_hotel_ids=["h_a"])
    assert len(out_paths) == 1
    from openpyxl import load_workbook
    wb = load_workbook(out_paths[0])
    ws = wb.active
    hotels_col = [ws.cell(r, 1).value for r in range(2, ws.max_row + 1)]
    assert all(h == "国际大酒店" for h in hotels_col)




def test_v1145_v1146_ssot_master_sync_reconcile_and_backfill(tmp_path: Path) -> None:
    import openpyxl
    from server.web_bridge import authorize_lan_tool_call, _filter_logistics_board_for_account

    st = WorkdeskStorage(tmp_path / "data")
    task = st.create_task(title="2026黑河SSOT测试", start_at="2026-07-01", due_at="2026-07-05")
    tid = task["id"]

    wb_path = tmp_path / "master_v1.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["姓名", "部门", "性别", "去程时间", "去程航班", "返程时间", "返程航班"])
    ws.append(["张三", "研发部", "男", "2026-07-01 10:00", "CA1001", "2026-07-03 15:00", "CA1002"])
    ws.append(["李四", "市场部", "男", "2026-07-01 11:00", "CA1001", "2026-07-03 16:00", "CA1002"])
    ws.append(["王五", "财务部", "女", "2026-07-01 12:00", "CA1001", "2026-07-03 17:00", "CA1002"])
    ws.append(["合计", "3人", "", "", "", "", ""])
    wb.save(wb_path)

    r1 = st.logistics.sync_guests_from_master(tid, wb_path, master_version=1)
    assert r1["master_count"] == 3
    assert r1["confirmed_guests"] == 3
    assert r1["skipped_summary"] == 1
    st.logistics.sync_trips_from_master(tid, wb_path, start_at="2026-07-01", due_at="2026-07-05")

    # Assign room to 王五 and seal day 2026-07-01 (day 2026-07-02 unsealed)
    st.logistics.save_hotels_config(
        tid,
        [{"id": "h1", "name": "主酒店", "roomTypes": [{"id": "king", "name": "大床房", "cap": 1, "count": 2, "unit_price": 300}]}],
        sync_rooms=True,
    )
    b1 = st.get_logistics_board(tid)
    wang_id = next(g["guest_id"] for g in b1["guests"] if g["name"] == "王五")
    zhang_id = next(g["guest_id"] for g in b1["guests"] if g["name"] == "张三")
    room_id = b1["rooms"][0]["room_id"]
    st.logistics.room_action(tid, "place_guest_stay", {
        "room_id": room_id, "guest_id": wang_id, "check_in": "2026-07-01", "check_out": "2026-07-03",
    })
    st.logistics.room_action(tid, "close_day", {"day": "2026-07-01", "hotel_id": "h1", "force": True})

    # Trips manager manually edits 张三's departure flight -> pushes to silent backfill queue
    st.upsert_logistics_items(tid, "trips", [{
        "guest_id": zhang_id,
        "direction": "departure",
        "trip_date": "2026-07-04",
        "transport_no": "CA1009",
        "trip_time": "18:00",
    }], actor="human")
    b_bf = st.get_logistics_board(tid)
    assert len(b_bf["master_backfill_queue"]) == 1
    assert b_bf["master_backfill_queue"][0]["kind"] == "trip_edited"

    # Master v2: remove 王五, change 张三's departure to CA1008 (even though human_edited -> SSOT overwrites!)
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.append(["姓名", "部门", "性别", "去程时间", "去程航班", "返程时间", "返程航班"])
    ws2.append(["张三", "研发部", "男", "2026-07-01 10:00", "CA1001", "2026-07-04 14:20", "CA1008"])
    ws2.append(["李四", "市场部", "男", "2026-07-01 11:00", "CA1001", "2026-07-03 16:00", "CA1002"])
    wb2.save(wb_path)

    r2 = st.logistics.sync_guests_from_master(tid, wb_path, master_version=2)
    assert r2["master_count"] == 2
    assert r2["confirmed_guests"] == 2
    assert r2["auto_cancelled"] == 1
    st.logistics.sync_trips_from_master(tid, wb_path, start_at="2026-07-01", due_at="2026-07-05")

    b2 = st.get_logistics_board(tid)
    # Effective confirmed count matches master immediately (2 == 2)
    assert b2["master_reconcile"]["has_mismatch"] is False
    assert b2["master_reconcile"]["diff"] == 0
    # 王五 was auto-cancelled, sealed day 07-01 preserved, unsealed 07-02 released
    wang_g = next(g for g in b2["guests"] if g["guest_id"] == wang_id)
    assert wang_g["attendance_status"] == "cancelled"
    wang_stays = [s for s in b2["room_stays"] if s["guest_id"] == wang_id]
    assert len(wang_stays) == 1 and wang_stays[0]["check_in"] == "2026-07-01" and wang_stays[0]["check_out"] == "2026-07-02"
    # 张三's departure was overwritten by master SSOT to CA1008
    zhang_dep = next(t for t in b2["trips"] if t["guest_id"] == zhang_id and t["direction"] == "departure")
    assert zhang_dep["transport_no"] == "CA1008"
    # Both changes appear in master_sync_alerts & conflicts
    alert_kinds = {a["kind"] for a in b2["master_sync_alerts"]}
    assert "master_removed" in alert_kinds
    assert "master_trip_changed" in alert_kinds
    assert b2["counts"]["trips_conflicts"] >= 2

    # Resolve sync alert with a note
    rm_alert_id = next(a["id"] for a in b2["master_sync_alerts"] if a["kind"] == "master_removed")
    st.resolve_logistics_sync_alert(tid, rm_alert_id, note="已核实退票")
    b3 = st.get_logistics_board(tid)
    assert all(a["id"] != rm_alert_id for a in b3["master_sync_alerts"])

    # Trips manager marks 李四 cancelled -> pushes to master_backfill_queue -> master owner resolves
    li_id = next(g["guest_id"] for g in b3["guests"] if g["name"] == "李四")
    st.update_logistics_guest_attendance(tid, li_id, "cancelled", release_assignments=True)
    b4 = st.get_logistics_board(tid)
    bf_li = next(b for b in b4["master_backfill_queue"] if b["guest_id"] == li_id)
    assert bf_li["kind"] == "guest_cancelled"
    st.resolve_logistics_backfill(tid, bf_li["id"])
    b5 = st.get_logistics_board(tid)
    assert all(b["id"] != bf_li["id"] for b in b5["master_backfill_queue"])

    # Sealed guest 王五 still blocked from archive until reopened
    try:
        st.archive_logistics_guests(tid, [wang_id])
        assert False, "Expected ValueError for sealed room stay"
    except ValueError as exc:
        assert "已封账日期" in str(exc)

    # RBAC checks
    acct_ro = {"name": "ro", "allowed_projects": [tid], "allowed_hotels": [], "permissions": {"trips": "read"}}
    acct_hotel = {"name": "h1_mgr", "allowed_projects": [tid], "allowed_hotels": ["h1"], "permissions": {"trips": "edit", "rooms": "edit"}}
    acct_full = {"name": "full", "allowed_projects": [tid], "allowed_hotels": [], "permissions": {"trips": "edit"}}
    assert authorize_lan_tool_call("app_resolve_backfill", {"task_id": tid, "item_id": "x"}, acct_ro) is not None
    assert authorize_lan_tool_call("app_resolve_backfill", {"task_id": tid, "item_id": "x"}, acct_hotel) is not None
    assert authorize_lan_tool_call("app_resolve_backfill", {"task_id": tid, "item_id": "x"}, acct_full) is None
    assert authorize_lan_tool_call("app_resolve_sync_alert", {"task_id": tid, "alert_id": "x"}, acct_ro) is not None
    assert authorize_lan_tool_call("app_resolve_sync_alert", {"task_id": tid, "alert_id": "x"}, acct_full) is None
    filtered = _filter_logistics_board_for_account(b2, acct_hotel)
    assert filtered["master_reconcile"]["orphan_guests"] == []


def test_v1147_live_master_watch_updates_overview_row_count(tmp_path: Path) -> None:
    import os
    import openpyxl

    st = WorkdeskStorage(tmp_path / "data")
    task = st.create_task(title="2026黑河实时监听测试", start_at="2026-07-01", due_at="2026-07-05")
    tid = task["id"]

    wb_path = tmp_path / "master_live.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["姓名", "部门", "去程时间", "去程航班"])
    ws.append(["甲", "一部", "2026-07-01 10:00", "CA101"])
    ws.append(["乙", "二部", "2026-07-01 11:00", "CA102"])
    ws.append(["丙", "三部", "2026-07-01 12:00", "CA103"])
    wb.save(wb_path)

    # Bind master_tables[0]
    with st._tasks_lock():
        tasks = st._load_tasks()
        for t in tasks:
            if t["id"] == tid:
                t["master_tables"] = [{"name": "master_live.xlsx", "path": str(wb_path), "row_count": 99}]
                t["master_file"] = str(wb_path)
                t["linked_tables"] = [{"role": "master", "name": "master_live.xlsx", "path": str(wb_path), "row_count": 99}]
        st._save_tasks(tasks)

    res1 = st.check_and_sync_master(tid, force=True)
    assert res1["changed"] is True
    assert res1["master_count"] == 3
    assert st.get_logistics_board(tid)["master_reconcile"]["master_count"] == 3

    # Unchanged mtime -> fast no-op
    res2 = st.check_and_sync_master(tid, force=False)
    assert res2["changed"] is False

    # Manually delete 1 person from Excel & bump mtime
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.append(["姓名", "部门", "去程时间", "去程航班"])
    ws2.append(["甲", "一部", "2026-07-01 10:00", "CA101"])
    ws2.append(["乙", "二部", "2026-07-01 11:00", "CA102"])
    wb2.save(wb_path)
    st_stat = wb_path.stat()
    os.utime(wb_path, ns=(st_stat.st_atime_ns, st_stat.st_mtime_ns + 5_000_000_000))

    res3 = st.check_and_sync_master(tid, force=False)
    assert res3["changed"] is True
    assert res3["master_count"] == 2
    assert st.get_logistics_board(tid)["master_reconcile"]["master_count"] == 2
    b = st.get_logistics_board(tid)
    assert b["counts"]["active_guests"] == 2
