"""Exercise the database pane and composer with an isolated v0.5 profile."""
import unittest
from pathlib import Path
from unittest.mock import patch

import database_ui_offscreen as ui
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest


class DatabaseV05Offscreen(ui.DatabaseWidgetOffscreenTests):
    """Small, deterministic checks for the v0.5 presentation contract."""

    _V05_CAPABILITIES = [
        "scopes_v3", "schema_v1", "lazy_stdio", "history_v1", "history_v2",
        "documents_v1", "document_only_runs_v1", "knowledge_v1",
        "multisource_ask_v1", "knowledge_preview_v1", "run_events_v1",
        "run_snapshot_v1", "frame_preview_v1", "clarification_choice_v1",
        "answer_updates_v1", "sqlite_snapshot_v1", "knowledge_synonyms_v1",
        "knowledge_examples_v1", "diagnosis_summary_v1", "number_provenance_v1",
    ]

    def _prepare_v05_app(self):
        """Start the actual QML page on software rendering with a v0.5 snapshot."""
        backend, profile, assets, warnings = self._create_database_app()
        original = assets.paths
        self.enterContext(patch.object(
            assets, "paths",
            side_effect=lambda key, **kw: ({"engine": "fixture", "weights": "fixture"}
                                           if key.startswith("data-qa-") else original(key, **kw)),
        ))
        for row in assets._rows.values():
            row["state"] = "installed"
        assets.changed.emit()
        assets.assetsChanged.emit()
        backend.dismissProviderWelcome()
        backend._view.workspace = str(profile / "workspace")
        Path(backend._view.workspace).mkdir(parents=True, exist_ok=True)
        manager = backend.database
        manager._disk = dict(bridge_version="0.5.0", protocol_version=5,
                             capabilities=list(self._V05_CAPABILITIES))
        manager.changed.emit()
        self.window.settings(15)
        self._wait(lambda: self._find("databaseOpenLibrary"), "settings")
        QTest.qWait(500)
        self._click(self._find("databaseOpenLibrary"))
        QTest.qWait(550)
        self._wait(lambda: self._find("databasePane") is not None, "database pane")
        return backend, profile, manager, warnings

    def _publish_trace(self, manager, trace):
        """Persist and publish a synthetic trace through the real manager signal."""
        manager._merge(manager._current(), [trace])
        manager.traceRowsReady.emit(manager.traceSession, [trace])
        self.application.processEvents()

    def _open_trace(self, manager, trace):
        pane = self._find("databasePane")
        self._click(self._find("databaseTab_1"))
        import time
        record = manager._current()
        manager.handle_event(record, dict(type="database_trace", phase="start", id="progress",
                                          args={"question": "销售额？"}, timestamp=int(time.time()*1000) - 61000))
        manager.handle_event(record, dict(type="database_progress", stage_message="正在统计销售额"))
        progress = self._find("databaseActiveAsk")
        self.assertTrue(progress.isVisible())
        self.assertIn("正在统计销售额", progress.property("text"))
        self.assertIn("可先离开", progress.property("text"))
        manager.handle_event(record, dict(type="database_trace", phase="end", id="progress", result={}))
        self._publish_trace(manager, trace)
        name = "databaseTraceRow_" + trace["run_id"]
        self._wait(lambda: bool(self._find(name) and self._find(name).isVisible()), "trace row")
        row = self._find(name)
        self._click(row)
        card_name = "databaseTraceCard_" + trace["run_id"]
        self._wait(lambda: bool(self._find(card_name) and self._find(card_name).isVisible()), "trace card")
        card = self._find(card_name)
        return card

    def test_experience(self):
        """Exercise composer, materials, run events, preview and explicit user actions."""
        backend, profile, manager, warnings = self._prepare_v05_app()
        self._mixed(backend, profile, manager, warnings)
        backend._view.attachments = []
        backend.attachmentsChanged.emit()
        self._materials(backend, manager, warnings)
        record = backend._view
        record.database_clarification = "run-clarify"
        record.database_clarification_payload = {
            "run_id": "run-clarify",
            "question": "按哪一个日期统计？",
            "why_it_matters": "下单和发货时间跨月不同。",
            "options": [
                {"id": "a", "title": "下单时间", "description": "按 Order Date 统计"},
                {"id": "b", "title": "发货时间", "description": "按 Ship Date 统计"},
            ],
            "evidence_preview": {"columns": ["日期", "金额"], "rows": [["2025-01-01", "12.30"]]},
            "allow_custom": True,
        }
        manager.pendingClarificationChanged.emit()
        self._wait(lambda: bool(self._find("databaseClarificationCard")
                                and self._find("databaseClarificationCard").isVisible()),
                   "clarification card")
        QTest.qWait(350)
        card = self._find("databaseClarificationCard")
        self.assertLessEqual(card.height(), 260)
        self.assertIn("按哪一个日期统计？", self._all_text(card))
        self.assertIn("下单时间", self._all_text(card))
        self.assertIn("参考数据", self._all_text(card))
        options = self._find("databaseClarificationOptions")
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier,
                         options.mapToScene(QPointF(6, 12)).toPoint())
        self.application.processEvents()
        self.assertEqual(card.property("selectedChoice"), "下单时间")
        with patch.object(manager, "submitClarification", return_value=True) as submit:
            self._click(self._find("databaseClarificationSubmit"))
            submit.assert_called_once_with("run-clarify", "下单时间", "")
        with patch.object(manager, "cancelClarification") as cancel:
            self._click(self._find("databaseClarificationCancel"))
            cancel.assert_called_once_with("run-clarify")
        self.assertFalse(warnings, warnings)

        manager.end_run(record)
        self.enterContext(patch.object(manager, "_online", return_value=True))
        self.enterContext(patch.object(manager.backend, "get_frame", return_value={
            "columns": ["地区", "销售额"], "rows": [["华东", "1280000.50"]],
            "preview_row_count": 1, "total_available_rows": 1000, "row_count": 2000, "truncated": True}))
        trace = {
            "run_id": "run-detail-v05", "question": "各地区销售额是多少？",
            "answer": "华东最高。", "status": "warning", "scope": "global", "scope_id": "global",
            "main_frame_id": "f02", "revision": 2, "row_count": 2, "duration_ms": 123,
            "sql_frames": [
                {"frame_id": "f01", "source_name": "订单明细", "sql": "SELECT region FROM orders", "row_count": 4},
                {"frame_id": "f02", "source_name": "地区汇总", "sql": 'SELECT region, SUM(amount) FROM "main"."orders" JOIN "Superstore Orders" ON 1', "row_count": 2},
            ],
            "number_check": {"status": "verified", "checked_count": 2, "mismatch_count": 0},
            "diagnosis_summary": "有一条记录缺少地区字段。", "followups": ["按月拆分"],
            "rule_proposal": {"title": "金额口径", "content": "排除退款", "scope": "global", "scope_id": "global"},
            "citations": [], "warnings": ["缺少地区"],
        }
        card = self._open_trace(manager, trace)
        self.assertIn("华东最高。", self._all_text(card))
        self.assertIn("数字已核验", self._all_text(card))
        self.assertIn("诊断摘要", self._all_text(card))
        tab0, tab1 = self._find("databaseTraceFrameTab_0"), self._find("databaseTraceFrameTab_1")
        self.assertTrue(tab0.isVisible() and tab1.isVisible())
        self._click(tab0)
        sql_toggle = self._find("databaseTraceSqlToggle")
        self._click(sql_toggle)
        sql = self._find("databaseTraceFrameSql")
        self.assertTrue(sql.isVisible())
        self.assertIn("SELECT region FROM orders", sql.property("text"))
        self._click(tab1)
        self.assertIn("SELECT region, SUM(amount)", self._find("databaseTraceFrameSql").property("text"))

        self._wait(lambda: "华东" in self._all_text(card), "preview")
        self.assertIn("华东", self._all_text(card))
        self.assertIn("显示前 1 行，共 2000 行", self._all_text(card))
        self.assertTrue(self._find("databaseFramePreviewExport").isVisible())

        with patch.object(manager, "acceptProposal") as accepted:
            self._find("databaseProposalAccept").clicked.emit()
            self.assertEqual(accepted.call_args.args[:2], ("run-detail-v05", "rule"))
        self._find("databaseTracePinQuestion").clicked.emit()
        self.assertEqual(manager.listSavedQuestions("global", "global")[0]["question"], trace["question"])
        with patch.object(backend, "send", return_value=True):
            self._find("databaseTraceFollowup").clicked.emit()
            self.assertEqual(record.staged_starter, ("按月拆分", "", "global"))
        self._find("databaseTraceSaveExample").clicked.emit()
        QTest.qWait(400)
        self.assertEqual(self._find("databaseExampleTables").property("text"), "orders, Superstore Orders")
        self.assertEqual(self._find("databaseExampleSql").property("text"), trace["sql_frames"][1]["sql"])
        QTest.keyClick(self.window, Qt.Key_Escape)
        backend.setLanguage("en")
        backend.setTheme("dark")
        self.window.resize(1060, 800)
        QTest.qWait(500)
        self.assertTrue(card.isVisible())
        self.assertLessEqual(self._find("databasePane").width(), 1060)
        self.assertFalse(warnings, warnings)

    def _materials(self, backend, manager, warnings):
        manager._knowledge_rows["global", "global"] = {
            "documents": [], "rules": [], "descriptions": [],
            "synonyms": [{"id": "syn-1", "synonym": "销售额", "canonical": "amount", "enabled": True}],
            "examples": [{"id": "ex-1", "question": "销售额？", "sql": "SELECT SUM(amount)", "verified_by_user": True}],
        }
        manager._rows["global", "global"] = [{
            "source_id": "sales", "name": "sales.csv", "state": "ready",
            "starters": ["按地区和月份汇总各渠道的销售额，并列出每个月销售额最高的十种商品" * 3],
            "tables": [{"name": "orders", "row_count": 10,
                        "columns": [{"name": "amount", "type": "REAL"}]}],
        }]
        manager._rows["global", "global"].append({
            "source_id": "cost", "name": "cost.csv", "state": "ready", "starters": ["总成本？"],
        })
        source_rows = list(manager._rows["global", "global"])
        self.enterContext(patch.object(
            manager, "_cold",
            side_effect=lambda scope, key: source_rows if scope == "global" else [],
        ))
        manager.knowledgeChanged.emit()
        manager.sourcesChanged.emit()
        self.application.processEvents()
        self._wait(lambda: self._find("databaseLibrary_global_synonym_syn-1") is not None, "synonym row")
        self._wait(lambda: self._find("databaseLibrary_global_example_ex-1") is not None, "example row")

        self._wait(lambda: self._find("databaseSourceFilter_2") is not None, "source chips")
        QTest.qWait(150)
        self.assertEqual(self._find("databaseStarter_0_text").property("lineCount"), 2)
        self._click(self._find("databaseSourceFilter_2"))
        self.assertFalse(self._find("databaseStarter_0").isVisible())
        self.assertTrue(self._find("databaseStarter_1").isVisible())
        self._click(self._find("databaseSourceFilter_0"))
        self.assertTrue(self._find("databaseStarter_0").isVisible())
        scope_id = manager.workspaceScopeId
        manager.saveQuestion("project", scope_id, {"question": "常用销售额问题"})
        manager.savedQuestionsChanged.emit()
        self._wait(lambda: self._find("databaseSavedQuestion_0") is not None, "saved question")
        self.assertIn("常用销售额问题", self._all_text(self._find("databaseSavedQuestions")))

        add = self._find("databaseGlobalAddButton")
        QTest.qWait(420)
        self._click(add)
        QTest.qWait(400)
        self._wait(lambda: bool(self._find("databasePaneNewSynonym")
                                and self._find("databasePaneNewSynonym").isVisible()), "material menu")
        self._click(self._find("databasePaneNewSynonym"))
        QTest.qWait(420)
        self._find("databaseSynonymText").setProperty("text", "营收")
        self._find("databaseSynonymCanonical").setProperty("text", "amount")
        table_field = self._find("databaseSynonymTable")
        table_field.setProperty("text", " ")
        self.assertFalse(self._find("databaseSynonymSave").isEnabled())
        table_field.setProperty("text", "orders")
        with patch.object(manager, "saveSynonym") as save_synonym:
            self._click(self._find("databaseSynonymSave"))
            self.assertTrue(save_synonym.called)
            self.assertEqual(save_synonym.call_args.args[0:2], ("global", "global"))

        QTest.qWait(420)
        self._click(add)
        QTest.qWait(400)
        self._wait(lambda: bool(self._find("databasePaneNewExample")
                                and self._find("databasePaneNewExample").isVisible()), "material menu again")
        self._click(self._find("databasePaneNewExample"))
        QTest.qWait(420)
        self._find("databaseExampleQuestion").setProperty("text", "本月销售额？")
        self._find("databaseExampleSql").setProperty("text", "SELECT SUM(amount) FROM orders")
        self._find("databaseExampleTables").setProperty("text", " , ")
        self.assertFalse(self._find("databaseExampleSave").isEnabled())
        self._find("databaseExampleTables").setProperty("text", "orders")
        with patch.object(manager, "saveExample") as save_example:
            self._click(self._find("databaseExampleSave"))
            self.assertTrue(save_example.called)
            payload = save_example.call_args.args[2]
            self.assertTrue(payload["verified_by_user"])
            self.assertEqual(payload["referenced_tables"], ["orders"])
            manager.exampleSaveFinished.emit(save_example.call_args.args[3], False)
            self.assertTrue(self._find("databaseExampleSave").isEnabled())
            self._click(self._find("databaseExampleSave"))
            manager.exampleSaveFinished.emit(save_example.call_args.args[3], True)

        # The table menu opens the existing field dialog, whose first choice is
        # the backend-supported table-level description (column_name == "").
        QTest.qWait(420)
        table = self._find("databaseLibrary_global_table_sales")
        QTest.mouseClick(self.window, Qt.RightButton, Qt.NoModifier,
                         table.mapToScene(table.boundingRect().center()).toPoint())
        self._wait(lambda: self._find("databaseSourceMenu").property("opened"), "table context menu")
        QTest.qWait(400)
        self.assertTrue(self._find("databaseMenuDescription").isVisible())
        self._click(self._find("databaseMenuDescription"))
        QTest.qWait(420)
        self._wait(lambda: bool(self._find("databaseFieldSelector")
                                and self._find("databaseFieldSelector").isVisible()), "field dialog")
        selector = self._find("databaseFieldSelector")
        QTest.qWait(420)
        self.assertIn("整张表（表级说明）", selector.property("currentText"))
        QTest.keyClick(self.window, Qt.Key_Escape)
        QTest.qWait(400)
        self.assertFalse(warnings, warnings)

    def _mixed(self, backend, profile, manager, warnings):
        """Mixed files are classified in-place and the one-click CTA updates usage."""
        manager.setSessionEnabled(True)
        backend._view.attachments = [
            {"id": "sheet", "kind": "file", "name": "sales.csv", "path": str(profile / "sales.csv"),
             "databaseUsage": "database"},
            {"id": "guide", "kind": "file", "name": "guide.md", "path": str(profile / "guide.md"),
             "databaseUsage": "ordinary"},
        ]
        backend.attachmentsChanged.emit()
        manager.changed.emit()
        self._wait(lambda: bool(self._find("databaseMixedAttachmentBanner")
                                and self._find("databaseMixedAttachmentBanner").isVisible()),
                   "mixed attachment banner")
        banner = self._find("databaseMixedAttachmentBanner")
        self.assertIn("检测到表格和文档", "".join(self._all_text(banner)))
        self._wait(lambda: bool(self._find("databaseScopeSummary")
                                and self._find("databaseScopeSummary").isVisible()),
                   "database scope summary")
        scope = self._find("databaseScopeSummary")
        self.assertIn("数据库已启用", "".join(self._all_text(scope)))
        with patch.object(manager, "_knowledge_preflight"):
            self._click(self._find("databaseUseAllDocumentsButton"))
        self._wait(lambda: backend._view.attachments[1].get("databaseUsage") == "turn_ref",
                   "ordinary document promoted to query reference")
        self.assertFalse(warnings, warnings)


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.TestSuite([DatabaseV05Offscreen("test_experience")]))
    raise SystemExit(not result.wasSuccessful())
