import hashlib
import hmac
import io
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image
import bot


class BotTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, {"DB_PATH": directory.name + "/test.sqlite",
                                      "META_APP_SECRET": "test-secret",
                                      "META_VERIFY_TOKEN": "verify-secret",
                                      "META_PHONE_NUMBER_ID": "123",
                                      "META_ACCESS_TOKEN": "test-access",
                                      "GEMINI_API_KEY": "test-key",
                                      "TEACHER_NUMBERS": "+233 501 234 567",
                                      "DAILY_AI_CALL_LIMIT": "10",
                                      "PER_TEACHER_DAILY_AI_CALL_LIMIT": "10"})
        env.start()
        self.addCleanup(env.stop)
        self.client = bot.app.test_client()
        bot.initialize()

    def inbound(self, id="id-1", body="Make a fractions quiz", kind="text",
                sender="233501234567", signed=True):
        event = {"object": "whatsapp_business_account", "entry": [{"changes": [{
            "field": "messages", "value": {"metadata": {"phone_number_id": "123"},
            "messages": [{"id": id, "from": sender, "timestamp": str(int(time.time())),
                          "type": kind, "text": {"body": body},
                          "image": {"id": "media-1", "caption": body}}]}}]}]}
        if kind == "image":
            del event["entry"][0]["changes"][0]["value"]["messages"][0]["text"]
        data = json.dumps(event).encode()
        signature = hmac.new(b"test-secret", data, hashlib.sha256).hexdigest()
        return self.client.post("/webhook", data=data, content_type="application/json",
                                headers={"X-Hub-Signature-256": "sha256=" + signature} if signed else {})

    def test_health_verification_and_invalid_signature(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        args = {"hub.mode": "subscribe", "hub.verify_token": "verify-secret", "hub.challenge": "42"}
        self.assertEqual(self.client.get("/webhook", query_string=args).data, b"42")
        args["hub.verify_token"] = "wrong"
        self.assertEqual(self.client.get("/webhook", query_string=args).status_code, 403)
        self.assertEqual(self.inbound(signed=False).status_code, 403)
        self.assertFalse(bot.tick())

    def test_deduplication_allowlist_and_reset(self):
        self.assertEqual(self.inbound().status_code, 200)
        self.assertEqual(self.inbound().status_code, 200)
        self.assertEqual(self.inbound(id="stranger", sender="2348012345678").status_code, 200)
        with patch("bot.ask", return_value=({"reply": "One plus one is two"}, {})) as model:
            with patch("bot.send") as send:
                self.assertTrue(bot.tick())
                self.assertFalse(bot.tick())
                model.assert_called_once()
                send.assert_called_once_with("233501234567", "One plus one is two", None)
                self.inbound(id="reset", body="/reset")
                self.assertTrue(bot.tick())
        with bot.database() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM history").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM jobs WHERE body != ''").fetchone()[0], 0)

    def test_followup_pdf_uses_history(self):
        self.inbound()
        with patch("bot.ask", return_value=({"reply": "Quiz: 1/2 + 1/4?"}, {})), patch("bot.send"):
            bot.tick()
        self.inbound(id="pdf", body="Send it as a PDF in French")

        def generate(history, question, image):
            self.assertIn("1/2 + 1/4", list(history)[0]["answer"])
            self.assertIn("French", question)
            return {"reply": "Voici le quiz.", "pdf_title": "Fractions",
                    "pdf_body": "Calculez la somme. Réponse: ¾."}, {"promptTokenCount": 31}

        with patch("bot.ask", side_effect=generate), patch("bot.send") as send:
            bot.tick()
            self.assertTrue(send.call_args.args[2].startswith(b"%PDF"))
        with bot.database() as conn:
            self.assertEqual(conn.execute("SELECT SUM(input_tokens) FROM usage").fetchone()[0], 31)

    def test_photo_pipeline_to_gemini(self):
        buffer = io.BytesIO()
        Image.new("RGB", (20, 20), "white").save(buffer, "PNG")
        upstream = [
            {"url": "https://lookaside.fbsbx.com/whatsapp_business/attachments/test"},
            buffer.getvalue(),
            {"candidates": [{"content": {"parts": [{"text": '{"reply":"Answer","pdf_title":"","pdf_body":""}'}]}}]},
            {"messages": [{"id": "sent"}]},
        ]
        self.inbound(kind="image", body="Explain this worksheet")
        with patch("bot.call", side_effect=[json.dumps(item).encode() if isinstance(item, dict)
                                          else item for item in upstream]) as call:
            bot.tick()
            gemini = call.call_args_list[2].args[2]
            parts = gemini["contents"][-1]["parts"]
            self.assertEqual(parts[0]["text"], "Explain this worksheet")
            self.assertEqual(parts[1]["inline_data"]["mime_type"], "image/jpeg")
            self.assertEqual(call.call_args_list[3].args[2]["text"]["body"], "Answer")
        with bot.database() as conn:
            self.assertEqual(conn.execute("SELECT media FROM jobs").fetchone()[0], "")

    def test_pdf_delivery_uploads_document(self):
        pdf = bot.make_pdf("Meda wo ase", "Réponse\nጥያቄ\nالإجابة")
        with patch("bot.meta", side_effect=[{"id": "document"}, {"messages": [{"id": "out"}]}]) as meta:
            bot.send("233501234567", "PDF attached", pdf)
        self.assertIn(b"application/pdf", meta.call_args_list[0].args[1])
        self.assertEqual(meta.call_args.args[1]["document"]["id"], "document")

    def test_cap_and_expired_history(self):
        with bot.database() as conn:
            conn.execute("INSERT INTO history(sender,created,question,answer) VALUES(?,?,?,?)",
                         ("233501234567", int(time.time()) - bot.HISTORY_SECONDS - 1, "old", "old"))
        self.inbound()
        with patch.dict(os.environ, {"DAILY_AI_CALL_LIMIT": "0"}):
            with patch("bot.ask") as model, patch("bot.send") as send:
                bot.tick()
                model.assert_not_called()
                self.assertIn("daily", send.call_args.args[1])
        with bot.database() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM history").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
