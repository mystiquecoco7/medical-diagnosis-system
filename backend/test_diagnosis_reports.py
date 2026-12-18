import base64
import json
import logging
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from PIL import Image

from modules.diagnosis_engine.agents import MedicalAgentBrain
from modules.image_analysis.yolo_detector import PneumoniaDetector


class DiagnosisReportTests(TestCase):
    @classmethod
    def setUpClass(cls):
        with (
            patch("logging.handlers.RotatingFileHandler", return_value=logging.NullHandler()),
            patch("modules.diagnosis_engine.workflow.MultimodalDiagnosisWorkflow"),
            patch.dict("os.environ", {"SILICONFLOW_API_KEY": ""}),
        ):
            import main

        cls.backend = main

    def setUp(self):
        project_root = Path(__file__).resolve().parents[1]
        directory = self.enterContext(TemporaryDirectory(prefix="diagnosis-test-", dir=project_root))
        self.image_root = Path(directory) / "uploads"
        self.enterContext(patch("database.DB_PATH", str(Path(directory) / "test.sqlite")))
        self.enterContext(patch.object(self.backend, "IMAGE_TEMP_ROOT", self.image_root))
        self.workflow = self.enterContext(patch.object(self.backend, "workflow"))
        self.client = self.enterContext(TestClient(self.backend.app))
        account = {"userName": "DemoDoctor", "userPassword": "ExampleQA-4729", "consentAccepted": True}
        self.assertEqual(self.client.post("/api/register", json=account).json()["code"], 0)
        login = self.client.post("/api/loginVerification", json={
            "userLoginKey": account["userName"], "userPassword": account["userPassword"], "userLoginKeyType": 0,
        }).json()["data"]
        self.client.headers["Authorization"] = "Bearer " + login["accessToken"]
        self.encoded_image = self.make_image()

    @staticmethod
    def make_image():
        buffer = BytesIO()
        Image.new("RGB", (192, 192), "gray").save(buffer, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")

    def submit(self, **fields):
        response = self.client.post("/api/multimodalDiagnosisSubmitTask", json=fields)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def counts(self):
        with closing(self.backend.get_db()) as connection:
            return (
                connection.execute("SELECT COUNT(*) FROM diagnosis_reports").fetchone()[0],
                connection.execute("SELECT COUNT(*) FROM medical_records").fetchone()[0],
            )

    def test_text_only_report_has_no_image_score_or_assumed_risk(self):
        first = self.submit(texts=["示例"])
        second = self.submit(texts=["示例"])
        self.assertEqual(first["code"], 0)
        self.assertEqual(second["code"], 0)
        self.assertNotEqual(first["taskId"], second["taskId"])
        data = first["data"]
        self.assertIsNone(data["resnet_score"])
        self.assertIsNone(data["pneumonia_detected"])
        self.assertEqual(data["image_status"], "not_provided")
        self.assertEqual(data["severity"], "UNKNOWN")
        self.assertEqual(data["chart_data"], [])
        self.assertIn("未上传胸片", data["report_data"]["image_findings"])
        with closing(self.backend.get_db()) as connection:
            row = connection.execute(
                "SELECT resnet_score, image_findings, severity FROM diagnosis_reports WHERE report_id = ?",
                (first["taskId"],),
            ).fetchone()
        self.assertIsNone(row["resnet_score"])
        self.assertEqual(row["image_findings"], data["report_data"]["image_findings"])
        self.assertEqual(row["severity"], data["severity"])
        self.assertEqual(self.counts(), (2, 0))
        pdf = self.client.post("/api/exportReportPDF", json={"reportId": first["taskId"]})
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_account_fields_and_unique_contact_follow_the_login_contract(self):
        credentials = {"userName": "New Doctor", "userPassword": "ExampleQA-4729", "userContact": "audit@example.invalid"}
        self.assertNotEqual(self.client.post("/api/register", json=credentials).json()["code"], 0)
        registered = self.client.post("/api/register", json={**credentials, "consentAccepted": True}).json()
        self.assertEqual(registered["code"], 0)
        duplicate = self.client.post("/api/register", json={
            **credentials, "userName": "Another Doctor", "consentAccepted": True,
        }).json()
        self.assertNotEqual(duplicate["code"], 0)
        for key, kind in ((registered["userId"], 0), (registered["username"], 0), (credentials["userContact"], 1)):
            with self.subTest(key=key):
                login = self.client.post("/api/loginVerification", json={
                    "userLoginKey": key, "userPassword": credentials["userPassword"], "userLoginKeyType": kind,
                }).json()
                self.assertEqual(login["data"]["userId"], registered["userId"])
        profile = self.client.post("/api/getUserInfo", json={"userId": registered["userId"]}).json()
        self.assertIsNone(profile["userInfo"]["userContact"])

    def test_report_owner_can_associate_only_a_real_patient_id(self):
        report_id = self.submit(texts=["示例"], patient_name="示例患者")["taskId"]
        body = {"reportId": report_id, "patientId": "audit-patient"}
        pending = self.client.post("/api/getDiagnosisReports", json={"query": "示例患者", "state": "pending"}).json()
        self.assertEqual(pending["total"], 1)
        self.assertEqual(pending["data"][0]["report_id"], report_id)
        self.assertEqual(self.client.post("/api/associateDiagnosisReport", json=body).status_code, 404)
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute(
                "INSERT INTO users (user_id, user_name, password, role, user_type) VALUES (?, ?, ?, 'patient', 'patient')",
                ("audit-patient", "示例患者", self.backend.hash_password("PatientQA-4729")),
            )
        self.assertEqual(self.client.post("/api/searchKnownPatients", json={"query": "示例"}).json()["data"], [])
        linked = self.client.post("/api/associateDiagnosisReport", json=body)
        self.assertEqual(linked.json()["code"], 0)
        snapshot = self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": report_id}).json()["data"]
        self.assertEqual(snapshot["report_data"]["symptoms_text"], "示例")
        self.assertEqual(snapshot["linked_record"]["medrec_id"], linked.json()["medrecId"])
        linked_history = self.client.post("/api/getDiagnosisReports", json={"state": "linked"}).json()
        self.assertEqual(linked_history["data"][0]["state"], "linked")
        self.assertEqual(self.client.post("/api/searchKnownPatients", json={"query": "示例"}).json()["data"],
                         [{"patient_id": "audit-patient", "patient_name": "示例患者"}])
        self.assertEqual(self.client.post("/api/associateDiagnosisReport", json=body).json()["medrecId"], linked.json()["medrecId"])
        self.assertEqual(self.counts(), (1, 1))
        edited = self.client.post("/api/updateMedicalRecord", json={
            "medrecId": linked.json()["medrecId"], "medrecAbstract": "已复核的演示病历",
        })
        self.assertEqual(edited.json()["code"], 0)
        another = {"userName": "AnotherViewer", "userPassword": "ExampleQA-4729", "consentAccepted": True}
        self.assertEqual(self.client.post("/api/register", json=another).json()["code"], 0)
        other_token = self.client.post("/api/loginVerification", json={
            "userLoginKey": another["userName"], "userPassword": another["userPassword"],
        }).json()["data"]["accessToken"]
        other_headers = {"Authorization": "Bearer " + other_token}
        self.assertEqual(self.client.post("/api/searchKnownPatients", headers=other_headers, json={"query": "示例"}).json()["data"], [])
        self.assertEqual(self.client.post("/api/getDiagnosisReports", headers=other_headers, json={}).json()["total"], 0)
        self.assertEqual(self.client.post("/api/getDiagnosisReportEvidence", headers=other_headers, json=body).status_code, 404)
        self.assertEqual(self.client.post("/api/updateMedicalRecord", headers=other_headers, json={
            "medrecId": linked.json()["medrecId"], "medrecAbstract": "未授权的修改",
        }).status_code, 404)

    def test_empty_input_and_invalid_images_create_no_report(self):
        self.assertEqual(self.submit(texts=["  "])["code"], 1)
        for image in (
            "a!a",
            base64.b64encode(b"not an image").decode("ascii"),
            base64.b64encode(b"\x89PNG\r\n\x1a\ninvalid").decode("ascii"),
        ):
            result = self.submit(imageBase64=image)
            self.assertEqual(result.get("image_status"), "invalid", result)
        self.workflow.execute_workflow.assert_not_called()
        self.assertEqual(self.counts(), (0, 0))
        self.assertEqual(list(self.image_root.iterdir()), [])

    def test_image_failure_cleans_up_and_does_not_save_report(self):
        def fail_after_reading(path, _):
            self.assertTrue(Path(path).is_file())
            raise RuntimeError("simulated model failure")

        self.workflow.execute_workflow.side_effect = fail_after_reading
        result = self.submit(imageBase64=self.encoded_image)
        self.assertEqual(result["code"], 1)
        self.assertEqual(result["image_status"], "failed")
        self.assertEqual(self.counts(), (0, 0))
        self.assertEqual(list(self.image_root.iterdir()), [])

    def test_real_zero_score_is_retained_and_yolo_unavailable_is_explicit(self):
        self.workflow.execute_workflow.return_value = {
            "rule_based_nlp_layer": {},
            "llm_agent_consensus_layer": {},
            "image_ai_layer": {"resnet18_pneumonia_probability": "0%"},
            "yolo_layer": {"status": "unavailable", "boxes_count": 0},
        }
        result = self.submit(imageBase64=self.encoded_image)
        self.assertEqual(result["code"], 0)
        data = result["data"]
        self.assertEqual(data["resnet_score"], "0%")
        self.assertIs(data["pneumonia_detected"], False)
        self.assertEqual(data["image_status"], "analyzed")
        self.assertEqual(data["yolo_status"], "unavailable")
        self.assertIn("未提供结果", data["report_data"]["lesion_location"])
        report = data["report_data"]
        self.assertEqual(report["image_info"]["width"], 192)
        self.assertTrue(report["image_preview"].startswith("data:image/jpeg;base64,"))
        self.assertIn("0%", report["final_diagnosis"])
        reopened = self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": result["taskId"]}).json()["data"]["report_data"]
        self.assertEqual(reopened["image_info"], report["image_info"])
        self.assertEqual(reopened["image_preview"], report["image_preview"])
        self.assertEqual(list(self.image_root.iterdir()), [])

    def test_status_endpoint_does_not_return_example_scores(self):
        response = self.client.post("/api/multimodalDiagnosisGetStatus", json={"taskId": "unknown"})
        self.assertIsNone(response.json()["taskResult"])
        self.assertNotEqual(response.json()["code"], 0)

    def test_local_evidence_keeps_negation_and_sends_only_selected_fields(self):
        label = "仅本地保存的示例，否认发热，但咳嗽"
        with patch.object(self.backend.llm_brain, "review_evidence") as review:
            result = self.submit(texts=[label], patient_name="仅本地保存的人名")
            review.assert_not_called()
            evidence = result["data"]["evidence"]
            fever = next(item for item in evidence if item["title"] == "发热")
            self.assertEqual(fever["value"], "疑似否认")
            self.assertEqual(label[slice(*fever["span"])], "发热")
            self.assertTrue(any(item["title"] == "咳嗽" and item["value"] == "主诉中提到" for item in evidence))
            self.assertEqual(self.client.post("/api/reviewDiagnosisReport", json={
                "reportId": result["taskId"], "mode": "deep",
            }).status_code, 422)
            review.return_value = {"status": "completed", "results": [], "elapsed_ms": 5, "calls": 3}
            body = {"reportId": result["taskId"], "mode": "deep", "consentAccepted": True}
            first = self.client.post("/api/reviewDiagnosisReport", json=body).json()["data"]
            second = self.client.post("/api/reviewDiagnosisReport", json=body).json()["data"]
            self.assertFalse(first["cached"])
            self.assertTrue(second["cached"])
            review.assert_called_once()
            sent = review.call_args.args[0]
            self.assertNotIn("仅本地保存", str(sent))
            self.assertTrue(all("span" not in item for item in sent))
            saved = self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": result["taskId"]}).json()["data"]
            self.assertEqual(saved["evidence"], evidence)
            self.assertTrue(saved["review"]["cached"])

    def test_cloud_modes_bound_call_counts_and_mark_partial_failure(self):
        evidence = [{"id": "I1", "kind": "image"}, {"id": "T1", "kind": "text"}]
        agent = MedicalAgentBrain(api_key="test-only")
        def response(instruction, _payload, **_options):
            import json
            citation = "T1" if "区分主诉" in instruction else "I1"
            return json.dumps({"summary": "示例", "limitation": "需复核", "evidence_ids": [citation]})
        with patch.object(agent, "_call_llm", side_effect=response) as call:
            self.assertEqual(agent.review_evidence(evidence, "quick")["calls"], 1)
            self.assertEqual(call.call_count, 1)
        with patch.object(agent, "_call_llm", side_effect=response) as call:
            deep = agent.review_evidence(evidence, "deep")
            self.assertEqual(deep["status"], "completed")
            self.assertEqual(call.call_count, 3)
            self.assertEqual(len(deep["results"]), 3)
        with patch.object(agent, "_call_llm", side_effect=lambda prompt, message, **options:
                          "" if "区分主诉" in prompt else response(prompt, message, **options)) as call:
            partial = agent.review_evidence(evidence, "deep")
            self.assertEqual(partial["status"], "partial")
            self.assertEqual(partial["results"][-1]["status"], "skipped")
            self.assertEqual(call.call_count, 2)

    def test_review_job_stream_resumes_and_reuses_the_completed_result(self):
        report_id = self.submit(texts=["否认发热，伴咳嗽"])["taskId"]
        result = {"status": "completed", "results": [], "elapsed_ms": 10, "calls": 3}
        body = {"reportId": report_id, "mode": "deep", "consentAccepted": True}
        with patch.object(self.backend.llm_brain, "review_evidence", return_value=result) as mock_review:
            self.assertEqual(self.client.get(f"/api/diagnosisReviewJobs/{report_id}/deep/events").status_code, 404)
            queued = self.client.post("/api/diagnosisReviewJobs", json=body)
            self.assertEqual(queued.status_code, 202)
            self.assertEqual(queued.json()["data"]["stage"], "specialists")
            stream = self.client.get(f"/api/diagnosisReviewJobs/{report_id}/deep/events")
            self.assertIn("text/event-stream", stream.headers["content-type"])
            events = [json.loads(line[5:]) for line in stream.text.splitlines() if line.startswith("data:")]
            self.assertEqual(events[-1]["result"], {**result, "cached": False})
            cached = self.client.post("/api/diagnosisReviewJobs", json=body).json()["data"]
            self.assertEqual(cached["result"], {**result, "cached": True})
            mock_review.assert_called_once()

    def test_history_can_paginate_and_read_an_archived_report(self):
        report_id = self.submit(texts=["示例"], patient_name="示例患者")["taskId"]
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("UPDATE diagnosis_reports SET analysis_details = NULL, draft_content = NULL WHERE report_id = ?",
                         (report_id,))
        self.submit(texts=["第二条示例"], patient_name="示例患者")
        first = self.client.post("/api/getDiagnosisReports", json={"query": "示例患者", "page": 1, "limit": 1}).json()
        second = self.client.post("/api/getDiagnosisReports", json={"query": "示例患者", "page": 2, "limit": 1}).json()
        self.assertEqual(first["total"], 2)
        self.assertNotEqual(first["data"][0]["report_id"], second["data"][0]["report_id"])
        snapshot = self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": report_id}).json()["data"]
        self.assertEqual(snapshot["evidence"], [])
        self.assertFalse(snapshot["can_associate"])
        self.assertEqual(snapshot["report_data"]["symptoms_text"], "示例")

    def test_heatmap_reuses_boxes_without_running_detector_again(self):
        detector = PneumoniaDetector.__new__(PneumoniaDetector)
        detector.is_ready = True
        detector.model = Mock(return_value=[])
        path = Path(self.image_root.parent) / "synthetic.png"
        path.write_bytes(base64.b64decode(self.encoded_image.split(",", 1)[1]))
        result = detector.detect_and_draw(str(path))
        detector.generate_heatmap_from_boxes(str(path), result["boxes"])
        detector.model.assert_called_once()

    def test_text_only_cloud_retry_does_not_claim_an_image_was_analyzed(self):
        agent = MedicalAgentBrain(api_key="test-only")
        with patch.object(agent, "_call_llm", side_effect=["mock symptom analysis", "[]"]) as cloud:
            self.assertEqual(agent.run_joint_consultation(None, "示例"), {})
        self.assertEqual(cloud.call_count, 2)
        self.assertIn("未上传胸片", cloud.call_args.args[1])
