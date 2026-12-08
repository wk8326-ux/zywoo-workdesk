"""Unit tests for Stage 2: stage gates, guardrails, field locks & HITL triage."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from domains.guardrails import validate_cn_id_number, validate_mobile_phone  # noqa: E402
from storage import WorkdeskStorage  # noqa: E402


class Stage2GuardrailsAndInboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name) / "data"
        self.storage = WorkdeskStorage(self.data_dir)
        self.task = self.storage.create_task(title="红薯节接待", workspace_dir=str(self.tmp.name))
        self.tid = self.task["id"]

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_cn_id_and_mobile_deterministic_validation(self) -> None:
        ok_id, _ = validate_cn_id_number("11010519491231002X")
        self.assertTrue(ok_id)
        bad_id, err = validate_cn_id_number("110105194912310021")
        self.assertFalse(bad_id)
        self.assertIn("校验码", err)

        self.assertTrue(validate_mobile_phone("13800138000")[0])
        self.assertFalse(validate_mobile_phone("12345")[0])

    def test_field_locks_block_empty_and_bad_downgrade_but_interrupt_valid_conflict(self) -> None:
        # Human verified correct ID card & agent enriched dept
        res_lock = self.storage.lock_field_values(
            self.tid,
            [
                {"entity_key": "李四", "field": "身份证号", "value": "11010519491231002X", "source": "human_verified"},
                {"entity_key": "张三", "field": "部门", "value": "技术部", "source": "agent_enriched"},
            ],
        )
        self.assertEqual(res_lock["updated"], 2)

        # Switch to L2 and test 3 incoming changes
        self.storage.switch_project_stage(self.tid, "L2", spawn_new_session=False)
        guard = self.storage.validate_table_changes(
            self.tid,
            [
                # 1. Empty dept trying to overwrite AI-enriched dept -> auto_blocked
                {"entity_key": "张三", "field": "部门", "old_value": "技术部", "new_value": "", "source": "raw_import"},
                # 2. Bad old ID trying to overwrite human_verified ID -> auto_blocked silently
                {"entity_key": "李四", "field": "身份证号", "new_value": "110105194912310021", "source": "raw_import"},
                # 3. Valid different ID trying to overwrite human_verified ID -> L3 interrupt
                {"entity_key": "李四", "field": "身份证号", "new_value": "110105194912310011", "source": "raw_import"},
            ],
        )
        self.assertEqual(guard["stage"], "L2")
        self.assertEqual(len(guard["auto_blocked"]), 2)
        self.assertEqual(len(guard["interrupts"]), 1)
        self.assertEqual(guard["interrupts"][0]["severity"], "L3")
        self.assertEqual(guard["interrupts"][0]["category"], "data_conflict")

    def test_l1_stage_suppresses_late_missing_fields_into_passive_gaps(self) -> None:
        # In L1, missing ID/flight should be routed to passive_gaps, not blocking conflicts
        submitted = self.storage.submit_task_for_review(
            task_id=self.tid,
            summary="L1 首轮汇总",
            conflicts=[
                {"id": "c1", "desc": "王五缺少身份证号和航班信息", "category": "missing_info"},
                {"id": "c2", "desc": "已自动按花名册补全张三部门", "severity": "L1"},
                {"id": "c3", "desc": "花名册查无此人：赵六", "severity": "L3", "category": "data_conflict"},
            ],
        )
        self.assertEqual(len(submitted["conflicts"]), 1)
        self.assertEqual(submitted["conflicts"][0]["id"], "c3")
        self.assertEqual(len(submitted["passive_gaps"]), 1)
        self.assertEqual(submitted["passive_gaps"][0]["id"], "c1")
        self.assertEqual(len(submitted["auto_resolved_notes"]), 1)

    def test_hitl_four_way_actions_ignore_and_respond(self) -> None:
        self.storage.submit_task_for_review(
            task_id=self.tid,
            summary="待拍板",
            conflicts=[
                {"id": "c_ign", "desc": "单位简称略有差异", "severity": "L3"},
                {"id": "c_rsp", "desc": "接机拼车方案待确认", "severity": "L3", "category": "action_approval"},
            ],
        )
        updated, res_text = self.storage.resolve_conflicts(
            self.tid,
            [
                {"id": "c_ign", "action": "ignore"},
                {"id": "c_rsp", "action": "respond", "note": "改派商务车 18:30 接"},
            ],
        )
        self.assertEqual(len(updated["conflicts"]), 0)
        # Ignored item should NOT enter pending_resolutions
        self.assertEqual(len(updated["pending_resolutions"]), 1)
        self.assertIn("改派商务车", res_text)
        self.assertNotIn("单位简称", res_text)

    def test_stage_switch_prompt_and_handoff(self) -> None:
        sw = self.storage.switch_project_stage(self.tid, "L3", spawn_new_session=False)
        self.assertEqual(sw["stage"], "L3")
        prompt = self.storage.build_dispatch_prompt(self.tid)
        self.assertIn("L3", prompt)
        self.assertIn("P0 显式指令穿透", prompt)
        self.assertIn("validate_table_changes", prompt)

        handoff = self.storage.build_stage_handoff_prompt(self.tid, "L3")
        self.assertIn("阶段交接摘要", handoff)
        self.assertIn("doorbell.py", handoff)


if __name__ == "__main__":
    unittest.main()
