from pathlib import Path

import openpyxl

from server.domains.logistics import LogisticsStore
from server.domains.table_audit import read_sheet_table


def _write_master_xlsx(path: Path, rows: list[dict], extra_sheets: list[tuple[str, list[list]]] | None = None) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "志愿者汇总表"
    headers = ["姓名", "部门", "性别", "手机", "身份证号"]
    ws.append(headers)
    for r in rows:
        ws.append([r.get(h, "") for h in headers])
    for title, matrix in (extra_sheets or []):
        ws2 = wb.create_sheet(title=title)
        for line in matrix:
            ws2.append(line)
    wb.save(path)


def test_mass_diff_guard_and_auto_backup(tmp_path: Path):
    store = LogisticsStore(tmp_path / "logistics")
    tid = "task_guard"
    master = tmp_path / "master.xlsx"

    initial = [{"姓名": f"人员{i}", "部门": "一部", "性别": "男", "手机": f"1380000{i:04d}", "身份证号": ""} for i in range(1, 36)]
    _write_master_xlsx(master, initial)
    res1 = store.sync_guests_from_master(tid, master)
    assert res1["blocked"] is False
    assert res1["confirmed_guests"] == 35

    # Remove 25 people (>20 threshold): must be blocked and DB untouched
    shrunk = initial[:10]
    _write_master_xlsx(master, shrunk)
    res2 = store.sync_guests_from_master(tid, master)
    assert res2["blocked"] is True
    assert res2["reason"] == "mass_diff"
    board = store.get_board(tid)
    assert board["counts"]["active_guests"] == 35
    assert board["pending_mass_sync"] is not None
    assert board["pending_mass_sync"]["would_remove"] == 25

    # Confirm mass sync -> executes + creates WAL-safe backup under .backups/
    res3 = store.sync_guests_from_master(tid, master, allow_mass_change=True)
    assert res3["blocked"] is False
    assert res3["confirmed_guests"] == 10
    assert res3["backup_path"]
    assert Path(res3["backup_path"]).exists()
    board2 = store.get_board(tid)
    assert board2["pending_mass_sync"] is None
    assert board2["counts"]["active_guests"] == 10


def test_id_card_backfill_and_dept_change_preserves_guest_id(tmp_path: Path):
    store = LogisticsStore(tmp_path / "logistics")
    tid = "task_idcard"
    master = tmp_path / "master.xlsx"

    _write_master_xlsx(master, [
        {"姓名": "张三", "部门": "一部", "性别": "男", "手机": "13800001111", "身份证号": ""},
        {"姓名": "李四", "部门": "二部", "性别": "女", "手机": "13800002222", "身份证号": ""},
    ])
    store.sync_guests_from_master(tid, master)
    with store._connect(tid) as conn:
        zs = conn.execute("SELECT guest_id FROM guests WHERE name = '张三'").fetchone()
        ls = conn.execute("SELECT guest_id FROM guests WHERE name = '李四'").fetchone()
        # Mark 李四 as human_edited to verify id_card still backfills
        conn.execute("UPDATE guests SET review_state = 'human_edited' WHERE guest_id = ?", (ls["guest_id"],))

    # Second sync: backfill ID cards
    _write_master_xlsx(master, [
        {"姓名": "张三", "部门": "一部", "性别": "男", "手机": "13800001111", "身份证号": "110101199001011234"},
        {"姓名": "李四", "部门": "二部", "性别": "女", "手机": "13800002222", "身份证号": "110101199202025678"},
    ])
    store.sync_guests_from_master(tid, master)

    # Third sync: change 张三's dept -> must keep same guest_id and update dept cleanly
    _write_master_xlsx(master, [
        {"姓名": "张三", "部门": "一部六局", "性别": "男", "手机": "13800001111", "身份证号": "110101199001011234"},
        {"姓名": "李四", "部门": "二部", "性别": "女", "手机": "13800002222", "身份证号": "110101199202025678"},
    ])
    store.sync_guests_from_master(tid, master)

    with store._connect(tid) as conn:
        zs_rows = conn.execute("SELECT guest_id, dept, id_card, attendance_status FROM guests WHERE name = '张三'").fetchall()
        ls_row = conn.execute("SELECT id_card FROM guests WHERE guest_id = ?", (ls["guest_id"],)).fetchone()
    assert len(zs_rows) == 1
    assert zs_rows[0]["guest_id"] == zs["guest_id"]
    assert zs_rows[0]["dept"] == "一部六局"
    assert zs_rows[0]["attendance_status"] != "cancelled"
    assert ls_row["id_card"] == "110101199202025678"


def test_read_sheet_table_prefers_large_master_sheet_over_wide_temp_sheet(tmp_path: Path):
    master = tmp_path / "multi.xlsx"
    main_rows = [{"姓名": f"嘉宾{i}", "部门": "一部", "性别": "男", "手机": f"1390000{i:04d}", "身份证号": ""} for i in range(1, 31)]
    wide_temp = [
        ["姓名", "部门", "性别", "手机", "身份证号", "备注1", "备注2", "备注3", "备注4", "备注5"],
        ["临时1", "二部", "女", "13900009999", "", "a", "b", "c", "d", "e"],
        ["临时2", "二部", "男", "13900008888", "", "a", "b", "c", "d", "e"],
    ]
    _write_master_xlsx(master, main_rows, extra_sheets=[("临时退票名单", wide_temp)])
    headers, rows = read_sheet_table(master)
    assert "姓名" in headers
    assert len(rows) == 30


def test_sync_trips_preserves_enriched_time_and_avoids_false_alarm(tmp_path: Path):
    store = LogisticsStore(tmp_path / "logistics")
    tid = "task_trip_no_false_alarm"
    master = tmp_path / "master_trips.xlsx"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "志愿者名单"
    ws.append(["姓名", "部门", "去程日期", "去程航班", "备注"])
    ws.append(["杨克新", "公益一部六局", "2026-12-25", "CZ6657", ""])
    wb.save(master)

    store.sync_guests_from_master(tid, master)
    store.sync_trips_from_master(tid, master, start_at="2026-12-20", due_at="2026-12-28")

    # Simulate Flight Library enriching trip_time & route
    with store._connect(tid) as conn:
        conn.execute(
            "UPDATE trips SET trip_time = '07:00-11:35', route = '北京大兴-黑河', terminal = '北京大兴-黑河' WHERE direction = 'arrival'"
        )

    # Re-save master with remark changed (changes raw_hash) while date & flight_no are identical
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.title = "志愿者名单"
    ws2.append(["姓名", "部门", "去程日期", "去程航班", "备注"])
    ws2.append(["杨克新", "公益一部六局", "2026-12-25", "CZ6657", "已核对"])
    wb2.save(master)

    store.sync_trips_from_master(tid, master, start_at="2026-12-20", due_at="2026-12-28")
    board = store.get_board(tid)
    assert len(board["master_sync_alerts"]) == 0
    arr_trip = [t for t in board["trips"] if t["direction"] == "arrival"][0]
    assert arr_trip["trip_time"] == "07:00-11:35"
    assert arr_trip["route"] == "北京大兴-黑河"


def test_resolve_all_sync_alerts_clears_every_alert(tmp_path: Path):
    store = LogisticsStore(tmp_path / "logistics")
    tid = "task_resolve_all"
    with store._connect(tid) as conn:
        store._save_meta_json(conn, "master_sync_alerts", [
            {"id": "a1", "kind": "master_trip_changed", "resolved": False},
            {"id": "a2", "kind": "master_trip_changed", "resolved": False},
            {"id": "a3", "kind": "master_removed", "resolved": False},
        ])
    store.resolve_sync_alert(tid, "__ALL__")
    board = store.get_board(tid)
    assert len(board["master_sync_alerts"]) == 0


def test_train_worker_config_persistence(tmp_path: Path):
    store = LogisticsStore(tmp_path / "logistics")
    cfg = store.save_worker_config(
        worker_url="https://flight.example.workers.dev/",
        worker_token="flt-secret",
        train_worker_url="https://billowing-bar-d74d.wk8326.workers.dev/",
        train_worker_token="trn-secret",
        enable_12306=False,
    )
    assert cfg["train_worker_url"] == "https://billowing-bar-d74d.wk8326.workers.dev"
    assert cfg["train_has_token"] is True
    assert cfg["train_configured"] is True
    assert cfg["enable_12306"] is False
    full = store.get_worker_config(include_secret=True)
    assert full["train_worker_token"] == "trn-secret"

def test_train_v_and_n_prefix_split():
    from domains.logistics import _split_transport_codes
    assert _split_transport_codes("G213 / V5165") == [("train", "G213"), ("train", "V5165")]
    assert _split_transport_codes("D8524 / K5165 / N18 / T2") == [("train", "D8524"), ("train", "K5165"), ("train", "N18")]
    assert _split_transport_codes("G52681 / 3U8888 / CA1643") == [("flight", "G52681"), ("flight", "3U8888"), ("flight", "CA1643")]

def test_cross_day_plus_n_alignment():
    from domains.logistics import (
        LogisticsStore,
        _compute_train_day_offset,
        _extract_transfer_leg_info,
        _format_time_span,
    )

    # V5165 (+1 overnight)
    v5165_stops = [
        {"station_name": "哈尔滨", "arrive_time": "----", "start_time": "20:20"},
        {"station_name": "绥化", "arrive_time": "21:57", "start_time": "22:06"},
        {"station_name": "北安", "arrive_time": "01:05", "start_time": "01:20"},
        {"station_name": "黑河", "arrive_time": "06:51", "start_time": "06:51"},
    ]
    assert _compute_train_day_offset(v5165_stops, "20:20", "06:51") == 1
    assert _format_time_span("20:20", "06:51", 1) == "20:20-06:51(+1)"

    # Long-haul +2 train (wraps midnight twice)
    long_stops = [
        {"station_name": "广州", "arrive_time": "----", "start_time": "18:00"},
        {"station_name": "武昌", "arrive_time": "07:00", "start_time": "07:20"},
        {"station_name": "北京西", "arrive_time": "22:00", "start_time": "22:30"},
        {"station_name": "哈尔滨", "arrive_time": "10:15", "start_time": "10:15"},
    ]
    assert _compute_train_day_offset(long_stops, "18:00", "10:15") == 2
    assert _format_time_span("18:00", "10:15", 2) == "18:00-10:15(+2)"

    # Transfer pickup shifts arrival day by +1 / +2, departure stays +0
    tr_arr1 = {
        "direction": "arrival",
        "trip_date": "2026-12-24",
        "transport_no": "G213 / V5165",
        "trip_time": "15:42-19:01 / 20:20-06:51(+1)",
        "route": "长沙南-铜仁 / 哈尔滨-黑河",
    }
    day1, code1, tm1, st1 = _extract_transfer_leg_info(tr_arr1)
    assert (day1, code1, tm1, st1) == ("2026-12-25", "V5165", "06:51", "黑河")

    tr_arr2 = {
        "direction": "arrival",
        "trip_date": "2026-12-23",
        "transport_no": "Z236",
        "trip_time": "18:00-10:15(+2)",
        "route": "广州-哈尔滨",
    }
    day2, _, tm2, _ = _extract_transfer_leg_info(tr_arr2)
    assert (day2, tm2) == ("2026-12-25", "10:15")

    tr_dep = {
        "direction": "departure",
        "trip_date": "2026-12-27",
        "transport_no": "V5166",
        "trip_time": "20:00-06:30(+1)",
        "route": "黑河-哈尔滨",
    }
    day_d, _, tm_d, _ = _extract_transfer_leg_info(tr_dep)
    assert (day_d, tm_d) == ("2026-12-27", "20:00")

    # Rooms check_in shifts to 2026-12-25 while check_out stays 2026-12-27
    guests = [{"guest_id": "g1", "name": "张涛静"}]
    trips = [
        {**tr_arr1, "guest_id": "g1"},
        {**tr_dep, "guest_id": "g1"},
    ]
    windows, _ = LogisticsStore._compute_guest_trip_windows(guests, trips, [])
    assert windows["g1"]["check_in"] == "2026-12-25"
    assert windows["g1"]["check_out"] == "2026-12-27"
    assert windows["g1"]["nights"] == 2


def test_human_edited_pending_schedule_can_be_filled():
    from domains.logistics import _trip_needs_schedule_fill
    assert _trip_needs_schedule_fill({"trip_time": "15:42-19:01 / 待查", "route": "长沙南-铜仁 / 待查"}) is True
    assert _trip_needs_schedule_fill({"trip_time": "", "route": ""}) is True
    assert _trip_needs_schedule_fill({"trip_time": "20:20-06:51(+1)", "route": "哈尔滨-黑河"}) is False

def test_mid_trip_hotel_switch_no_false_mismatch_and_exact_overcap():
    from domains.logistics import LogisticsStore

    guests = [
        {
            "guest_id": "g_fan",
            "name": "范常锋",
            "gender": "女",
            "status": "active",
            "attendance_status": "confirmed",
            "assigned_hotel_id": "h_b",
            "assigned_hotel_from": "2026-12-25",
        }
    ]
    rooms = [
        {"room_id": "r_a203", "hotel_id": "h_a", "hotel_name": "客户酒店", "room_no": "203", "capacity": 2},
        {"room_id": "r_b101", "hotel_id": "h_b", "hotel_name": "测试酒店3", "room_no": "101", "capacity": 2},
    ]
    stays = [
        {
            "stay_id": "st_a",
            "guest_id": "g_fan",
            "room_id": "r_a203",
            "check_in": "2026-12-23",
            "check_out": "2026-12-25",
            "switched_to": "测试酒店3",
        }
    ]
    timeline_days = ["2026-12-23", "2026-12-24", "2026-12-25"]
    windows = {"g_fan": {"check_in": "2026-12-23", "check_out": "2026-12-26", "nights": 3}}

    # 1. No false hotel_mismatch on 12/23-12/24 in Hotel A after switching to Hotel B on 12/25
    cfs = LogisticsStore._scan_stay_conflicts(rooms, stays, guests, timeline_days, trip_windows=windows)
    assert [c for c in cfs if c["kind"] == "hotel_mismatch"] == []

    # 2. Even legacy stays without assigned_hotel_from / switched_to are accepted when truncated < check_out
    legacy_guests = [{**guests[0], "assigned_hotel_from": ""}]
    legacy_stays = [{**stays[0], "switched_to": ""}]
    cfs_legacy = LogisticsStore._scan_stay_conflicts(rooms, legacy_stays, legacy_guests, timeline_days, trip_windows=windows)
    assert [c for c in cfs_legacy if c["kind"] == "hotel_mismatch"] == []

    # 3. Genuine mismatch: whole-trip stay in Hotel A when guest belongs to Hotel B with no split -> STILL caught!
    full_stays = [{**legacy_stays[0], "check_out": "2026-12-26"}]
    cfs_real = LogisticsStore._scan_stay_conflicts(rooms, full_stays, legacy_guests, timeline_days, trip_windows=windows)
    assert len([c for c in cfs_real if c["kind"] == "hotel_mismatch"]) == 1

    # 4. Bed overcapacity counts 12/23-12/24 against Hotel A (not Hotel B) and 12/25 against Hotel B
    tight_rooms = [
        {"room_id": "r_a203", "hotel_id": "h_a", "hotel_name": "客户酒店", "room_no": "203", "capacity": 1},
        {"room_id": "r_b101", "hotel_id": "h_b", "hotel_name": "测试酒店3", "room_no": "101", "capacity": 1},
    ]
    hotels_cfg = [{"id": "h_a", "name": "客户酒店"}, {"id": "h_b", "name": "测试酒店3"}]
    oc = LogisticsStore._scan_hotel_capacity_conflicts(hotels_cfg, tight_rooms, guests, windows, timeline_days, stays=stays)
    assert oc == []


def test_self_travel_parsing_skips_worker_and_exempts_transfer():
    from server.domains.logistics import (
        _parse_raw_trip_cell,
        _trip_needs_schedule_fill,
        _extract_transfer_leg_info,
        _split_transport_codes,
    )

    p1 = _parse_raw_trip_cell("2026-12-24 14:30", "自驾前往", "", direction="arrival")
    assert p1["parse_status"] == "clean"
    assert p1["transport_no"] == "自驾"
    assert p1["trip_time"] == "14:30"
    assert p1["route"] == "自行安排"
    assert _split_transport_codes(p1["transport_no"]) == []
    assert _trip_needs_schedule_fill(p1) is False

    p2 = _parse_raw_trip_cell("12月25日 下午", "自行前往", "", direction="arrival", default_year=2026)
    assert p2["parse_status"] == "clean"
    assert p2["trip_date"] == "2026-12-25"
    assert p2["transport_no"] == "自行前往"
    assert p2["trip_time"] == "下午"

    day, code, eff_time, station = _extract_transfer_leg_info({
        "direction": "arrival",
        "trip_date": "2026-12-24",
        "transport_no": "自驾",
        "trip_time": "14:30",
        "route": "",
    })
    assert day == "2026-12-24"
    assert code == "自驾"
    assert eff_time == "14:30"
    assert station == "自行安排"
