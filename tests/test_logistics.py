"""Unit tests for v1.1.0 SQLite logistics rule engine, 3-color workflow & placeholders."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from storage import WorkdeskStorage  # noqa: E402
from tests.test_table_audit import _write_minimal_xlsx  # noqa: E402


class LogisticsEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name) / "ws"
        self.ws.mkdir()
        self.data_dir = Path(self.tmp.name) / "data"
        self.storage = WorkdeskStorage(self.data_dir)
        self.master = self.ws / "志愿者汇总表.xlsx"
        _write_minimal_xlsx(
            self.master,
            [
                ["姓名", "部门", "性别", "手机号", "是否工作人员", "忌口"],
                ["张三", "一部", "男", "13800138001", "否", ""],
                ["李四", "一部", "男", "13800138002", "否", "素食"],
                ["王五", "二部", "女", "13800138003", "否", ""],
                ["赵六", "二部", "男", "13800138004", "是", ""],
            ],
        )
        t = self.storage.create_task(title="冰雪康养保障", workspace_dir=str(self.ws))
        self.tid = t["id"]
        self.storage.update_task_meta(self.tid, master_file=str(self.master))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_sync_import_custom_colors_and_three_color_lock_flow(self) -> None:
        # 1. Works directly in L1 without stage gate
        sync_res = self.storage.sync_logistics_guests(self.tid)
        self.assertEqual(sync_res["total_guests"], 4)

        # 2. Customize review colors
        colors = self.storage.set_logistics_colors(self.tid, {"agent_pending": "#2563eb", "human_edited": "#eab308"})
        self.assertEqual(colors["agent_pending"], "#2563eb")
        self.assertEqual(colors["human_edited"], "#eab308")

        # 3. Batch import trips from Excel
        trip_xlsx = self.ws / "航班表.xlsx"
        _write_minimal_xlsx(
            trip_xlsx,
            [
                ["姓名", "部门", "去程航班", "到达时间", "航站楼"],
                ["张三", "一部", "CA1234", "2026-12-10 14:00", "T3"],
                ["李四", "一部", "MU5678", "2026-12-10 21:30", "T2"],
            ],
        )
        imp = self.storage.import_logistics_trips(self.tid, str(trip_xlsx))
        self.assertEqual(imp["saved"], 2)

        # 4. AGY writes unstructured room request ("张三和李四住一屋") -> marked BLUE (agent_pending)
        up_agent = self.storage.upsert_logistics_items(
            self.tid,
            "rooms",
            [
                {
                    "room_id": "rm_1",
                    "hotel_name": "冰雪酒店",
                    "room_type": "标间",
                    "capacity": 2,
                    "slots": [
                        {"type": "guest", "guest_id": "一部::张三"},
                        {"type": "guest", "guest_id": "一部::李四"},
                    ],
                    "source_note": "微信消息：张三和李四住一屋",
                }
            ],
            actor="agent",
        )
        self.assertEqual(up_agent["saved"], 1)
        board1 = self.storage.get_logistics_board(self.tid)
        self.assertEqual(board1["counts"]["blue_pending"], 1)

        # 5. Human edits rm_1 (sets room_no=801 + single-room placeholder for 王五 in rm_2) -> YELLOW
        self.storage.upsert_logistics_items(
            self.tid,
            "rooms",
            [
                {
                    "room_id": "rm_1",
                    "hotel_name": "冰雪酒店",
                    "room_type": "标间",
                    "room_no": "801",
                    "capacity": 2,
                    "slots": [
                        {"type": "guest", "guest_id": "一部::张三"},
                        {"type": "guest", "guest_id": "一部::李四"},
                    ],
                },
                {
                    "room_id": "rm_2",
                    "hotel_name": "冰雪酒店",
                    "room_type": "标间",
                    "room_no": "802",
                    "capacity": 2,
                    "slots": [
                        {"type": "guest", "guest_id": "二部::王五"},
                        {"type": "placeholder", "label": "单住占位"},
                    ],
                },
            ],
            actor="human",
        )

        # 6. AGY attempts to overwrite human-locked rm_1 -> BLOCKED (skipped_locked)
        retry_agent = self.storage.upsert_logistics_items(
            self.tid,
            "rooms",
            [{"room_id": "rm_1", "hotel_name": "其他酒店", "slots": []}],
            actor="agent",
        )
        self.assertIn("rm_1", retry_agent["skipped_locked"])

        # 7. Deterministic rough allocation places only remaining unassigned guest (赵六), never touching rm_1/rm_2!
        auto_rm = self.storage.auto_assign_logistics(self.tid, "rooms", hotel_name="冰雪酒店")
        self.assertEqual(auto_rm["assigned_guests"], 1)
        self.assertEqual(auto_rm["created_rooms"], 1)

        # 8. One-click approve blue clears blue_pending to 0 while preserving yellow_locked!
        board_pre = self.storage.get_logistics_board(self.tid)
        self.assertEqual(board_pre["counts"]["blue_pending"], 1)
        self.assertEqual(board_pre["counts"]["yellow_locked"], 2)

        app_res = self.storage.approve_logistics_blue(self.tid)
        self.assertEqual(app_res["approved"], 1)
        board_post = self.storage.get_logistics_board(self.tid)
        self.assertEqual(board_post["counts"]["blue_pending"], 0)
        self.assertEqual(board_post["counts"]["yellow_locked"], 2)

    def test_conflicts_and_excel_export(self) -> None:
        self.storage.sync_logistics_guests(self.tid)
        # Create mixed-gender room (AGY) + over-span pickup transfer
        self.storage.upsert_logistics_items(
            self.tid,
            "trips",
            [
                {"guest_id": "一部::张三", "direction": "arrival", "transport_no": "CA101", "eta": "2026-12-10 10:00"},
                {"guest_id": "二部::王五", "direction": "arrival", "transport_no": "CA202", "eta": "2026-12-10 12:30"},
            ],
            actor="agent",
        )
        self.storage.upsert_logistics_items(
            self.tid,
            "transfers",
            [
                {
                    "transfer_id": "trf_1",
                    "direction": "pickup",
                    "label": "1号车",
                    "depart_time": "2026-12-10 11:00",
                    "capacity": 4,
                    "slots": [
                        {"type": "guest", "guest_id": "一部::张三"},
                        {"type": "guest", "guest_id": "二部::王五"},
                    ],
                }
            ],
            actor="agent",
        )
        self.storage.upsert_logistics_items(
            self.tid,
            "rooms",
            [
                {
                    "room_id": "rm_mix",
                    "hotel_name": "主酒店",
                    "room_type": "标间",
                    "capacity": 2,
                    "slots": [
                        {"type": "guest", "guest_id": "一部::张三"},
                        {"type": "guest", "guest_id": "二部::王五"},
                    ],
                }
            ],
            actor="agent",
        )
        self.storage.auto_assign_logistics(self.tid, "meals", meal_date="2026-12-10", meal_slot="晚餐", capacity=10)

        board = self.storage.get_logistics_board(self.tid)
        descs = "\n".join(c["desc"] for c in board["conflicts"])
        self.assertIn("异性合住", descs)
        self.assertIn("晚于接机发车时间", descs)
        self.assertIn("超过 90 分钟", descs)

        exp = self.storage.export_logistics_excel(self.tid, kind="all")
        self.assertEqual(len(exp["exported_paths"]), 3)
        for p_str in exp["exported_paths"]:
            self.assertTrue(Path(p_str).exists())


if __name__ == "__main__":
    unittest.main()
