"""Unit tests for v1.0.23: auto stage-column classification, formula check reading & post-write audit."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape as xml_escape
import zipfile

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from domains.table_audit import auto_classify_stage_columns  # noqa: E402
from storage import WorkdeskStorage  # noqa: E402


def _write_minimal_xlsx(path: Path, rows: list[list[str]]) -> None:
    """Create a valid minimal .xlsx workbook using only Python stdlib."""
    def col_letter(idx: int) -> str:
        res = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            res = chr(65 + rem) + res
        return res

    row_xmls: list[str] = []
    for r_idx, row in enumerate(rows, 1):
        cells: list[str] = []
        for c_idx, val in enumerate(row):
            if val == "":
                continue
            ref = f"{col_letter(c_idx)}{r_idx}"
            cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{xml_escape(str(val))}</t></is></c>')
        row_xmls.append(f'<row r="{r_idx}">{"".join(cells)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xmls)}</sheetData></worksheet>'
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


class TableAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name) / "ws"
        self.ws.mkdir()
        self.data_dir = Path(self.tmp.name) / "data"
        self.storage = WorkdeskStorage(self.data_dir)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_auto_classify_stage_columns(self) -> None:
        headers = [
            "姓名", "部门", "是否工作人员",
            "性别", "身份证号", "手机号", "去程时间", "返程时间",
            "航班信息", "接机安排", "酒店住宿", "用餐忌口",
            "校验_身份证", "校验_性别", "校验_时间", "校验_查重",
            "单位全称", "备注",
        ]
        sc = auto_classify_stage_columns(headers)
        self.assertEqual(sc["L1"], ["姓名", "部门", "是否工作人员"])
        self.assertEqual(sc["L2"], ["性别", "身份证号", "手机号", "去程时间", "返程时间"])
        self.assertEqual(sc["L3"], ["航班信息", "接机安排", "酒店住宿", "用餐忌口"])
        self.assertEqual(sc["check"], ["校验_身份证", "校验_性别", "校验_时间", "校验_查重"])
        self.assertEqual(sc["ignore"], ["单位全称", "备注"])

    def test_stage_progressive_disclosure_and_formula_cache_fallback(self) -> None:
        master = self.ws / "主汇总表.xlsx"
        _write_minimal_xlsx(
            master,
            [
                ["姓名", "部门", "性别", "身份证号", "手机号", "去程时间", "返程时间", "航班信息", "校验_身份证", "校验_性别", "校验_时间", "校验_查重"],
                # Row 2: Cached OK ID, empty cached gender check -> fallback detects 性别不符 (17th digit 2 = 女, but 性别=男)
                ["张三", "技术部", "男", "11010519491231002X", "13800138000", "2026-12-10", "2026-12-12", "CA1234", "正确", "", "", ""],
                # Row 3: Empty cached ID check -> fallback detects 校验码错; inverted dates -> 时间倒挂
                ["李四", "市场部", "女", "110105194912310021", "13900139000", "2026-12-15", "2026-12-10", "MU5678", "", "", "", ""],
            ],
        )
        t = self.storage.create_task(title="红薯节", workspace_dir=str(self.ws))
        tid = t["id"]
        self.storage.update_task_meta(tid, master_file=str(master))

        det = self.storage.detect_stage_columns(tid, save=True)
        self.assertIn("姓名", det["stage_columns"]["L1"])
        self.assertIn("身份证号", det["stage_columns"]["L2"])
        self.assertIn("航班信息", det["stage_columns"]["L3"])

        # L1 inspection hides L2/L3 columns and late check columns
        l1_res = self.storage.inspect_master_table(tid)
        self.assertEqual(l1_res["stage"], "L1")
        self.assertIn("部门", l1_res["visible_columns"])
        self.assertNotIn("身份证号", l1_res["visible_columns"])
        self.assertNotIn("航班信息", l1_res["visible_columns"])

        # L2 inspection unlocks L2 columns + ID/gender/time checks with empty-cache fallback!
        self.storage.switch_project_stage(tid, "L2", spawn_new_session=False)
        l2_res = self.storage.inspect_master_table(tid)
        self.assertIn("身份证号", l2_res["visible_columns"])
        self.assertNotIn("航班信息", l2_res["visible_columns"])
        by_col = l2_res["check_summary"]["by_column"]
        self.assertEqual(by_col["校验_性别"].get("性别不符"), 1)
        self.assertEqual(by_col["校验_身份证"].get("校验码错"), 1)
        self.assertEqual(by_col["校验_时间"].get("时间倒挂"), 1)

        # P0 override include_all_columns=True exposes L3 columns even in L2
        all_res = self.storage.inspect_master_table(tid, include_all_columns=True)
        self.assertIn("航班信息", all_res["visible_columns"])

    def test_post_write_audit_computes_delta_and_catches_lock_violation(self) -> None:
        master = self.ws / "主汇总表.xlsx"
        _write_minimal_xlsx(
            master,
            [
                ["姓名", "部门", "身份证号"],
                ["张三", "技术部", "11010519491231002X"],
            ],
        )
        t = self.storage.create_task(title="红薯节审计", workspace_dir=str(self.ws))
        tid = t["id"]
        self.storage.update_task_meta(tid, master_file=str(master))
        self.storage.lock_field_values(
            tid,
            [{"entity_key": "张三", "field": "身份证号", "value": "11010519491231002X", "source": "human_verified"}],
        )

        # Trigger backup_master_file (normally done by build_dispatch_prompt)
        self.storage.backup_master_file(tid)

        # Simulate AGY writing master file: adds 王五, AND accidentally overwrites 张三's locked ID!
        _write_minimal_xlsx(
            master,
            [
                ["姓名", "部门", "身份证号"],
                ["张三", "技术部", "110105194912310021"],
                ["王五", "财务部", "110105194912310011"],
            ],
        )

        # Submit without stats_delta -> Post-Write Audit auto-fills +1 · 共2人 AND injects L3 lock violation conflict!
        res = self.storage.submit_task_for_review(
            task_id=tid,
            summary="新增王五",
            artifact_paths=[str(master)],
            stats_delta="",
        )
        self.assertEqual(res["stats_delta"], "+1 · 共2人")
        self.assertEqual(res["post_write_audit"]["added_count"], 1)
        self.assertEqual(len(res["post_write_audit"]["lock_violations"]), 1)
        self.assertTrue(any("写后审计拦截" in c["desc"] for c in res["conflicts"]))


    def test_v1024_composite_key_auto_detect_and_unlock(self) -> None:
        master = self.ws / "主表重名测试.xlsx"
        _write_minimal_xlsx(
            master,
            [
                ["姓名", "部门", "身份证号"],
                ["张伟", "技术部", "11010519491231002X"],
                ["张伟", "财务部", "110105194912310011"],
            ],
        )
        t = self.storage.create_task(title="重名项目", workspace_dir=str(self.ws))
        tid = t["id"]
        # Binding master auto-populates stage_columns without manual click
        updated = self.storage.update_task_meta(tid, master_file=str(master))
        self.assertIn("姓名", updated["stage_columns"]["L1"])
        self.assertIn("身份证号", updated["stage_columns"]["L2"])

        # Lock and unlock via storage + verify snapshot carries field_locks
        self.storage.lock_field_values(
            tid,
            [{"entity_key": "技术部::张伟", "field": "身份证号", "value": "11010519491231002X", "source": "human_verified"}],
        )
        snap1 = self.storage.get_snapshot()
        t_snap = next(x for x in snap1["tasks"] if x["id"] == tid)
        self.assertEqual(len(t_snap["field_locks"]), 1)

        ul = self.storage.unlock_field_value(tid, "技术部::张伟", "身份证号")
        self.assertTrue(ul["removed"])
        snap2 = self.storage.get_snapshot()
        t_snap2 = next(x for x in snap2["tasks"] if x["id"] == tid)
        self.assertEqual(len(t_snap2["field_locks"]), 0)

        # Backup and add a third person with same name in another dept -> distinct composite key
        self.storage.backup_master_file(tid)
        _write_minimal_xlsx(
            master,
            [
                ["姓名", "部门", "身份证号"],
                ["张伟", "技术部", "11010519491231002X"],
                ["张伟", "财务部", "110105194912310011"],
                ["张伟", "市场部", "110105194912310038"],
            ],
        )
        sub = self.storage.submit_task_for_review(tid, summary="新增市场部张伟", artifact_paths=[str(master)])
        self.assertEqual(sub["post_write_audit"]["added_count"], 1)
        self.assertIn("张伟(市场部)", sub["post_write_audit"]["added_names"])

    def test_v1026_multi_round_conflict_closure_delta_balances(self) -> None:
        # Reproduce exact user scenario: v2 has 74 rows -> Round 1 adds 20 (94) with conflict -> Round 2 removes 1 (93)
        master = self.ws / "主表平账测试.xlsx"
        base_rows = [["姓名", "部门"]] + [[f"人员{i}", "技术部"] for i in range(1, 75)]
        _write_minimal_xlsx(master, base_rows)

        t = self.storage.create_task(title="平账项目", workspace_dir=str(self.ws))
        tid = t["id"]
        self.storage.update_task_meta(tid, master_file=str(master))

        # Before Round 1: backup 74-row v2 master
        self.storage.backup_master_file(tid)

        # Round 1: add 20 people -> 94 rows, with 1 pending conflict
        r1_rows = base_rows + [[f"新增{i}", "市场部"] for i in range(1, 21)]
        _write_minimal_xlsx(master, r1_rows)
        sub1 = self.storage.submit_task_for_review(
            tid,
            summary="首轮合并新增20人，发现1人需核减",
            artifact_paths=[str(master)],
            stats_delta="+20 · 共94人",
            conflicts=[{"id": "cf_rm", "desc": "人员1 需确认是否核减", "option_a": "核减", "option_b": "保留"}],
        )
        self.assertEqual(sub1["stats_delta"], "+20 · 共94人")
        self.assertEqual(sub1["versions"][-1]["status"], "pending_conflict")

        # User resolves conflict -> triggers backup_master_file again before Round 2
        self.storage.resolve_conflicts(tid, [{"id": "cf_rm", "choice": "核减"}])
        self.storage.backup_master_file(tid)

        # Round 2: remove 人员1 -> 93 rows, model reports only incremental "-1 · 共93人"
        r2_rows = [r for r in r1_rows if r[0] != "人员1"]
        _write_minimal_xlsx(master, r2_rows)
        sub2 = self.storage.submit_task_for_review(
            tid,
            summary="已按决议核减人员1",
            artifact_paths=[str(master)],
            stats_delta="-1 · 共93人",
        )
        # Must preserve full v2->v3 balanced delta: +20/-1 · 共93人 (74 + 20 - 1 = 93)!
        self.assertEqual(sub2["stats_delta"], "+20/-1 · 共93人")
        self.assertEqual(sub2["versions"][-1]["stats_delta"], "+20/-1 · 共93人")
        self.assertEqual(sub2["post_write_audit"]["before_count"], 74)
        self.assertEqual(sub2["post_write_audit"]["after_count"], 93)
        self.assertEqual(sub2["post_write_audit"]["added_count"], 20)
        self.assertEqual(sub2["post_write_audit"]["removed_count"], 1)

    def test_v1028_read_only_query_does_not_bump_version_and_artifact_does_not_hijack_master(self) -> None:
        master = self.ws / "主表.xlsx"
        _write_minimal_xlsx(master, [["姓名", "部门"], ["张三", "技术部"], ["李四", "市场部"]])
        t = self.storage.create_task(title="版本与主表保护", workspace_dir=str(self.ws))
        tid = t["id"]
        self.storage.update_task_meta(tid, master_file=str(master))

        # Round 1: real version v1
        self.storage.backup_master_file(tid)
        sub1 = self.storage.submit_task_for_review(tid, summary="v1 完成", artifact_paths=[str(master)], stats_delta="+2 · 共2人")
        self.assertEqual(len(sub1["versions"]), 1)

        # Pure read-only query: backup hash == master hash -> MUST stay v1 and keep stats_delta!
        bak1 = self.storage.backup_master_file(tid)
        # Backup dedup: second backup returns the exact same file path since content is unchanged
        bak2 = self.storage.backup_master_file(tid)
        self.assertEqual(bak1, bak2)

        q_res = self.storage.submit_task_for_review(
            tid,
            summary="| 部门 | 人数 |\n|---|---|\n| 技术部 | 1 |",
            artifact_paths=[str(master)],
        )
        self.assertEqual(len(q_res["versions"]), 1)
        self.assertTrue(q_res["latest_is_query"])
        self.assertEqual(q_res["stats_delta"], "+2 · 共2人")

        # Exporting an extra temporary sheet MUST NOT overwrite task["master_file"]
        export_tmp = self.ws / "临时催补名单.xlsx"
        _write_minimal_xlsx(export_tmp, [["姓名", "缺项"], ["张三", "缺电话"]])
        sub2 = self.storage.submit_task_for_review(tid, summary="已导出催补名单", artifact_paths=[str(export_tmp)])
        self.assertEqual(sub2["master_file"], str(master))
        self.assertEqual(len(sub2["versions"]), 2)
        self.assertFalse(sub2["latest_is_query"])

    def test_v1028_all_ignored_conflicts_close_pending_version_and_rollback_syncs_count(self) -> None:
        master = self.ws / "回滚同步测试.xlsx"
        _write_minimal_xlsx(master, [["姓名", "部门"], ["张三", "技术部"]])
        t = self.storage.create_task(title="忽略与回滚", workspace_dir=str(self.ws))
        tid = t["id"]
        self.storage.update_task_meta(tid, master_file=str(master))

        snap_before = self.storage.backup_master_file(tid)
        _write_minimal_xlsx(master, [["姓名", "部门"], ["张三", "技术部"], ["李四", "市场部"]])
        sub = self.storage.submit_task_for_review(
            tid,
            summary="新增李四",
            artifact_paths=[str(master)],
            stats_delta="+1 · 共2人",
            conflicts=[{"id": "c_ign", "desc": "轻微格式差异"}],
        )
        self.assertEqual(sub["versions"][-1]["status"], "pending_conflict")

        # Ignore all conflicts -> version status MUST close to "done"
        res_t, _ = self.storage.resolve_conflicts(tid, [{"id": "c_ign", "action": "ignore"}])
        self.assertEqual(res_t["versions"][-1]["status"], "done")

        # Rollback to 1-person snapshot -> stats_delta updates to 已回滚 · 共1人
        rb = self.storage.rollback_task_snapshot(tid, snap_before, str(master))
        self.assertEqual(rb["restored_path"], str(master))
        after_rb = self.storage.get_task(tid)
        self.assertEqual(after_rb["stats_delta"], "共1人")
        self.assertEqual(after_rb["versions"], [])

    def test_v1029_time_travel_rollback_restores_file_version_summary_and_timeline(self) -> None:
        master = self.ws / "时光倒流主表.xlsx"
        _write_minimal_xlsx(master, [["姓名", "部门"], ["张三", "技术部"], ["李四", "市场部"]])
        t = self.storage.create_task(title="时光回滚测试", workspace_dir=str(self.ws))
        tid = t["id"]
        self.storage.update_task_meta(tid, master_file=str(master))

        # v1 with note1
        self.storage.add_note_node(tid, "第一批汇总")
        self.storage.backup_master_file(tid)
        sub1 = self.storage.submit_task_for_review(tid, summary="v1 完成：共2人", artifact_paths=[str(master)], stats_delta="+2 · 共2人")
        self.assertEqual(len(sub1["versions"]), 1)

        # v2 with note2 and 3 people
        self.storage.add_note_node(tid, "第二批新增王五")
        v2_bak = self.storage.backup_master_file(tid)
        _write_minimal_xlsx(master, [["姓名", "部门"], ["张三", "技术部"], ["李四", "市场部"], ["王五", "财务部"]])
        sub2 = self.storage.submit_task_for_review(tid, summary="v2 完成：新增王五", artifact_paths=[str(master)], stats_delta="+1 · 共3人")
        self.assertEqual(len(sub2["versions"]), 2)
        self.assertEqual(sub2["ai_summary"], "v2 完成：新增王五")

        # Time-travel rollback v2 using v2's backup_snapshot -> everything returns to v1!
        rb = self.storage.rollback_task_snapshot(tid, v2_bak, str(master))
        self.assertEqual(rb["restored_version"], 1)
        self.assertEqual(rb["undone_count"], 1)

        after = self.storage.get_task(tid)
        self.assertEqual(len(after["versions"]), 1)
        self.assertEqual(after["versions"][-1]["version"], 1)
        self.assertEqual(after["ai_summary"], "v1 完成：共2人")
        self.assertEqual(after["stats_delta"], "+2 · 共2人")
        # Note1 stays merged=True, Note2 flips back to merged=False!
        notes_by_text = {n.get("text"): n for n in after["timeline"] if n.get("kind") == "note"}
        self.assertTrue(notes_by_text["第一批汇总"]["merged"])
        self.assertFalse(notes_by_text["第二批新增王五"]["merged"])

if __name__ == "__main__":
    unittest.main()
