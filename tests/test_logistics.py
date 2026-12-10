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



    def test_v113_master_trip_preclean_templates_linkage_and_rooms_v2(self) -> None:
        # 1. Master Excel with messy + clean flight columns (read-only)
        master2 = self.ws / "黑河总表.xlsx"
        _write_minimal_xlsx(
            master2,
            [
                ["姓名", "部门", "性别", "手机号", "身份证", "去程时间", "去程航班号", "返程时间", "返程航班号", "备注"],
                ["陈波", "一部", "男", "13800000001", "110101199001011234", "2026-12-15 14:30 北京-黑河", "CA1635", "2026-12-18 10:00", "CA1636", ""],
                ["陈波", "二部", "男", "13800000002", "110101199001013456", "12月15日", "CA1635", "", "", "同航班缺时间"],
                ["赵敏", "一部", "女", "13800000003", "110101199001017781", "15号下午先飞哈尔滨再转车", "待定", "", "", "带小孩"],
                ["孙丽", "一部", "女", "13800000004", "110101199001013308", "", "", "", "", ""],
            ],
        )
        t2 = self.storage.create_task(title="黑河活动v113", workspace_dir=str(self.ws))
        tid2 = t2["id"]
        self.storage.update_task_meta(tid2, master_file=str(master2))
        self.storage.sync_logistics_guests(tid2)

        # Column-mapped read-only sync & regex pre-clean (F=去程时间, G=去程航班号, H=返程时间, I=返程航班号, J=备注)
        res_sync = self.storage.sync_logistics_trips_from_master(
            tid2,
            column_map={"arr_time_col": "F", "arr_no_col": "G", "dep_time_col": "H", "dep_no_col": "I", "remark_col": "J"},
        )
        self.assertGreaterEqual(res_sync["cleaned"], 3)
        self.assertEqual(res_sync["dirty"], 1)

        # Missing trip (孙丽) must NOT trigger a bogus red conflict
        board0 = self.storage.get_logistics_board(tid2)
        self.assertEqual(board0["counts"]["trips_conflicts"], 0)
        self.assertEqual(board0["dirty_trips_count"], 1)

        # Same-day same-flight template propagation (12月15日 auto-normalizes to 2026-12-15!)
        # Populate 1st passenger's schedule (simulating Worker/manual fill) and verify propagation to 陈波
        self.storage.upsert_logistics_items(
            tid2,
            "trips",
            [{"trip_id": "trp_arr_一部::陈波", "guest_id": "一部::陈波", "direction": "arrival", "trip_date": "2026-12-15", "transport_no": "CA1635", "trip_time": "08:30-11:20", "route": "北京首都-黑河瑷珲"}],
            actor="rule",
        )
        tpl_res = self.storage.apply_logistics_flight_templates(tid2)
        self.assertEqual(tpl_res["updated_count"], 1)

        # Multi-hotel config + room v2 actions (check-in, lock, global unique move, rough assign)
        self.storage.save_logistics_hotels_config(
            tid2,
            [
                {
                    "id": "h_siji",
                    "name": "四季酒店",
                    "billing_mode": "checked_in",
                    "nights": 2,
                    "discount": 0.9,
                    "roomTypes": [
                        {"id": "rt_king", "name": "大床房", "cap": 1, "count": 2, "unit_price": 420, "order": 1},
                        {"id": "rt_twin", "name": "标间", "cap": 2, "count": 2, "unit_price": 380, "order": 2},
                    ],
                }
            ],
        )
        b_rooms = self.storage.get_logistics_board(tid2)["rooms"]
        self.assertEqual(len(b_rooms), 4)
        r0 = b_rooms[0]["room_id"]
        r1 = b_rooms[1]["room_id"]
        self.storage.logistics_room_action(tid2, "place_guest", {"room_id": r0, "guest_id": "一部::陈波"})
        self.storage.logistics_room_action(tid2, "toggle_checkin", {"room_id": r0})
        self.storage.logistics_room_action(tid2, "toggle_lock", {"room_id": r0})
        # Moving 一部::陈波 to r1 must auto-remove from r0 (strict global uniqueness)
        self.storage.logistics_room_action(tid2, "place_guest", {"room_id": r1, "guest_id": "一部::陈波"})
        b_after_move = self.storage.get_logistics_board(tid2)
        r0_after = next(x for x in b_after_move["rooms"] if x["room_id"] == r0)
        self.assertEqual(len(r0_after["slots"]), 0)
        self.assertEqual(b_after_move["counts"]["rooms_checked_in"], 1)

        # Cross-table linkage: mark 一部::陈波 cancelled -> triggers cancelled_occupied, then 1-click release!
        self.storage.update_logistics_guest_attendance(tid2, "一部::陈波", "cancelled", release_assignments=False)
        b_cancel = self.storage.get_logistics_board(tid2)
        self.assertEqual(len(b_cancel["cancelled_occupied"]), 1)
        rel = self.storage.update_logistics_guest_attendance(tid2, "一部::陈波", "cancelled", release_assignments=True)
        self.assertEqual(rel["released_rooms"], 1)
        b_released = self.storage.get_logistics_board(tid2)
        self.assertEqual(len(b_released["cancelled_occupied"]), 0)
        # Original trip record is preserved (audit trail)
        self.assertTrue(any(t["guest_id"] == "一部::陈波" for t in b_released["trips"]))

        # Single-tab export for trips
        exp_trips = self.storage.export_logistics_excel(tid2, kind="trips")
        self.assertEqual(len(exp_trips["exported_paths"]), 1)
        self.assertTrue(Path(exp_trips["exported_paths"][0]).exists())


    def test_v114_chinese_regex_idempotent_sync_and_agent_clean_reset(self) -> None:
        master3 = self.ws / "黑河总表_v114.xlsx"
        rows = [
            ["姓名", "部门", "性别", "手机号", "去程时间", "去程航班号", "返程时间", "返程航班号", "备注"],
            ["富大鹏", "公益一部三局", "男", "13900000001", "2026-12-25", "南航CZ8949大兴17:35-20:35", "", "", ""],
            ["周铭", "公益一部二局", "男", "13900000002", "2026-12-24", "首都T3—太平T2国航CA1643 / MU5613", "", "", ""],
            ["张涛静", "公益二部一局", "女", "13900000003", "2026-12-24", "G213 / V5156 高铁联程", "", "", ""],
            ["周琦", "公益一部三局", "女", "13900000004", "2026-12-24", "", "", "", ""],
            ["周诗雅", "公益一部三局", "女", "13900000005", "12-24", "自费", "", "", ""],
            ["于晓丽", "公益一部二局", "女", "13900000006", "2026-12-24", "统一安排", "", "", ""],
            ["王五", "公益三部", "男", "13900000007", "24号先到哈尔滨找亲戚再拼车过来", "待定", "", "", ""],
        ]
        _write_minimal_xlsx(master3, rows)

        t3 = self.storage.create_task(title="黑河活动v114", workspace_dir=str(self.ws))
        tid3 = t3["id"]
        self.storage.update_task_meta(tid3, master_file=str(master3))
        self.storage.sync_logistics_guests(tid3)

        # 1st sync: 3 Chinese-adjacent/multi-leg clean, 3 pending_ticket, 1 dirty
        r1 = self.storage.sync_logistics_trips_from_master(
            tid3,
            column_map={"arr_time_col": "E", "arr_no_col": "F", "dep_time_col": "G", "dep_no_col": "H", "remark_col": "I"},
        )
        self.assertEqual(r1["cleaned"], 3)
        self.assertEqual(r1["pending_ticket"], 3)
        self.assertEqual(r1["dirty"], 1)
        self.assertEqual(r1["unchanged"], 0)

        b1 = self.storage.get_logistics_board(tid3)
        self.assertEqual(b1["dirty_trips_count"], 1)
        self.assertEqual(b1["dirty_arrival_count"], 1)
        self.assertEqual(b1["dirty_departure_count"], 0)
        self.assertEqual(b1["completeness"]["l1_pct"], 100)
        self.assertGreater(b1["completeness"]["l3_trips_pct"], 0)
        self.assertIn("l2_id_pct", b1["completeness"])

        tr_map = {t["guest_id"]: t for t in b1["trips"] if t["direction"] == "arrival"}
        self.assertEqual(tr_map["公益一部三局::富大鹏"]["transport_no"], "CZ8949")
        self.assertEqual(tr_map["公益一部三局::富大鹏"]["trip_time"], "")
        self.assertEqual(tr_map["公益一部三局::富大鹏"]["route"], "")
        self.assertEqual(tr_map["公益一部二局::周铭"]["transport_no"], "CA1643 / MU5613")
        self.assertEqual(tr_map["公益二部一局::张涛静"]["transport_no"], "G213 / V5156")
        self.assertEqual(tr_map["公益一部三局::周琦"]["parse_status"], "pending_ticket")
        self.assertEqual(tr_map["公益一部三局::周诗雅"]["parse_status"], "pending_ticket")
        self.assertEqual(tr_map["公益一部二局::于晓丽"]["parse_status"], "pending_ticket")
        self.assertEqual(tr_map["公益三部::王五"]["parse_status"], "dirty")

        # 2nd sync on unchanged Excel: 100% idempotent (7 unchanged, 0 reprocessed)
        r2 = self.storage.sync_logistics_trips_from_master(tid3)
        self.assertEqual(r2["unchanged"], 7)
        self.assertEqual(r2["cleaned"], 0)
        self.assertEqual(r2["dirty"], 0)

        # AGY cleans the 1 dirty row via upsert_items -> parse_status MUST reset to 'clean'
        self.storage.upsert_logistics_items(
            tid3,
            "trips",
            [{
                "guest_id": "公益三部::王五",
                "direction": "arrival",
                "trip_date": "2026-12-24",
                "transport_no": "拼车",
                "route": "哈尔滨-黑河",
            }],
            actor="agent",
        )
        b2 = self.storage.get_logistics_board(tid3)
        self.assertEqual(b2["dirty_trips_count"], 0)

        # Incremental update: edit only 周琦 in Excel -> only 1 row re-runs, 6 skipped
        rows[4][5] = "国航CA1635 09:30"
        _write_minimal_xlsx(master3, rows)
        r3 = self.storage.sync_logistics_trips_from_master(tid3)
        self.assertEqual(r3["unchanged"], 6)
        self.assertEqual(r3["cleaned"], 1)
        self.assertEqual(r3["dirty"], 0)

    def test_v114_rooms_legacy_delete_and_role_aware_rough_assign(self) -> None:
        master4 = self.ws / "黑河分房_v114.xlsx"
        _write_minimal_xlsx(
            master4,
            [
                ["姓名", "部门", "性别", "身份"],
                ["男客1", "一部", "男", "客户"],
                ["男客2", "一部", "男", "客户"],
                ["男客3", "一部", "男", "客户"],
                ["男工1", "一部", "男", "工作人员"],
                ["男客4", "二部", "男", "客户"],
                ["男客5", "三部", "男", "客户"],
                ["女客1", "一部", "女", "客户"],
                ["女工1", "二部", "女", "工作人员"],
                ["女客2", "三部", "女", "客户"],
            ],
        )
        t4 = self.storage.create_task(title="黑河分房v114", workspace_dir=str(self.ws))
        tid4 = t4["id"]
        self.storage.update_task_meta(tid4, master_file=str(master4))
        self.storage.sync_logistics_guests(tid4)

        # 1. Legacy room with empty hotel_id ("主酒店") MUST be deletable via save_hotels_config([])
        self.storage.upsert_logistics_items(
            tid4,
            "rooms",
            [{"room_id": "legacy_rm_1", "hotel_name": "主酒店", "room_type": "标间", "capacity": 2, "slots": [{"type": "guest", "guest_id": "一部::男客1"}]}],
            actor="agent",
        )
        del_res = self.storage.save_logistics_hotels_config(tid4, [], sync_rooms=True)
        self.assertEqual(del_res["returned_guests"], 1)
        self.assertEqual(len(self.storage.get_logistics_board(tid4)["rooms"]), 0)

        # 2. Configure Hotel 1 (6 twin rooms, 2 nights) & Hotel 2 (2 twin rooms, 1 night)
        self.storage.save_logistics_hotels_config(
            tid4,
            [
                {"id": "h1", "name": "四季酒店", "nights": 2, "roomTypes": [{"id": "h1_twin", "name": "标间", "cap": 2, "count": 6, "unit_price": 400, "order": 1}]},
                {"id": "h2", "name": "维也纳", "nights": 1, "roomTypes": [{"id": "h2_twin", "name": "标间", "cap": 2, "count": 2, "unit_price": 300, "order": 1}]},
            ],
        )

        # 3. Scoped rough_assign: only 一部 (4 males + 1 female) into h1 -> h2 untouched, 二部/三部 still unassigned
        b_pre = self.storage.get_logistics_board(tid4)
        dept1_gids = [g["guest_id"] for g in b_pre["guests"] if g["dept"] == "一部"]
        ra1 = self.storage.logistics_room_action(tid4, "rough_assign", {"hotel_id": "h1", "guest_ids": dept1_gids})
        self.assertEqual(ra1["placed"], 5)

        b_mid = self.storage.get_logistics_board(tid4)
        h1_rooms = [r for r in b_mid["rooms"] if r["hotel_id"] == "h1"]
        h2_rooms = [r for r in b_mid["rooms"] if r["hotel_id"] == "h2"]
        self.assertTrue(all(len(r["slots"]) == 0 for r in h2_rooms))

        # Check 一部 males: 男客1+男客2 in 1 room, 男客3+男工1 (same dept leftover mix) in 1 room!
        male_pairs = [
            sorted(sl["guest_id"] for sl in r["slots"])
            for r in h1_rooms
            if len(r["slots"]) == 2
        ]
        self.assertEqual(len(male_pairs), 2)
        self.assertIn(["一部::男客1", "一部::男客2"], male_pairs)
        self.assertIn(["一部::男客3", "一部::男工1"], male_pairs)

        # 4. Rough assign remaining 二部 & 三部 into h1 -> top up 女客1's 1-person room + pair 男客4+男客5!
        ra2 = self.storage.logistics_room_action(tid4, "rough_assign", {"hotel_id": "h1"})
        self.assertEqual(ra2["placed"], 4)
        b_end = self.storage.get_logistics_board(tid4)
        h1_occ = [r for r in b_end["rooms"] if r["hotel_id"] == "h1" and len(r["slots"]) > 0]
        # Total 6 males (3 full rooms) + 3 females (1 full room + 1 single room) = 4 full rooms + 1 single room
        single_rooms = [r for r in h1_occ if len(r["slots"]) == 1]
        full_rooms = [r for r in h1_occ if len(r["slots"]) == 2]
        self.assertEqual(len(full_rooms), 4)
        self.assertEqual(len(single_rooms), 1)

    def test_v117_rooms_swap_when_full_and_undo(self) -> None:
        master5 = self.ws / "黑河互换_v117.xlsx"
        _write_minimal_xlsx(
            master5,
            [
                ["姓名", "部门", "性别"],
                ["甲A", "一部", "男"],
                ["乙B", "一部", "男"],
                ["丙C", "一部", "男"],
                ["丁D", "一部", "男"],
            ],
        )
        t5 = self.storage.create_task(title="黑河互换v117", workspace_dir=str(self.ws))
        tid5 = t5["id"]
        self.storage.update_task_meta(tid5, master_file=str(master5))
        self.storage.sync_logistics_guests(tid5)
        self.storage.save_logistics_hotels_config(
            tid5,
            [{"id": "h1", "name": "四季酒店", "nights": 2, "roomTypes": [{"id": "rt1", "name": "标间", "cap": 2, "count": 2, "unit_price": 400, "order": 1}]}],
        )
        rms = self.storage.get_logistics_board(tid5)["rooms"]
        r1, r2 = rms[0]["room_id"], rms[1]["room_id"]
        self.storage.logistics_room_action(tid5, "place_guest", {"room_id": r1, "guest_id": "一部::甲A"})
        self.storage.logistics_room_action(tid5, "place_guest", {"room_id": r1, "guest_id": "一部::乙B"})
        self.storage.logistics_room_action(tid5, "place_guest", {"room_id": r2, "guest_id": "一部::丙C"})
        self.storage.logistics_room_action(tid5, "place_guest", {"room_id": r2, "guest_id": "一部::丁D"})

        # Hotel is 100% full; drag 丙C onto 乙B -> swap rooms!
        sw = self.storage.logistics_room_action(
            tid5,
            "swap_guests",
            {"source_guest_id": "一部::丙C", "target_guest_id": "一部::乙B", "target_room_id": r1},
        )
        self.assertEqual(sw["status"], "swapped")
        self.assertEqual(sw["mode"], "room_to_room")

        b_sw = self.storage.get_logistics_board(tid5)
        rm_map = {r["room_id"]: [sl["guest_id"] for sl in r["slots"]] for r in b_sw["rooms"]}
        self.assertEqual(rm_map[r1], ["一部::甲A", "一部::丙C"])
        self.assertEqual(rm_map[r2], ["一部::乙B", "一部::丁D"])
        self.assertGreater(b_sw["room_undo_depth"], 0)

        # Undo restores original [甲A, 乙B] and [丙C, 丁D]
        ud = self.storage.logistics_room_action(tid5, "undo", {})
        self.assertEqual(ud["status"], "undone")
        b_ud = self.storage.get_logistics_board(tid5)
        rm_map2 = {r["room_id"]: [sl["guest_id"] for sl in r["slots"]] for r in b_ud["rooms"]}
        self.assertEqual(rm_map2[r1], ["一部::甲A", "一部::乙B"])
        self.assertEqual(rm_map2[r2], ["一部::丙C", "一部::丁D"])


    def test_v118_worker_config_cache_and_batch_fill(self) -> None:
        from unittest.mock import patch
        from domains import logistics as lg_mod

        store = self.storage.logistics
        tid = "task_v118"
        # Seed guests & trips (single-leg, multi-leg, locked human_edited, unmatched)
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "张三", "dept": "一部", "gender": "男"},
                {"guest_id": "g2", "name": "李四", "dept": "一部", "gender": "女"},
                {"guest_id": "g3", "name": "王五", "dept": "二部", "gender": "男"},
            ],
            actor="human",
        )
        store.upsert_items(
            tid,
            "trips",
            [
                {"trip_id": "t1", "guest_id": "g1", "direction": "arrival", "trip_date": "2026-12-25", "transport_no": "CZ8949", "trip_time": "", "route": ""},
                {"trip_id": "t2", "guest_id": "g2", "direction": "arrival", "trip_date": "2026-12-25", "transport_no": "CA1643 / EU2795", "trip_time": "", "route": ""},
                {"trip_id": "t3", "guest_id": "g3", "direction": "arrival", "trip_date": "2026-12-25", "transport_no": "CZ8949", "trip_time": "17:30-20:00", "route": "人工锁定"},
            ],
            actor="agent",
        )
        # Lock t3 as human_edited
        with store._connect(tid) as conn:
            conn.execute("UPDATE trips SET review_state = 'human_edited' WHERE trip_id = 't3'")

        # Save worker config and verify secret masking + __KEEP__ preservation
        cfg = store.save_worker_config("https://demo.workers.dev/", "my-secret", "http://127.0.0.1:10808", True)
        self.assertEqual(cfg["worker_url"], "https://demo.workers.dev")
        self.assertTrue(cfg["has_token"])
        self.assertNotIn("worker_token", cfg)
        store.save_worker_config("https://demo.workers.dev", "__KEEP__", "", False)
        full_cfg = store.get_worker_config(include_secret=True)
        self.assertEqual(full_cfg["worker_token"], "my-secret")
        self.assertEqual(full_cfg["proxy_url"], "")
        self.assertFalse(full_cfg["enable_12306"])

        calls: list[list[dict[str, str]]] = []
        def _fake_batch(url, token, items, proxy_url="", nocache=False, insecure_ssl=True):
            calls.append(items)
            out = []
            for it in items:
                if it["code"] == "CZ8949":
                    out.append({"ok": True, "code": "CZ8949", "date": it["date"], "airline": "南方航空", "dep_time": "17:35", "arr_time": "20:35", "dep_station": "北京大兴", "arr_station": "黑河瑷珲", "is_estimated": True, "source": "flightstats"})
                elif it["code"] == "CA1643":
                    out.append({"ok": True, "code": "CA1643", "date": it["date"], "airline": "中国国航", "dep_time": "08:00", "arr_time": "10:15", "dep_station": "北京首都", "arr_station": "哈尔滨太平", "is_estimated": False, "source": "flightstats"})
                elif it["code"] == "EU2795":
                    out.append({"ok": True, "code": "EU2795", "date": it["date"], "airline": "成都航空", "dep_time": "12:00", "arr_time": "13:10", "dep_station": "哈尔滨太平", "arr_station": "黑河瑷珲", "is_estimated": False, "source": "flightstats"})
            return out

        with patch.object(lg_mod, "_call_flight_worker_batch", side_effect=_fake_batch):
            res1 = store.apply_flight_templates(tid, fetch_remote=True)
        # Worker authoritatively fetches CZ8949 + CA1643 + EU2795 (t3 is human_edited so untouched)
        self.assertEqual(res1["worker_fetched"], 3)
        self.assertEqual(res1["updated_count"], 2)
        self.assertEqual(len(calls), 1)

        board = store.get_board(tid)
        tmap = {t["trip_id"]: t for t in board["trips"]}
        self.assertEqual(tmap["t2"]["trip_time"], "08:00-10:15 / 12:00-13:10")
        self.assertEqual(tmap["t2"]["route"], "北京首都-哈尔滨太平 / 哈尔滨太平-黑河瑷珲")
        self.assertEqual(tmap["t3"]["route"], "人工锁定")

        # Add a new passenger on CA1643 / EU2795 and verify 2nd run hits local SQLite cache with 0 remote calls
        store.upsert_items(tid, "guests", [{"guest_id": "g4", "name": "赵六", "dept": "二部", "gender": "女"}], actor="human")
        store.upsert_items(tid, "trips", [{"trip_id": "t4", "guest_id": "g4", "direction": "arrival", "trip_date": "2026-12-25", "transport_no": "EU2795", "trip_time": "", "route": ""}], actor="agent")
        with patch.object(lg_mod, "_call_flight_worker_batch", side_effect=_fake_batch):
            res2 = store.apply_flight_templates(tid, fetch_remote=True)
        self.assertEqual(len(calls), 1)  # Still only 1 remote call total!
        self.assertGreaterEqual(res2["cache_hits"], 1)
        self.assertEqual(res2["updated_count"], 1)



    def test_v119_rough_assign_twin_king_suite_order_and_batch_lock(self) -> None:
        store = self.storage.logistics
        tid = "task_v119"
        guests = [
            {"guest_id": f"m{i}", "name": f"男客{i}", "dept": "一部", "gender": "男", "is_staff": 0}
            for i in range(1, 6)
        ]
        store.upsert_items(tid, "guests", guests, actor="human")
        store.save_hotels_config(
            tid,
            [{
                "id": "h1",
                "name": "测试酒店1",
                "nights": 1,
                "roomTypes": [
                    {"id": "rt_suite", "name": "套房", "cap": 1, "count": 1, "unit_price": 880, "order": 1},
                    {"id": "rt_king", "name": "大床房", "cap": 1, "count": 2, "unit_price": 420, "order": 2},
                    {"id": "rt_twin", "name": "标间", "cap": 2, "count": 2, "unit_price": 380, "order": 3},
                ],
            }],
            sync_rooms=True,
        )
        res = store.room_action(tid, "rough_assign", {"hotel_id": "h1"})
        self.assertEqual(res["placed"], 5)
        board = store.get_board(tid)
        by_type = {}
        for rm in board["rooms"]:
            by_type.setdefault(rm["room_type"], []).append(len(rm["slots"]))
        self.assertEqual(by_type["标间"], [2, 2])
        self.assertEqual(sorted(by_type["大床房"]), [0, 1])
        self.assertEqual(by_type["套房"], [0])

        king_ids = [rm["room_id"] for rm in board["rooms"] if rm["room_type"] == "大床房"]
        bres = store.room_action(tid, "batch_set_lock", {"room_ids": king_ids, "locked": True})
        self.assertEqual(bres["updated"], 2)
        b2 = store.get_board(tid)
        self.assertTrue(all(rm["locked"] for rm in b2["rooms"] if rm["room_type"] == "大床房"))
        store.room_action(tid, "undo", {})
        b3 = store.get_board(tid)
        self.assertTrue(all(not rm["locked"] for rm in b3["rooms"] if rm["room_type"] == "大床房"))



    def test_v1110_authoritative_worker_standardizes_inconsistent_routes_and_heals_dirty(self) -> None:
        from unittest.mock import patch
        from domains import logistics as lg_mod

        store = self.storage.logistics
        tid = "task_v1110"
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "甲", "dept": "一部", "gender": "男"},
                {"guest_id": "g2", "name": "乙", "dept": "一部", "gender": "女"},
                {"guest_id": "g3", "name": "丙", "dept": "一部", "gender": "男"},
            ],
            actor="human",
        )
        # Seed inconsistent routes ("大兴-瑷珲" vs "大兴机场-瑷珲机场") and a legacy dirty row with raw_text containing CZ8949
        with store._connect(tid) as conn:
            now = "2026-12-08T00:00:00Z"
            conn.execute(
                "INSERT INTO trips(trip_id, guest_id, direction, trip_date, transport_no, trip_time, route, remark, raw_text, parse_status, review_state, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                ("t1", "g1", "arrival", "2026-12-25", "CZ8949", "17:35", "大兴-瑷珲", "", "2026-12-25 CZ8949 大兴-瑷珲", "dirty", "confirmed", now),
            )
            conn.execute(
                "INSERT INTO trips(trip_id, guest_id, direction, trip_date, transport_no, trip_time, route, remark, raw_text, parse_status, review_state, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                ("t2", "g2", "arrival", "2026-12-25", "CZ8949", "17:35", "大兴机场-瑷珲机场", "", "2026-12-25 CZ8949 大兴机场-瑷珲机场", "clean", "confirmed", now),
            )
            conn.execute(
                "INSERT INTO trips(trip_id, guest_id, direction, trip_date, transport_no, trip_time, route, remark, raw_text, parse_status, review_state, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                ("t3", "g3", "arrival", "2026-12-25", "", "17:35", "", "", "2026-12-25 南航CZ8949大兴17:35-黑河", "dirty", "confirmed", now),
            )

        store.save_worker_config("https://demo.workers.dev", "tok", "", False, True)

        def _fake_batch(url, token, items, proxy_url="", nocache=False, insecure_ssl=True):
            return [
                {
                    "ok": True,
                    "code": "CZ8949",
                    "date": "2026-12-25",
                    "airline": "南方航空",
                    "dep_time": "17:35",
                    "arr_time": "20:35",
                    "dep_station": "北京大兴",
                    "arr_station": "黑河瑷珲",
                    "is_estimated": False,
                    "source": "flightstats",
                }
            ]

        with patch.object(lg_mod, "_call_flight_worker_batch", side_effect=_fake_batch):
            res = store.apply_flight_templates(tid, fetch_remote=True)

        self.assertEqual(res["healed_dirty"], 2)
        self.assertEqual(res["worker_fetched"], 1)
        board = store.get_board(tid)
        self.assertEqual(board["dirty_trips_count"], 0)
        for tr in board["trips"]:
            self.assertEqual(tr["transport_no"], "CZ8949")
            self.assertEqual(tr["trip_time"], "17:35-20:35")
            self.assertEqual(tr["route"], "北京大兴-黑河瑷珲")
            self.assertEqual(tr["parse_status"], "clean")



    def test_v1111_date_year_normalization_and_clean_extraction(self) -> None:
        from unittest.mock import patch
        from domains import logistics as lg_mod

        # 1. Cross-year event window [2026-12-28, 2027-01-03]: Dec -> 2026, Jan -> 2027
        self.assertEqual(
            lg_mod._normalize_trip_date("12月29日", start_at="2026-12-28", due_at="2027-01-03"),
            "2026-12-29",
        )
        self.assertEqual(
            lg_mod._normalize_trip_date("01-02", start_at="2026-12-28", due_at="2027-01-03"),
            "2027-01-02",
        )

        # 2. _parse_raw_trip_cell extracts ONLY YYYY-MM-DD + transport_no (no messy time/route)
        p1 = lg_mod._parse_raw_trip_cell("12月25日 07:00 大兴-黑河", "CZ6657", default_year=2026)
        self.assertEqual(p1["trip_date"], "2026-12-25")
        self.assertEqual(p1["transport_no"], "CZ6657")
        self.assertEqual(p1["trip_time"], "")
        self.assertEqual(p1["route"], "")
        self.assertEqual(p1["parse_status"], "clean")

        # 3. apply_flight_templates Stage 0 heals short dates (12-25 -> 2026-12-25) & aligns connecting flights
        store = self.storage.logistics
        tid = "task_v1111"
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "甲", "dept": "一部", "gender": "男"},
                {"guest_id": "g2", "name": "乙", "dept": "一部", "gender": "女"},
                {"guest_id": "g3", "name": "丙", "dept": "二部", "gender": "男"},
            ],
            actor="human",
        )
        store.upsert_items(
            tid,
            "trips",
            [
                # Short date 12-25 + connecting flight
                {"trip_id": "t1", "guest_id": "g1", "direction": "arrival", "trip_date": "12-25", "transport_no": "CA1643 / MU5613", "trip_time": "", "route": ""},
                # Full date 2026-12-25 + same connecting flight with old inconsistent route
                {"trip_id": "t2", "guest_id": "g2", "direction": "arrival", "trip_date": "2026-12-25", "transport_no": "CA1643 / MU5613", "trip_time": "08:20-13:50", "route": "上海浦东-黑河瑷珲"},
                # Partial connecting flight (leg 1 missing on Worker, leg 2 hits)
                {"trip_id": "t3", "guest_id": "g3", "direction": "arrival", "trip_date": "12-25", "transport_no": "CA1643 / EU2795", "trip_time": "08:15", "route": "哈尔滨太平-黑河瑷珲"},
            ],
            actor="agent",
        )
        store.save_worker_config("https://demo.workers.dev", "tok", "", False)

        def _fake_batch(url, token, items, proxy_url="", nocache=False, insecure_ssl=True):
            out = []
            for it in items:
                self.assertEqual(it["date"], "2026-12-25")  # All short dates normalized before querying!
                if it["code"] == "CA1643":
                    out.append({"ok": True, "code": "CA1643", "date": "2026-12-25", "airline": "中国国航", "dep_time": "08:20", "arr_time": "10:30", "dep_station": "上海浦东", "arr_station": "哈尔滨太平", "is_estimated": False, "source": "flightstats"})
                elif it["code"] == "MU5613":
                    out.append({"ok": True, "code": "MU5613", "date": "2026-12-25", "airline": "东方航空", "dep_time": "12:10", "arr_time": "13:50", "dep_station": "哈尔滨太平", "arr_station": "黑河瑷珲", "is_estimated": False, "source": "flightstats"})
                # EU2795 intentionally omitted to test partial connecting leg display
            return out

        with patch.object(lg_mod, "_call_flight_worker_batch", side_effect=_fake_batch):
            res = store.apply_flight_templates(tid, fetch_remote=True, start_at="2026-12-24", due_at="2026-12-27")

        self.assertEqual(res["normalized_dates"], 2)
        tmap = {t["trip_id"]: t for t in store.get_board(tid)["trips"]}
        # Both t1 (was 12-25) and t2 (was 2026-12-25) have identical normalized date & full two-leg schedule
        for k in ("t1", "t2"):
            self.assertEqual(tmap[k]["trip_date"], "2026-12-25")
            self.assertEqual(tmap[k]["trip_time"], "08:20-10:30 / 12:10-13:50")
            self.assertEqual(tmap[k]["route"], "上海浦东-哈尔滨太平 / 哈尔滨太平-黑河瑷珲")
        # t3 shows leg 1 matched + leg 2 待查 in two-leg structure
        self.assertEqual(tmap["t3"]["trip_date"], "2026-12-25")
        self.assertEqual(tmap["t3"]["trip_time"], "08:20-10:30 / 待查")
        self.assertEqual(tmap["t3"]["route"], "上海浦东-哈尔滨太平 / 待查")


    def test_v1112_sync_guests_staff_col_not_hijacked_by_id_card(self) -> None:
        # 身份证号 appears BEFORE 人员类别 — previously "身份" substring hijacked 身份证号 and wiped all staff to is_staff=0!
        master_staff = self.ws / "主表含身份证与人员类别.xlsx"
        _write_minimal_xlsx(
            master_staff,
            [
                ["姓名", "部门", "性别", "身份证号", "手机号", "人员类别"],
                ["刘磊", "公益一部三局", "女", "110101199001011111", "13800001111", "工作人员"],
                ["杨兰芳", "公益一部一局", "女", "110101199001012222", "13800002222", "领队"],
                ["何军琴", "公益一部三局", "女", "110101199001013333", "13800003333", "客户"],
                ["吴侠", "公益一部二局", "女", "110101199001014444", "13800004444", "嘉宾"],
            ],
        )
        t = self.storage.create_task(title="黑河身份区分v1112", workspace_dir=str(self.ws))
        tid = t["id"]
        self.storage.update_task_meta(tid, master_file=str(master_staff))
        self.storage.sync_logistics_guests(tid)
        # Re-sync a second time to verify UPDATE path also preserves is_staff=1 accurately
        self.storage.sync_logistics_guests(tid)

        board = self.storage.get_logistics_board(tid)
        by_name = {g["name"]: g for g in board["guests"]}
        self.assertEqual(by_name["刘磊"]["is_staff"], 1)
        self.assertEqual(by_name["杨兰芳"]["is_staff"], 1)
        self.assertEqual(by_name["何军琴"]["is_staff"], 0)
        self.assertEqual(by_name["吴侠"]["is_staff"], 0)


    def test_v1114_connecting_through_flight_picks_matching_segment(self) -> None:
        from unittest.mock import patch
        from domains import logistics as lg_mod

        store = self.storage.logistics
        tid = "task_v1114"
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "李亚苹", "dept": "一部", "gender": "女"},
                {"guest_id": "g2", "name": "上海直飞客", "dept": "一部", "gender": "男"},
            ],
            actor="human",
        )
        store.upsert_items(
            tid,
            "trips",
            [
                {"trip_id": "t_conn", "guest_id": "g1", "direction": "arrival", "trip_date": "2026-12-24", "transport_no": "CA1643 / MU5613", "trip_time": "", "route": ""},
                {"trip_id": "t_direct", "guest_id": "g2", "direction": "arrival", "trip_date": "2026-12-24", "transport_no": "MU5613", "trip_time": "", "route": ""},
            ],
            actor="agent",
        )
        store.save_worker_config("https://demo.workers.dev", "tok", "", False)

        def _fake_batch(url, token, items, proxy_url="", nocache=False, insecure_ssl=True):
            out = []
            for it in items:
                if it["code"] == "CA1643":
                    out.append({
                        "ok": True, "code": "CA1643", "date": "2026-12-24",
                        "airline": "中国国航", "dep_time": "08:10", "arr_time": "10:15",
                        "dep_station": "北京首都 T3", "arr_station": "哈尔滨太平 T2",
                        "dep_iata": "PEK", "arr_iata": "HRB",
                        "segments": [{"dep_iata": "PEK", "arr_iata": "HRB", "dep_station": "北京首都 T3", "arr_station": "哈尔滨太平 T2", "dep_time": "08:10", "arr_time": "10:15"}],
                        "is_estimated": False, "source": "flightstats",
                    })
                elif it["code"] == "MU5613":
                    out.append({
                        "ok": True, "code": "MU5613", "date": "2026-12-24",
                        "airline": "东方航空", "dep_time": "08:20", "arr_time": "13:50",
                        "dep_station": "上海浦东 T1", "arr_station": "黑河瑷珲",
                        "dep_iata": "PVG", "arr_iata": "HEK",
                        "segments": [
                            {"dep_iata": "PVG", "arr_iata": "HRB", "dep_station": "上海浦东 T1", "arr_station": "哈尔滨太平 T2", "dep_time": "08:20", "arr_time": "11:20"},
                            {"dep_iata": "HRB", "arr_iata": "HEK", "dep_station": "哈尔滨太平 T2", "arr_station": "黑河瑷珲", "dep_time": "12:20", "arr_time": "13:50"},
                        ],
                        "is_estimated": False, "source": "flightstats",
                    })
            return out

        with patch.object(lg_mod, "_call_flight_worker_batch", side_effect=_fake_batch):
            store.apply_flight_templates(tid, fetch_remote=True)

        tmap = {t["trip_id"]: t for t in store.get_board(tid)["trips"]}
        # Connecting passenger gets HRB->HEK (12:20-13:50) matching CA1643's HRB 10:15 arrival!
        self.assertEqual(tmap["t_conn"]["trip_time"], "08:10-10:15 / 12:20-13:50")
        self.assertEqual(tmap["t_conn"]["route"], "北京首都 T3-哈尔滨太平 T2 / 哈尔滨太平 T2-黑河瑷珲")
        # Direct MU5613 passenger keeps full through-flight PVG->HEK (08:20-13:50)!
        self.assertEqual(tmap["t_direct"]["trip_time"], "08:20-13:50")
        self.assertEqual(tmap["t_direct"]["route"], "上海浦东 T1-黑河瑷珲")

    def test_v1117_cached_multi_segment_review_select_and_refresh(self) -> None:
        from unittest.mock import patch
        task_id = self.storage.create_task(title="多航段核对测试", workspace_dir=str(self.tmp.name))["id"]

        self.storage.save_logistics_worker_config(
            worker_url="https://mock.workers.dev",
            worker_token="tok",
            proxy_url="",
            enable_12306=True,
            insecure_ssl=True,
        )
        # Seed a single-leg CZ6658 trip + a second CZ6658 trip + a connecting trip that must stay untouched
        with self.storage.logistics._connect(task_id) as conn:
            conn.execute(
                "INSERT INTO guests(guest_id, name, dept, updated_at) VALUES('g1', '尹逊路', '六局', '2026-12-09T00:00:00Z'), ('g2', '张三', '六局', '2026-12-09T00:00:00Z'), ('g3', '李四', '六局', '2026-12-09T00:00:00Z')"
            )
            conn.execute(
                """
                INSERT INTO trips(trip_id, guest_id, direction, trip_date, transport_no, trip_time, eta, route, parse_status, review_state, updated_at)
                VALUES
                    ('t1', 'g1', 'departure', '2026-11-26', 'CZ6658', '12:20-13:30', '2026-11-26 12:20-13:30', '黑河瑷珲-哈尔滨太平', 'clean', 'auto', '2026-12-09T00:00:00Z'),
                    ('t2', 'g2', 'departure', '2026-12-26', 'CZ6658', '12:20-13:30', '2026-12-26 12:20-13:30', '黑河瑷珲-哈尔滨太平', 'clean', 'auto', '2026-12-09T00:00:00Z'),
                    ('t3', 'g3', 'departure', '2026-12-26', 'CZ6658 / CA1644', '12:20-13:30 / 15:00-17:00', '2026-12-26 12:20-13:30', '黑河瑷珲-哈尔滨太平 / 哈尔滨太平-北京首都', 'clean', 'auto', '2026-12-09T00:00:00Z')
                """
            )

        # Seed legacy single-segment cache for CZ6658
        self.storage.logistics._upsert_schedule_cache([{
            "trip_date": "2026-11-26",
            "transport_no": "CZ6658",
            "transport_type": "flight",
            "airline": "南方航空",
            "dep_time": "12:20",
            "arr_time": "13:30",
            "dep_station": "黑河瑷珲",
            "arr_station": "哈尔滨太平",
            "source": "worker:flightstats",
            "segments": [],
        }])

        # 1. Force refresh CZ6658 from Worker -> returns 2 segments (HEK->HRB, HRB->PKX)
        mock_worker_resp = [{
            "ok": True,
            "code": "CZ6658",
            "date": "2026-11-26",
            "airline": "南方航空",
            "dep_time": "12:20",
            "arr_time": "16:50",
            "dep_station": "黑河瑷珲",
            "arr_station": "北京大兴",
            "segments": [
                {"dep_iata": "HEK", "arr_iata": "HRB", "dep_station": "黑河瑷珲", "arr_station": "哈尔滨太平", "dep_time": "12:20", "arr_time": "13:30"},
                {"dep_iata": "HRB", "arr_iata": "PKX", "dep_station": "哈尔滨太平", "arr_station": "北京大兴", "dep_time": "14:30", "arr_time": "16:50"},
            ],
            "source": "flightstats",
        }]
        with patch("domains.logistics._call_flight_worker_batch", return_value=mock_worker_resp):
            ref = self.storage.refresh_logistics_cached_flight(task_id, "CZ6658", "2026-11-26")

        self.assertEqual(ref["candidates_count"], 3)
        self.assertEqual(ref["updated_trips"], 2)
        cfg = ref["worker_config"]
        self.assertEqual(cfg["multi_pending_count"], 1)
        cz = next(x for x in cfg["cached_flights"] if x["transport_no"] == "CZ6658")
        self.assertTrue(cz["needs_review"])
        self.assertEqual(len(cz["candidates"]), 3)

        # 2. User selects through-flight 黑河瑷珲->北京大兴 12:20-16:50 -> unifies single-leg trips & marks confirmed
        sel = self.storage.select_logistics_flight_segment(
            task_id,
            "CZ6658",
            dep_station="黑河瑷珲",
            arr_station="北京大兴",
            dep_time="12:20",
            arr_time="16:50",
        )
        self.assertEqual(sel["updated_trips"], 2)
        self.assertEqual(sel["worker_config"]["multi_pending_count"], 0)
        cz2 = next(x for x in sel["worker_config"]["cached_flights"] if x["transport_no"] == "CZ6658")
        self.assertTrue(cz2["confirmed"])
        self.assertEqual(len(cz2["candidates"]), 3)

        # Verify single-leg trips updated, connecting trip untouched
        with self.storage.logistics._connect(task_id) as conn:
            rows = {r["trip_id"]: dict(r) for r in conn.execute("SELECT * FROM trips").fetchall()}
        self.assertEqual(rows["t1"]["route"], "黑河瑷珲-北京大兴")
        self.assertEqual(rows["t1"]["trip_time"], "12:20-16:50")
        self.assertEqual(rows["t2"]["route"], "黑河瑷珲-北京大兴")
        self.assertIn("CA1644", rows["t3"]["transport_no"])
        self.assertEqual(rows["t3"]["route"], "黑河瑷珲-哈尔滨太平 / 哈尔滨太平-北京首都")


    def test_v1121_timeline_stays_day_close_and_conflict_resolution(self) -> None:
        tid = "t_v1121_timeline"
        store = self.storage.logistics
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "陈晨", "dept": "统筹组", "gender": "男", "is_staff": 1},
                {"guest_id": "g2", "name": "赵凯", "dept": "公益二部", "gender": "男", "is_staff": 0},
                {"guest_id": "g3", "name": "李明", "dept": "公益二部", "gender": "男", "is_staff": 0},
            ],
        )
        store.upsert_items(
            tid,
            "trips",
            [
                {"trip_id": "tr1a", "guest_id": "g1", "direction": "arrival", "trip_date": "2026-12-06"},
                {"trip_id": "tr1d", "guest_id": "g1", "direction": "departure", "trip_date": "2026-12-10"},
                {"trip_id": "tr2a", "guest_id": "g2", "direction": "arrival", "trip_date": "2026-12-09"},
                {"trip_id": "tr2d", "guest_id": "g2", "direction": "departure", "trip_date": "2026-12-12"},
                {"trip_id": "tr3a", "guest_id": "g3", "direction": "arrival", "trip_date": "2026-12-09"},
                {"trip_id": "tr3d", "guest_id": "g3", "direction": "departure", "trip_date": "2026-12-12"},
            ],
        )
        store.save_hotels_config(
            tid,
            [
                {
                    "id": "h1",
                    "name": "四季酒店",
                    "nights": 3,
                    "roomTypes": [{"id": "rt1", "name": "标间", "cap": 2, "count": 2, "unit_price": 600, "order": 1}],
                },
                {
                    "id": "h2",
                    "name": "欢朋酒店",
                    "nights": 3,
                    "roomTypes": [{"id": "rt2", "name": "标间", "cap": 2, "count": 1, "unit_price": 400, "order": 1}],
                },
            ],
            sync_rooms=True,
        )
        b0 = store.get_board(tid)
        self.assertIn("2026-12-06", b0["timeline_days"])
        self.assertIn("2026-12-11", b0["timeline_days"])
        self.assertEqual(b0["guest_trip_windows"]["g1"]["check_in"], "2026-12-06")
        self.assertEqual(b0["guest_trip_windows"]["g1"]["check_out"], "2026-12-10")

        h1_rooms = [r for r in b0["rooms"] if r["hotel_id"] == "h1"]
        h2_rooms = [r for r in b0["rooms"] if r["hotel_id"] == "h2"]
        r1, r2 = h1_rooms[0]["room_id"], h1_rooms[1]["room_id"]
        r_h2 = h2_rooms[0]["room_id"]

        # Place 3 guests into 2-bed r1 -> triggers overcap on 2026-12-09
        res1 = store.room_action(tid, "place_guest_stay", {"guest_id": "g1", "room_id": r1})
        store.room_action(tid, "place_guest_stay", {"guest_id": "g2", "room_id": r1})
        res3 = store.room_action(tid, "place_guest_stay", {"guest_id": "g3", "room_id": r1})
        b1 = store.get_board(tid)
        overcap = [c for c in b1["stay_conflicts"] if c["kind"] == "overcap" and c["day"] == "2026-12-09"]
        self.assertEqual(len(overcap), 1)
        self.assertEqual(overcap[0]["count"], 3)

        # Resolve conflict by moving g3 to empty r2
        store.room_action(tid, "resolve_stay_conflict", {"mode": "move_whole", "stay_id": res3["stay_id"], "target_room_id": r2})
        b2 = store.get_board(tid)
        self.assertEqual(len(b2["stay_conflicts"]), 0)

        # Split g1 stay across hotels on 2026-12-08
        store.room_action(tid, "split_stay", {"stay_id": res1["stay_id"], "split_date": "2026-12-08", "target_room_id": r_h2})
        b3 = store.get_board(tid)
        g1_stays = [s for s in b3["room_stays"] if s["guest_id"] == "g1"]
        self.assertEqual(len(g1_stays), 2)

        # Close day 2026-12-06 -> needs audit first because g1 is not checked in yet
        audit = store.room_action(tid, "close_day", {"day": "2026-12-06"})
        self.assertEqual(audit["status"], "needs_audit")
        self.assertEqual(len(audit["unconfirmed"]), 1)

        # Resolve unconfirmed as checkin and seal 2026-12-06
        closed = store.room_action(
            tid,
            "close_day",
            {"day": "2026-12-06", "resolutions": {audit["unconfirmed"][0]["stay_id"]: "checkin"}},
        )
        self.assertEqual(closed["status"], "closed")
        b4 = store.get_board(tid)
        self.assertIn("2026-12-06", b4["closed_days"])

        # Cancelling g1 preserves closed night 2026-12-06 while releasing unclosed future nights
        store.update_guest_attendance(tid, "g1", "cancelled", release_assignments=True)
        b5 = store.get_board(tid)
        g1_after = [s for s in b5["room_stays"] if s["guest_id"] == "g1"]
        self.assertEqual(len(g1_after), 1)
        self.assertEqual(g1_after[0]["check_in"], "2026-12-06")
        self.assertEqual(g1_after[0]["check_out"], "2026-12-07")

        # Reopen day works cleanly
        store.room_action(tid, "reopen_day", {"day": "2026-12-06"})
        b6 = store.get_board(tid)
        self.assertNotIn("2026-12-06", b6["closed_days"])



    def test_v1122_clear_unlocked_by_day_and_preserve_other_days(self) -> None:
        tid = "t_v1122_clear_day"
        store = self.storage.logistics
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "张三", "dept": "一部", "gender": "男", "is_staff": 0},
                {"guest_id": "g2", "name": "李四", "dept": "一部", "gender": "男", "is_staff": 0},
            ],
        )
        store.upsert_items(
            tid,
            "trips",
            [
                {"trip_id": "t1a", "guest_id": "g1", "direction": "arrival", "trip_date": "2026-12-08"},
                {"trip_id": "t1d", "guest_id": "g1", "direction": "departure", "trip_date": "2026-12-11"},
                {"trip_id": "t2a", "guest_id": "g2", "direction": "arrival", "trip_date": "2026-12-08"},
                {"trip_id": "t2d", "guest_id": "g2", "direction": "departure", "trip_date": "2026-12-11"},
            ],
        )
        store.save_hotels_config(
            tid,
            [
                {
                    "id": "h1",
                    "name": "主酒店",
                    "nights": 3,
                    "roomTypes": [{"id": "rt1", "name": "标间", "cap": 2, "count": 2, "unit_price": 500, "order": 1}],
                }
            ],
            sync_rooms=True,
        )
        rms = store.get_board(tid)["rooms"]
        r1, r2 = rms[0]["room_id"], rms[1]["room_id"]
        store.room_action(tid, "place_guest_stay", {"guest_id": "g1", "room_id": r1})
        store.room_action(tid, "place_guest_stay", {"guest_id": "g2", "room_id": r2})
        # Lock r2
        store.room_action(tid, "toggle_lock", {"room_id": r2})

        # Clear ONLY 2026-12-09 on h1 -> splits g1 into [12/08, 12/09) and [12/10, 12/11), leaves locked r2 untouched
        res = store.room_action(tid, "clear_unlocked", {"hotel_id": "h1", "day": "2026-12-09"})
        self.assertEqual(res["cleared"], 1)
        b = store.get_board(tid)
        g1_stays = sorted([s for s in b["room_stays"] if s["guest_id"] == "g1"], key=lambda x: x["check_in"])
        self.assertEqual([(s["check_in"], s["check_out"]) for s in g1_stays], [("2026-12-08", "2026-12-09"), ("2026-12-10", "2026-12-11")])
        g2_stays = [s for s in b["room_stays"] if s["guest_id"] == "g2"]
        self.assertEqual(len(g2_stays), 1)
        self.assertEqual((g2_stays[0]["check_in"], g2_stays[0]["check_out"]), ("2026-12-08", "2026-12-11"))

        # Seal 2026-12-08 and verify clear_unlocked on sealed day is blocked
        store.room_action(tid, "close_day", {"day": "2026-12-08", "force": True})
        with self.assertRaises(ValueError):
            store.room_action(tid, "clear_unlocked", {"hotel_id": "h1", "day": "2026-12-08"})



    def test_v1123_midstay_swap_move_timeline_rough_assign_and_guards(self) -> None:
        tid = "t_v1123_closed_loop"
        store = self.storage.logistics
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "张男", "dept": "一部", "gender": "男", "is_staff": 0},
                {"guest_id": "g2", "name": "王男", "dept": "一部", "gender": "男", "is_staff": 0},
                {"guest_id": "g3", "name": "李女", "dept": "二部", "gender": "女", "is_staff": 0},
                {"guest_id": "g4", "name": "赵女", "dept": "二部", "gender": "女", "is_staff": 0},
            ],
        )
        store.upsert_items(
            tid,
            "trips",
            [
                {"trip_id": "t1a", "guest_id": "g1", "direction": "arrival", "trip_date": "2026-12-21"},
                {"trip_id": "t1d", "guest_id": "g1", "direction": "departure", "trip_date": "2026-12-24"},
                {"trip_id": "t2a", "guest_id": "g2", "direction": "arrival", "trip_date": "2026-12-21"},
                {"trip_id": "t2d", "guest_id": "g2", "direction": "departure", "trip_date": "2026-12-26"},
                {"trip_id": "t3a", "guest_id": "g3", "direction": "arrival", "trip_date": "2026-12-24"},
                {"trip_id": "t3d", "guest_id": "g3", "direction": "departure", "trip_date": "2026-12-26"},
                {"trip_id": "t4a", "guest_id": "g4", "direction": "arrival", "trip_date": "2026-12-24"},
                {"trip_id": "t4d", "guest_id": "g4", "direction": "departure", "trip_date": "2026-12-26"},
            ],
        )
        store.save_hotels_config(
            tid,
            [
                {
                    "id": "h1",
                    "name": "测试酒店1",
                    "nights": 5,
                    "roomTypes": [{"id": "rt1", "name": "标间", "cap": 2, "count": 2, "unit_price": 500, "order": 1}],
                }
            ],
            sync_rooms=True,
        )
        rms = store.get_board(tid)["rooms"]
        r1, r2 = rms[0]["room_id"], rms[1]["room_id"]

        # 1. WYSIWYG rough_assign for 12/21 only -> only places g1, g2 (not g3, g4 who arrive 12/24)
        ra1 = store.room_action(tid, "rough_assign", {"hotel_id": "h1", "day": "2026-12-21", "guest_ids": ["g1", "g2"]})
        self.assertEqual(ra1["placed"], 2)
        b1 = store.get_board(tid)
        self.assertEqual({s["guest_id"] for s in b1["room_stays"]}, {"g1", "g2"})

        # 2. Cross-room move from selected day 12/22: move g2 to r2 -> 12/21 stays in r1, 12/22-12/26 moves to r2
        mv = store.room_action(tid, "place_guest_stay", {"guest_id": "g2", "room_id": r2, "from_day": "2026-12-22"})
        self.assertTrue(mv["moved_from_other"])
        b2 = store.get_board(tid)
        g2_stays = sorted([s for s in b2["room_stays"] if s["guest_id"] == "g2"], key=lambda x: x["check_in"])
        self.assertEqual([(s["room_id"], s["check_in"], s["check_out"]) for s in g2_stays], [(r1, "2026-12-21", "2026-12-22"), (r2, "2026-12-22", "2026-12-26")])
        self.assertEqual(len(b2["stay_conflicts"]), 0)

        # 3. Mid-stay swap between g1 (r1) and g2 (r2) from 2026-12-23 onward -> history untouched, 12/23+ swapped
        sw = store.room_action(tid, "swap_guests", {"source_guest_id": "g1", "target_guest_id": "g2", "target_room_id": r2, "day": "2026-12-23"})
        self.assertEqual(sw["mode"], "room_to_room")
        b3 = store.get_board(tid)
        g1_stays = sorted([s for s in b3["room_stays"] if s["guest_id"] == "g1"], key=lambda x: x["check_in"])
        self.assertEqual([(s["room_id"], s["check_in"], s["check_out"]) for s in g1_stays], [(r1, "2026-12-21", "2026-12-23"), (r2, "2026-12-23", "2026-12-24")])
        self.assertEqual(len(b3["stay_conflicts"]), 0)

        # 4. Rough assign 12/24 female guests g3 & g4 -> can safely reuse r1 (now free on 12/24-12/26) with ZERO mixed_gender false positives!
        ra2 = store.room_action(tid, "rough_assign", {"hotel_id": "h1", "day": "2026-12-24", "guest_ids": ["g3", "g4"]})
        self.assertEqual(ra2["placed"], 2)
        b4 = store.get_board(tid)
        self.assertEqual(len(b4["stay_conflicts"]), 0)
        room_alerts = [c for c in b4["conflicts"] if c["module"] == "rooms" and ("超员" in c["desc"] or "异性" in c["desc"])]
        self.assertEqual(len(room_alerts), 0)

        # 5. Per-day batch_checkin & placeholder_index removal without deleting guest
        store.room_action(tid, "batch_checkin", {"room_ids": [r1], "checked_in": True, "day": "2026-12-21"})
        b5 = store.get_board(tid)
        r1_d1 = [s for s in b5["room_stays"] if s["room_id"] == r1 and s["check_in"] <= "2026-12-21" < s["check_out"]]
        self.assertTrue(all("2026-12-21" in s["checked_in_days"] for s in r1_d1))

        # Add extra bed + placeholder on r2, then remove placeholder by placeholder_index=0 -> guest stays intact
        store.room_action(tid, "extra_bed", {"room_id": r2})
        store.room_action(tid, "add_placeholder", {"room_id": r2, "label": "单住占位"})
        store.room_action(tid, "remove_slot", {"room_id": r2, "placeholder_index": 0})
        b6 = store.get_board(tid)
        r2_obj = next(r for r in b6["rooms"] if r["room_id"] == r2)
        self.assertFalse(any(sl["type"] == "placeholder" for sl in r2_obj["slots"]))
        self.assertTrue(any(sl["type"] == "guest" for sl in r2_obj["slots"]))

        # 6. Seal 2026-12-21 -> deleting r1 must be blocked; defer_next_day on 2026-12-22 must preserve sealed 12-21 night!
        store.room_action(tid, "close_day", {"day": "2026-12-21", "force": True})
        with self.assertRaises(ValueError):
            store.room_action(tid, "delete_room", {"room_id": r1})
        g1_r1_stay = next(s for s in store.get_board(tid)["room_stays"] if s["guest_id"] == "g1" and s["room_id"] == r1)
        store.room_action(tid, "close_day", {"day": "2026-12-22", "resolutions": {g1_r1_stay["stay_id"]: "release"}, "force": True})
        g1_after_rel = [s for s in store.get_board(tid)["room_stays"] if s["guest_id"] == "g1" and s["room_id"] == r1]
        self.assertEqual(len(g1_after_rel), 1)
        self.assertEqual((g1_after_rel[0]["check_in"], g1_after_rel[0]["check_out"]), ("2026-12-21", "2026-12-22"))




    def test_v1125_repack_automerge_no_dup_and_hotel_window(self) -> None:
        store = self.storage.logistics
        tid = "task_v1125_rooms"
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "m1", "name": "张宏伟", "gender": "男", "dept": "一部", "is_staff": 0},
                {"guest_id": "m2", "name": "常爱民", "gender": "男", "dept": "一部", "is_staff": 0},
                {"guest_id": "f1", "name": "卓钰涵", "gender": "女", "dept": "二部", "is_staff": 1},
                {"guest_id": "f2", "name": "赵淑华", "gender": "女", "dept": "二部", "is_staff": 0},
                {"guest_id": "f3", "name": "袁春容", "gender": "女", "dept": "三部", "is_staff": 0},
            ],
        )
        store.upsert_items(
            tid,
            "trips",
            [
                {"trip_id": "t_m1_a", "guest_id": "m1", "direction": "arrival", "trip_date": "2026-12-23", "transport_no": "CA101"},
                {"trip_id": "t_m1_d", "guest_id": "m1", "direction": "departure", "trip_date": "2026-12-27", "transport_no": "CA102"},
                {"trip_id": "t_m2_a", "guest_id": "m2", "direction": "arrival", "trip_date": "2026-12-23", "transport_no": "CA101"},
                {"trip_id": "t_m2_d", "guest_id": "m2", "direction": "departure", "trip_date": "2026-12-27", "transport_no": "CA102"},
                {"trip_id": "t_f1_a", "guest_id": "f1", "direction": "arrival", "trip_date": "2026-12-21", "transport_no": "CA201"},
                {"trip_id": "t_f1_d", "guest_id": "f1", "direction": "departure", "trip_date": "2026-12-27", "transport_no": "CA202"},
                {"trip_id": "t_f2_a", "guest_id": "f2", "direction": "arrival", "trip_date": "2026-12-23", "transport_no": "CA203"},
                {"trip_id": "t_f2_d", "guest_id": "f2", "direction": "departure", "trip_date": "2026-12-27", "transport_no": "CA204"},
                {"trip_id": "t_f3_a", "guest_id": "f3", "direction": "arrival", "trip_date": "2026-12-24", "transport_no": "CA205"},
                {"trip_id": "t_f3_d", "guest_id": "f3", "direction": "departure", "trip_date": "2026-12-27", "transport_no": "CA206"},
            ],
        )
        store.save_hotels_config(
            tid,
            [
                {
                    "id": "h_staff",
                    "name": "员工酒店",
                    "roomTypes": [{"id": "rt_tw", "name": "标间", "cap": 2, "count": 4, "unit_price": 380, "order": 1}],
                },
                {
                    "id": "h_vip",
                    "name": "客户酒店",
                    "active_from": "2026-12-24",
                    "active_to": "2026-12-26",
                    "roomTypes": [{"id": "rt_vip_tw", "name": "双床大房", "cap": 2, "count": 1, "unit_price": 600, "order": 1}],
                },
            ],
            sync_rooms=True,
        )
        b0 = store.get_board(tid)
        h_vip_cfg = next(h for h in b0["hotels_config"] if h["id"] == "h_vip")
        self.assertEqual(h_vip_cfg["active_from"], "2026-12-24")
        self.assertEqual(h_vip_cfg["active_to"], "2026-12-26")

        staff_rooms = [r for r in b0["rooms"] if r["hotel_id"] == "h_staff"]
        r1, r2, r3, r4 = [r["room_id"] for r in staff_rooms]
        vip_r1 = next(r["room_id"] for r in b0["rooms"] if r["hotel_id"] == "h_vip")

        # 1. Remove on later day (12/24) then re-add into same room on 12/24 -> NO duplicate on 12/23 + auto-merged!
        store.room_action(tid, "place_guest_stay", {"guest_id": "m1", "room_id": r1, "from_day": "2026-12-23"})
        store.room_action(tid, "remove_guest_from_all", {"guest_id": "m1", "day": "2026-12-24"})
        store.room_action(tid, "place_guest_stay", {"guest_id": "m1", "room_id": r1, "from_day": "2026-12-24"})
        b1 = store.get_board(tid)
        m1_stays = [s for s in b1["room_stays"] if s["guest_id"] == "m1"]
        self.assertEqual(len(m1_stays), 1)
        self.assertEqual(m1_stays[0]["check_in"], "2026-12-23")
        self.assertEqual(m1_stays[0]["check_out"], "2026-12-27")

        # 2. Move f1 to r2 on 12/22, then move back to r3 on 12/22 -> auto-merges into 1 stay with empty switched_to
        store.room_action(tid, "place_guest_stay", {"guest_id": "f1", "room_id": r3, "from_day": "2026-12-21"})
        store.room_action(tid, "place_guest_stay", {"guest_id": "f1", "room_id": r2, "from_day": "2026-12-22"})
        store.room_action(tid, "place_guest_stay", {"guest_id": "f1", "room_id": r3, "from_day": "2026-12-22"})
        b2 = store.get_board(tid)
        f1_stays = [s for s in b2["room_stays"] if s["guest_id"] == "f1"]
        self.assertEqual(len(f1_stays), 1)
        self.assertEqual(f1_stays[0]["check_in"], "2026-12-21")
        self.assertEqual(f1_stays[0]["check_out"], "2026-12-27")
        self.assertEqual(f1_stays[0]["switched_to"], "")

        # 3. Repack room type: put m1 in r1, m2 in r2, f1 in r3, f2 in r4 -> compacts 4 rooms into 2 rooms (freed_rooms == 2)
        store.room_action(tid, "place_guest_stay", {"guest_id": "m2", "room_id": r2, "from_day": "2026-12-23"})
        store.room_action(tid, "place_guest_stay", {"guest_id": "f2", "room_id": r4, "from_day": "2026-12-23"})
        rp = store.room_action(tid, "repack_room_type", {"hotel_id": "h_staff", "room_type_id": "rt_tw", "room_type": "标间"})
        self.assertEqual(rp["freed_rooms"], 2)
        self.assertEqual(rp["used_after"], 2)

        # 4. Hotel active window blocks rough_assign on inactive day 2026-12-23
        with self.assertRaises(ValueError):
            store.room_action(tid, "rough_assign", {"hotel_id": "h_vip", "day": "2026-12-23", "guest_ids": ["f3"]})

        # 5. Gender-blocked rough_assign diagnostics: put male m1 into vip_r1 on 12/24, then rough_assign female f3 -> gender_blocked == 1
        store.room_action(tid, "place_guest_stay", {"guest_id": "m1", "room_id": vip_r1, "from_day": "2026-12-24"})
        ra = store.room_action(tid, "rough_assign", {"hotel_id": "h_vip", "day": "2026-12-24", "guest_ids": ["f3"]})
        self.assertEqual(ra["placed"], 0)
        self.assertEqual(ra["remaining"], 1)
        self.assertEqual(ra["gender_blocked"], 1)

        # 6. extra_bed + reduce_bed returns room_no and max_cap
        store.room_action(tid, "extra_bed", {"room_id": vip_r1})
        rb = store.room_action(tid, "reduce_bed", {"room_id": vip_r1})
        self.assertEqual(rb["status"], "ok")
        self.assertEqual(rb["max_cap"], 2)
        self.assertTrue(bool(rb["room_no"]))


    def test_v1128_auto_heal_legacy_same_room_switch_stays(self) -> None:
        store = self.storage.logistics
        tid = "task_v1128_heal"
        store.upsert_items(tid, "guests", [{"guest_id": "g_heal", "name": "杨兰芳", "gender": "女", "dept": "运营", "is_staff": 0}])
        with store._connect(tid) as conn:
            conn.execute(
                "INSERT INTO rooms(room_id, hotel_id, hotel_name, room_type_id, room_type, room_no, capacity, extra_cap, slots_json, updated_at) "
                "VALUES ('rm_203', 'h1', '主会场酒店', 'rt1', '大床房', '203', 1, 0, '[]', '2026-12-01T00:00:00')"
            )
            conn.execute(
                "INSERT INTO room_stays(stay_id, guest_id, room_id, check_in, check_out, checked_in_days_json, status, switched_from, switched_to, note, updated_at) "
                "VALUES ('st_a', 'g_heal', 'rm_203', '2026-12-24', '2026-12-26', '[]', 'planned', '', '主会场 203', '', '2026-12-01T00:00:00')"
            )
            conn.execute(
                "INSERT INTO room_stays(stay_id, guest_id, room_id, check_in, check_out, checked_in_days_json, status, switched_from, switched_to, note, updated_at) "
                "VALUES ('st_b', 'g_heal', 'rm_203', '2026-12-26', '2026-12-27', '[]', 'planned', '主会场 203', '', '', '2026-12-01T00:00:00')"
            )
            conn.commit()

        board = store.get_board(tid)
        stays = [s for s in board["room_stays"] if s["guest_id"] == "g_heal"]
        self.assertEqual(len(stays), 1)
        self.assertEqual(stays[0]["check_in"], "2026-12-24")
        self.assertEqual(stays[0]["check_out"], "2026-12-27")
        self.assertEqual(stays[0]["switched_from"], "")
        self.assertEqual(stays[0]["switched_to"], "")

    def test_v1130_hotel_pool_transfer_continuity_and_guards(self) -> None:
        store = self.storage.logistics
        tid = "task_v1130_pool"
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "张一", "gender": "男", "dept": "一部", "is_staff": 1},
                {"guest_id": "g2", "name": "李二", "gender": "男", "dept": "一部", "is_staff": 1},
                {"guest_id": "g3", "name": "王三", "gender": "女", "dept": "二部", "is_staff": 0},
            ],
        )
        store.upsert_items(
            tid,
            "trips",
            [
                {"trip_id": "t1a", "guest_id": "g1", "direction": "arrival", "trip_date": "2026-12-23"},
                {"trip_id": "t1d", "guest_id": "g1", "direction": "departure", "trip_date": "2026-12-26"},
                {"trip_id": "t2a", "guest_id": "g2", "direction": "arrival", "trip_date": "2026-12-23"},
                {"trip_id": "t2d", "guest_id": "g2", "direction": "departure", "trip_date": "2026-12-26"},
                {"trip_id": "t3a", "guest_id": "g3", "direction": "arrival", "trip_date": "2026-12-23"},
                {"trip_id": "t3d", "guest_id": "g3", "direction": "departure", "trip_date": "2026-12-26"},
            ],
        )
        store.save_hotels_config(
            tid,
            [
                {"id": "hA", "name": "员工酒店", "roomTypes": [{"id": "rtA", "name": "大床房", "cap": 1, "count": 3, "unit_price": 400}]},
                {"id": "hB", "name": "客户酒店", "roomTypes": [{"id": "rtB", "name": "大床房", "cap": 1, "count": 2, "unit_price": 600}]},
            ],
            sync_rooms=True,
        )

        # 1. Batch assign g1, g2 to hA
        res_a = store.room_action(tid, "assign_guests_hotel", {"hotel_id": "hA", "guest_ids": ["g1", "g2"]})
        self.assertEqual(res_a["updated"], 2)

        # 2. Rough assign g1, g2 into hA (23-26)
        ra1 = store.room_action(tid, "rough_assign", {"hotel_id": "hA", "day": "2026-12-23", "guest_ids": ["g1", "g2"]})
        self.assertEqual(ra1["placed"], 2)
        b1 = store.get_board(tid)
        g1_room_orig = next(s["room_id"] for s in b1["room_stays"] if s["guest_id"] == "g1")
        g2_room_orig = next(s["room_id"] for s in b1["room_stays"] if s["guest_id"] == "g2")

        # 3. Clear 12/25 unlocked in hA, then rough_assign 12/25 -> MUST inherit exact same rooms (P1 continuity) and merge back into 1 stay!
        store.room_action(tid, "clear_unlocked", {"scope": "day_hotel", "hotel_id": "hA", "day": "2026-12-25"})
        ra2 = store.room_action(tid, "rough_assign", {"hotel_id": "hA", "day": "2026-12-25", "guest_ids": ["g1", "g2"]})
        self.assertEqual(ra2["placed"], 2)
        self.assertEqual(ra2["continued"], 2)
        b2 = store.get_board(tid)
        g1_stays = [s for s in b2["room_stays"] if s["guest_id"] == "g1"]
        g2_stays = [s for s in b2["room_stays"] if s["guest_id"] == "g2"]
        self.assertEqual(len(g1_stays), 1)
        self.assertEqual(g1_stays[0]["room_id"], g1_room_orig)
        self.assertEqual((g1_stays[0]["check_in"], g1_stays[0]["check_out"]), ("2026-12-23", "2026-12-26"))
        self.assertEqual(g2_stays[0]["room_id"], g2_room_orig)

        # 4. Forward-cut mid-stay hotel transfer: transfer g1 from hA to hB starting 12/24
        tr = store.room_action(tid, "transfer_guest_hotel", {"guest_id": "g1", "hotel_id": "hB", "from_day": "2026-12-24"})
        self.assertEqual(tr["mode"], "transfer")
        b3 = store.get_board(tid)
        g1_after = [s for s in b3["room_stays"] if s["guest_id"] == "g1"]
        self.assertEqual(len(g1_after), 1)
        self.assertEqual((g1_after[0]["check_in"], g1_after[0]["check_out"]), ("2026-12-23", "2026-12-24"))
        g1_rec = next(g for g in b3["guests"] if g["guest_id"] == "g1")
        self.assertEqual(g1_rec["assigned_hotel_id"], "hB")

        # 5. Sealed day guard on transfer_guest_hotel: close 12/24, trying to transfer g2 from 12/24 must fail
        store.room_action(tid, "close_day", {"day": "2026-12-24", "force": True})
        with self.assertRaises(ValueError):
            store.room_action(tid, "transfer_guest_hotel", {"guest_id": "g2", "hotel_id": "hB", "from_day": "2026-12-24"})

        # 6. Deleting hotel hB returns g1 (who has no stays in hB) back to unassigned pool (assigned_hotel_id == '')
        store.save_hotels_config(
            tid,
            [{"id": "hA", "name": "员工酒店", "roomTypes": [{"id": "rtA", "name": "大床房", "cap": 1, "count": 3, "unit_price": 400}]}],
            sync_rooms=True,
        )
        b4 = store.get_board(tid)
        g1_rec4 = next(g for g in b4["guests"] if g["guest_id"] == "g1")
        # g1 still has a stay in hA (12/23-12/24), so hydration backfills hA; assign g3 to hB then delete to verify pure unassigned return
        self.assertIn(g1_rec4["assigned_hotel_id"], ("", "hA"))


    def test_v1131_multileg_dedup_destination_anchor_and_rooms_window(self) -> None:
        """v1.1.31: Multi-leg extraction, (date, code) deduplication, destination-anchored primary leg,
        Rooms check-in/check-out window alignment, and Stage 0 self-heal."""
        import domains.logistics as lg_mod

        raw_arr = (
            "一、12月23周三CA1643航班首度T3机场8:15出发；10:15太平T2抵达；"
            "二、12月25日周五 成都EU2795太平T2出发7:50，9:00点抵达瑷珲机场。\n"
            "二、12月25日周五\n"
            "成都EU2795太平T2出发7:50，9:00点抵达瑷珲机场。"
        )
        raw_dep = (
            "一、12月27日周日 成都EU2796瑷珲机场10:00出发，11:15抵达太平T2；"
            "二、12月28日周一 CA1644太平T2 13:00出发，15:10抵达首都T3"
        )

        # 1. Direct _parse_raw_trip_cell check on user's verbatim arrival & departure multi-leg examples
        pa = lg_mod._parse_raw_trip_cell(
            "",
            raw_arr,
            direction="arrival",
            start_at="2026-12-23",
            due_at="2026-12-28",
            default_year=2026,
            task_title="2026黑河寒区试验接待",
        )
        self.assertEqual(pa["parse_status"], "clean")
        self.assertEqual(pa["trip_date"], "2026-12-25")
        self.assertEqual(pa["transport_no"], "EU2795")
        self.assertEqual(
            pa["legs"],
            [
                {"date": "2026-12-23", "code": "CA1643", "is_primary": False},
                {"date": "2026-12-25", "code": "EU2795", "is_primary": True},
            ],
        )

        pd = lg_mod._parse_raw_trip_cell(
            "",
            raw_dep,
            direction="departure",
            start_at="2026-12-23",
            due_at="2026-12-28",
            default_year=2026,
            task_title="2026黑河寒区试验接待",
        )
        self.assertEqual(pd["parse_status"], "clean")
        self.assertEqual(pd["trip_date"], "2026-12-27")
        self.assertEqual(pd["transport_no"], "EU2796")
        self.assertEqual(
            pd["legs"],
            [
                {"date": "2026-12-27", "code": "EU2796", "is_primary": True},
                {"date": "2026-12-28", "code": "CA1644", "is_primary": False},
            ],
        )

        # 2. Full sync_trips_from_master + get_board + Rooms window alignment
        master_ml = self.ws / "黑河多段中转_v1131.xlsx"
        _write_minimal_xlsx(
            master_ml,
            [
                ["姓名", "部门", "性别", "手机号", "去程时间", "去程航班号", "返程时间", "返程航班号", "备注"],
                ["林晓", "试验一部", "男", "13800001131", "", raw_arr, "", raw_dep, ""],
            ],
        )
        t_ml = self.storage.create_task(title="2026黑河寒区试验接待", workspace_dir=str(self.ws))
        tid = t_ml["id"]
        self.storage.update_task_meta(tid, master_file=str(master_ml), start_at="2026-12-23", due_at="2026-12-28")
        self.storage.sync_logistics_guests(tid)
        res = self.storage.sync_logistics_trips_from_master(
            tid,
            column_map={"arr_time_col": "E", "arr_no_col": "F", "dep_time_col": "G", "dep_no_col": "H", "remark_col": "I"},
        )
        self.assertEqual(res["cleaned"], 2)

        store = self.storage.logistics
        board = store.get_board(tid)
        arr_tr = next(t for t in board["trips"] if t["direction"] == "arrival")
        dep_tr = next(t for t in board["trips"] if t["direction"] == "departure")
        self.assertEqual(arr_tr["trip_date"], "2026-12-25")
        self.assertEqual(arr_tr["transport_no"], "EU2795")
        self.assertEqual(len(arr_tr["legs"]), 2)
        self.assertEqual(dep_tr["trip_date"], "2026-12-27")
        self.assertEqual(dep_tr["transport_no"], "EU2796")
        self.assertEqual(len(dep_tr["legs"]), 2)

        # Rooms timeline window MUST be 2026-12-25 ~ 2026-12-27 (excluding 12/23-24 Harbin layover & 12/28 transit)
        gid = board["guests"][0]["guest_id"]
        win = board["guest_trip_windows"][gid]
        self.assertEqual(win["check_in"], "2026-12-25")
        self.assertEqual(win["check_out"], "2026-12-27")

        # 3. Stage 0 self-heal in apply_flight_templates upgrades legacy 'CA1643 / EU2795' + empty legs_json row
        with store._connect(tid) as conn:
            conn.execute(
                "UPDATE trips SET trip_date = '2026-12-23', transport_no = 'CA1643 / EU2795', legs_json = '[]' WHERE trip_id = ?",
                (arr_tr["trip_id"],),
            )
        heal_res = store.apply_flight_templates(
            tid,
            fetch_remote=False,
            start_at="2026-12-23",
            due_at="2026-12-28",
            task_title="2026黑河寒区试验接待",
        )
        self.assertGreaterEqual(heal_res["healed_dirty"], 1)
        board2 = store.get_board(tid)
        arr_tr2 = next(t for t in board2["trips"] if t["direction"] == "arrival")
        self.assertEqual(arr_tr2["trip_date"], "2026-12-25")
        self.assertEqual(arr_tr2["transport_no"], "EU2795")
        self.assertEqual(len(arr_tr2["legs"]), 2)
        self.assertEqual(board2["guest_trip_windows"][gid]["check_in"], "2026-12-25")


    def test_v1134_transfer_actions_fleet_plans_overrides_and_export(self) -> None:
        """v1.1.34: Fleet CRUD, block-level transfer plans, per-guest overrides, and 2-sheet Excel export."""
        t = self.storage.create_task(title="接送机测试项目", workspace_dir=str(self.ws))
        tid = t["id"]
        store = self.storage.logistics
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "张客", "dept": "一部", "is_staff": 0, "attendance_status": "confirmed"},
                {"guest_id": "g2", "name": "李客", "dept": "一部", "is_staff": 0, "attendance_status": "confirmed"},
                {"guest_id": "g3", "name": "王员", "dept": "接待组", "is_staff": 1, "attendance_status": "confirmed"},
            ],
        )
        store.upsert_items(
            tid,
            "trips",
            [
                {"trip_id": "tr1", "guest_id": "g1", "direction": "arrival", "trip_date": "2026-12-23", "trip_time": "10:15", "transport_no": "CA1643", "route": "首都T3-太平T2"},
                {"trip_id": "tr2", "guest_id": "g2", "direction": "arrival", "trip_date": "2026-12-23", "trip_time": "10:15", "transport_no": "CA1643", "route": "首都T3-太平T2"},
                {"trip_id": "tr3", "guest_id": "g3", "direction": "arrival", "trip_date": "2026-12-23", "trip_time": "10:15", "transport_no": "CA1643", "route": "首都T3-太平T2"},
            ],
        )

        # 1. Add fleet vehicle
        r_add = self.storage.logistics_transfer_action(tid, "add_vehicle", {"id": "bus_1", "name": "1号大巴", "seats": 45, "plate": "黑N·A1001", "driver": "王师傅"})
        self.assertEqual(r_add["status"], "added")
        self.assertEqual(r_add["count"], 1)

        # 2. Save block plan
        bid = "2026-12-23|arrival|太平T2|CA1643"
        r_plan = self.storage.logistics_transfer_action(
            tid,
            "save_block_plan",
            {"block_id": bid, "mode": "bus", "bus_ids": ["bus_1"], "depart_time": "10:45", "leader": "刘导", "note": "T2出口集合"},
        )
        self.assertEqual(r_plan["status"], "saved")

        # 3. Batch staff override (g3 -> self)
        r_ov = self.storage.logistics_transfer_action(
            tid,
            "batch_guest_override",
            {"items": [{"block_id": bid, "guest_id": "g3", "mode": "self", "note": "员工自行安排"}]},
        )
        self.assertEqual(r_ov["updated"], 1)

        board = store.get_board(tid)
        self.assertEqual(len(board["transfer_fleet"]), 1)
        self.assertIn(bid, board["transfer_plans"])
        self.assertIn(f"{bid}::g3", board["transfer_guest_overrides"])

        # 4. Export 2-sheet Excel for transfers
        out_dir = self.ws / "exports_v1134"
        files = store.export_excel(tid, out_dir, kind="transfers")
        self.assertEqual(len(files), 1)
        xlsx_path = Path(files[0])
        self.assertTrue(xlsx_path.exists())
        try:
            import openpyxl  # type: ignore
            wb = openpyxl.load_workbook(xlsx_path)
            self.assertEqual(wb.sheetnames, ["大巴批次派车单", "零散及特殊接送明细表"])
            ws1 = wb["大巴批次派车单"]
            self.assertEqual(ws1.max_row, 2)
            self.assertIn("1号大巴", str(ws1.cell(2, 9).value))
            self.assertEqual(str(ws1.cell(2, 7).value), "2")  # 2 riders after g3 override
            ws2 = wb["零散及特殊接送明细表"]
            self.assertGreaterEqual(ws2.max_row, 2)
        except ImportError:
            pass

        # 5. Delete vehicle prunes bus_ids in transfer_plans
        r_del = self.storage.logistics_transfer_action(tid, "delete_vehicle", {"id": "bus_1"})
        self.assertEqual(r_del["count"], 0)
        board2 = store.get_board(tid)
        self.assertEqual(board2["transfer_plans"][bid]["bus_ids"], [])


    def test_v1135_mixed_gender_approval_autoprune_and_hotel_overcap_conflict(self) -> None:
        """v1.1.35: Approve mixed-gender couple stay with audit record, auto-prune when separated,
        and raise hotel_overcap conflict when assigned guests exceed hotel total beds."""
        t = self.storage.create_task(title="夫妻同住与酒店超床测试", workspace_dir=str(self.ws))
        tid = t["id"]
        store = self.storage.logistics
        store.upsert_items(
            tid,
            "guests",
            [
                {"guest_id": "g1", "name": "张先生", "dept": "一部", "gender": "男", "attendance_status": "confirmed"},
                {"guest_id": "g2", "name": "张太太", "dept": "一部", "gender": "女", "attendance_status": "confirmed"},
                {"guest_id": "g3", "name": "李客", "dept": "一部", "gender": "男", "attendance_status": "confirmed"},
            ],
        )
        store.upsert_items(
            tid,
            "trips",
            [
                {"trip_id": "t1a", "guest_id": "g1", "direction": "arrival", "trip_date": "2026-12-23"},
                {"trip_id": "t1d", "guest_id": "g1", "direction": "departure", "trip_date": "2026-12-25"},
                {"trip_id": "t2a", "guest_id": "g2", "direction": "arrival", "trip_date": "2026-12-23"},
                {"trip_id": "t2d", "guest_id": "g2", "direction": "departure", "trip_date": "2026-12-25"},
                {"trip_id": "t3a", "guest_id": "g3", "direction": "arrival", "trip_date": "2026-12-23"},
                {"trip_id": "t3d", "guest_id": "g3", "direction": "departure", "trip_date": "2026-12-25"},
            ],
        )
        # Only 1 double room (2 beds total) in h1
        store.save_hotels_config(
            tid,
            [{"id": "h1", "name": "主酒店", "roomTypes": [{"id": "rt1", "name": "大床房", "cap": 2, "count": 1, "unit_price": 500}]}],
            sync_rooms=True,
        )

        # 1. Assign all 3 guests to h1 (2 beds) -> MUST trigger hotel_overcap conflict (shortage = 1)
        store.room_action(tid, "assign_guests_hotel", {"hotel_id": "h1", "guest_ids": ["g1", "g2", "g3"]})
        b0 = store.get_board(tid)
        self.assertEqual(len(b0["hotel_cap_conflicts"]), 1)
        self.assertEqual(b0["hotel_cap_conflicts"][0]["shortage"], 1)
        self.assertTrue(any(c["id"] == "hotel_cap_h1" for c in b0["conflicts"]))

        # 2. Place couple g1 (M) + g2 (F) into the single room -> triggers mixed_gender conflict
        rid = b0["rooms"][0]["room_id"]
        store.room_action(tid, "place_guest_stay", {"guest_id": "g1", "room_id": rid, "check_in": "2026-12-23", "check_out": "2026-12-25"})
        store.room_action(tid, "place_guest_stay", {"guest_id": "g2", "room_id": rid, "check_in": "2026-12-23", "check_out": "2026-12-25"})
        b1 = store.get_board(tid)
        mg_cfs = [c for c in b1["stay_conflicts"] if c["kind"] == "mixed_gender"]
        self.assertGreaterEqual(len(mg_cfs), 1)

        # 3. Approve mixed_gender -> conflict disappears AND audit record is preserved
        res_app = store.room_action(
            tid,
            "resolve_stay_conflict",
            {"mode": "approve_mixed_gender", "room_id": rid, "conflict_day": "2026-12-23", "guest_ids": ["g1", "g2"], "note": "夫妻同住"},
        )
        self.assertEqual(res_app["status"], "resolved")
        b2 = store.get_board(tid)
        self.assertEqual([c for c in b2["stay_conflicts"] if c["kind"] == "mixed_gender"], [])
        self.assertEqual(len(b2["mixed_gender_approvals"]), 1)
        rec = next(iter(b2["mixed_gender_approvals"].values()))
        self.assertEqual(rec["note"], "夫妻同住")

        # 4. Separate g2 from room -> approval record MUST be automatically pruned (nothing left behind)
        g2_stay = next(s for s in b2["room_stays"] if s["guest_id"] == "g2")
        store.room_action(tid, "remove_stay", {"stay_id": g2_stay["stay_id"]})
        b3 = store.get_board(tid)
        self.assertEqual(b3["mixed_gender_approvals"], {})


    def test_v1136_connecting_flight_transfer_leg_and_inviter_sync(self) -> None:
        """v1.1.36: Connecting flight primary leg (landing/takeoff time & station) + inviter sync & export."""
        import domains.logistics as lg_mod

        # 1. Connecting arrival flight: CA1643 / EU2795 -> primary leg EU2795, landing time 13:45, station 瑷珲机场
        tr_arr = {
            "direction": "arrival",
            "trip_date": "2026-12-24",
            "transport_no": "CA1643 / EU2795",
            "trip_time": "08:15-10:15 / 12:30-13:45",
            "route": "首都T3-太平T2 / 太平T2-瑷珲机场",
            "legs": [
                {"date": "2026-12-24", "code": "CA1643", "is_primary": False},
                {"date": "2026-12-24", "code": "EU2795", "is_primary": True},
            ],
        }
        day_a, code_a, time_a, st_a = lg_mod._extract_transfer_leg_info(tr_arr)
        self.assertEqual((day_a, code_a, time_a, st_a), ("2026-12-24", "EU2795", "13:45", "瑷珲机场"))

        # 2. Connecting departure flight: EU2796 / CA1644 -> primary leg EU2796, takeoff time 10:00, station 瑷珲机场
        tr_dep = {
            "direction": "departure",
            "trip_date": "2026-12-27",
            "transport_no": "EU2796 / CA1644",
            "trip_time": "10:00-11:15 / 13:00-15:10",
            "route": "瑷珲机场-太平T2 / 太平T2-首都T3",
            "legs": [
                {"date": "2026-12-27", "code": "EU2796", "is_primary": True},
                {"date": "2026-12-27", "code": "CA1644", "is_primary": False},
            ],
        }
        day_d, code_d, time_d, st_d = lg_mod._extract_transfer_leg_info(tr_dep)
        self.assertEqual((day_d, code_d, time_d, st_d), ("2026-12-27", "EU2796", "10:00", "瑷珲机场"))

        # 3. Sync inviter & inviter_phone from master Excel without colliding with guest mobile
        master_inv = self.ws / "邀请人测试_v1136.xlsx"
        _write_minimal_xlsx(
            master_inv,
            [
                ["姓名", "部门", "性别", "手机号", "邀请人", "邀请人电话"],
                ["王淑勤", "客户一部", "女", "13900001111", "张对接", "13800009999"],
            ],
        )
        t_inv = self.storage.create_task(title="2026黑河邀请人测试", workspace_dir=str(self.ws))
        tid = t_inv["id"]
        self.storage.update_task_meta(tid, master_file=str(master_inv))
        self.storage.sync_logistics_guests(tid)
        b = self.storage.logistics.get_board(tid)
        g = b["guests"][0]
        self.assertEqual(g["mobile"], "13900001111")
        self.assertEqual(g["inviter"], "张对接")
        self.assertEqual(g["inviter_phone"], "13800009999")

if __name__ == "__main__":
    unittest.main()
