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
