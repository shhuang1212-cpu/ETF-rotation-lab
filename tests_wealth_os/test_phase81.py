"""Phase 8.1: recovery from stale session instances after a Streamlit reload."""
import unittest
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from unittest.mock import patch
from wealth_os import membership as m, advisor_service as s
from wealth_os import membership_ui as mu, advisor_service_ui as au
from wealth_os.sandbox_session import ensure_members, ensure_advisor, SandboxInitializationError
from test_phase8 import DAY, NOW, A1, TRACK, RenderRecorder


def state_with_grant():
    members = m.Sandbox(DAY)
    owner = members.sign_in("SIM-A-戶長", NOW, confirmed=True)
    advisor = s.Sandbox(members)
    token = advisor.sign_in(A1, NOW, confirmed=True)
    advisor.grant(owner, A1, TRACK, 7, NOW, confirmed=True)
    ledger = {"unchanged": ["outside both demo namespaces"]}
    return {"member7_service": members, "member7_token": owner,
            "advisor8_service": advisor, "advisor8_token": token,
            "member7_work_old_control": 123, "advisor8_owner_old_confirm": True,
            "advisor8_work_old_control": 456, "ledger": ledger}


def foreign_class_instance():
    # Simulate import/reload class identity change without mutating shared imports.
    src = Path(m.__file__)
    spec = spec_from_file_location("wealth_os._simulated_previous_membership", src)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Sandbox(DAY)


class CompatibilityTests(unittest.TestCase):
    def test_clean_start_and_ordinary_rerun(self):
        state = {}
        members, advisor, mr, ar = ensure_advisor(state, DAY)
        self.assertFalse(mr or ar)
        self.assertIs(ensure_members(state, DAY)[0], members)
        result = ensure_advisor(state, DAY)
        self.assertIs(result[0], members)
        self.assertIs(result[1], advisor)
        self.assertEqual(result[2:], (False, False))

    def test_current_valid_grant_is_not_lost(self):
        state = state_with_grant()
        members, advisor, mr, ar = ensure_advisor(state, DAY)
        self.assertIs(members, state["member7_service"])
        self.assertIs(advisor, state["advisor8_service"])
        self.assertFalse(mr or ar)
        self.assertEqual(len(advisor.advisor_cases(state["advisor8_token"], NOW)), 1)
        self.assertEqual(members.whoami(state["member7_token"], NOW)["role"], "戶長")
        self.assertEqual(state["advisor8_work_old_control"], 456)

    def test_foreign_class_even_with_current_marker_is_rejected_and_reset(self):
        old = foreign_class_instance()
        self.assertEqual(old._session_schema, m.SESSION_SCHEMA)
        self.assertIsNot(type(old), m.Sandbox)
        with self.assertRaises(ValueError):
            s.Sandbox(old)
        state = state_with_grant()
        state["member7_service"] = old
        old_owner, old_adv, ledger = state["member7_token"], state["advisor8_token"], state["ledger"]
        members, advisor, mr, ar = ensure_advisor(state, DAY)
        self.assertTrue(mr)
        self.assertFalse(ar)
        self.assertIs(type(members), m.Sandbox)
        self.assertIs(advisor._members, members)
        self.assertIs(state["ledger"], ledger)
        self.assertEqual(set(state), {"ledger", "member7_service", "advisor8_service"})
        with self.assertRaises(ValueError):
            members.whoami(old_owner, NOW)
        with self.assertRaises(ValueError):
            advisor.whoami(old_adv, NOW)
        new_token = advisor.sign_in(A1, NOW, confirmed=True)
        self.assertEqual(advisor.advisor_cases(new_token, NOW), [])

    def test_current_class_legacy_instance_without_marker(self):
        state = state_with_grant()
        old = state["member7_service"]
        del old._session_schema
        with self.assertRaises(ValueError):
            s.Sandbox(old)
        members, reset = ensure_members(state, DAY)
        self.assertTrue(reset)
        self.assertIsNot(members, old)
        self.assertEqual(set(state), {"ledger", "member7_service"})

    def test_missing_membership_with_orphan_advisor(self):
        state = state_with_grant()
        del state["member7_service"]
        self.assertTrue(ensure_advisor(state, DAY)[2])
        self.assertEqual(set(state), {"ledger", "member7_service", "advisor8_service"})

    def test_corrupt_member_objects_do_not_migrate(self):
        for old in (None, {}, "legacy", m.Sandbox(DAY)):
            if type(old) is m.Sandbox:
                del old._sessions
            with self.subTest(old=old):
                state = {"member7_service": old, "member7_token": "obsolete"}
                self.assertTrue(ensure_members(state, DAY)[1])
                self.assertNotIn("member7_token", state)

    def test_stale_advisor_only_preserves_member(self):
        for mode in ("missing marker", "wrong member", "bad object", "missing grants"):
            with self.subTest(mode=mode):
                state = state_with_grant()
                members, old_advisor = state["member7_service"], state["advisor8_service"]
                owner, old_token = state["member7_token"], state["advisor8_token"]
                if mode == "missing marker":
                    del old_advisor._session_schema
                elif mode == "wrong member":
                    old_advisor._members = m.Sandbox(DAY)
                elif mode == "missing grants":
                    del old_advisor._grants
                else:
                    state["advisor8_service"] = {}
                new_members, new_advisor, mr, ar = ensure_advisor(state, DAY)
                self.assertFalse(mr)
                self.assertTrue(ar)
                self.assertIs(new_members, members)
                self.assertEqual(state["member7_token"], owner)
                self.assertEqual(members.whoami(owner, NOW)["role"], "戶長")
                self.assertEqual(new_advisor.owner_cases(owner, NOW), [])
                with self.assertRaises(ValueError):
                    new_advisor.whoami(old_token, NOW)
                self.assertEqual(state["member7_work_old_control"], 123)
                self.assertNotIn("advisor8_owner_old_confirm", state)

    def test_phase8_render_old_member_recovers_and_prompts(self):
        state = state_with_grant()
        state["member7_service"] = foreign_class_instance()
        rec = RenderRecorder(None, state)
        au.render(DAY, lambda cards: rec.metrics.extend(cards), st=rec, now=NOW)
        self.assertIn("1. 由家庭決定分享哪些資料", rec.sections)
        self.assertNotIn("新增／更新一筆虛構授權", rec.sections)
        self.assertTrue(any("重新進入示範身分" in w for w in rec.warnings))
        self.assertEqual(rec.session_state["ledger"], state["ledger"])

    def test_phase7_render_legacy_member_resets_dependent_advisor(self):
        state = state_with_grant()
        del state["member7_service"]._session_schema
        rec = RenderRecorder(None, state)
        mu.render(DAY, lambda cards: rec.metrics.extend(cards), st=rec, now=NOW)
        self.assertIn("1. 選擇想試用的身分", rec.sections)
        self.assertTrue(any("重新選擇身分" in w for w in rec.warnings))
        self.assertNotIn("advisor8_service", rec.session_state)
        self.assertNotIn("member7_token", rec.session_state)
        self.assertEqual(rec.session_state["ledger"], state["ledger"])

    def test_phase8_render_stale_advisor_keeps_active_owner(self):
        state = state_with_grant()
        del state["advisor8_service"]._session_schema
        rec = RenderRecorder(None, state)
        au.render(DAY, lambda cards: rec.metrics.extend(cards), st=rec, now=NOW)
        self.assertIn("新增／更新一筆虛構授權", rec.sections)
        self.assertTrue(any("會員與其他帳本資料不受影響" in w for w in rec.warnings))
        self.assertEqual(rec.session_state["member7_token"], state["member7_token"])

    def test_initialization_failure_is_safe_and_does_not_touch_ledger(self):
        state = state_with_grant()
        state["advisor8_service"] = {}
        rec = RenderRecorder(None, state)
        with patch.object(s, "Sandbox", side_effect=ValueError("private details")):
            au.render(DAY, lambda cards: rec.metrics.extend(cards), st=rec, now=NOW)
        self.assertTrue(any("修復包完整更新" in w for w in rec.warnings))
        self.assertFalse(any("private details" in w for w in rec.warnings))
        self.assertNotIn("advisor8_token", rec.session_state)
        self.assertNotIn("advisor8_service", rec.session_state)
        self.assertEqual(rec.session_state["ledger"], state["ledger"])
        self.assertEqual(rec.session_state["member7_token"], state["member7_token"])

    def test_member_module_failure_discards_related_state(self):
        state = state_with_grant()
        state["member7_service"] = None
        with patch.object(m, "Sandbox", side_effect=ValueError("bad initialization")):
            with self.assertRaises(SandboxInitializationError):
                ensure_members(state, DAY)
        self.assertEqual(set(state), {"ledger"})


if __name__ == "__main__":
    unittest.main()
