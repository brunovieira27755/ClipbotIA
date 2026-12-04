from unittest import TestCase
from unittest.mock import patch

from tools import smoke_preview


class PreviewSmokeTests(TestCase):
    def probe(self, path, sales=False, readiness=200):
        if path == "/api/health":
            return 200, {"status": "ok"}
        if path == "/api/config":
            return 200, {"sales_enabled": sales}
        if path.startswith("/auth/"):
            return 200, {}
        if path == "/api/health/editor":
            return readiness, {"worker_online": readiness == 200}
        return 401, {}

    def test_old_preview_can_pass_without_claiming_editor_ready(self):
        with patch.object(smoke_preview, "read", side_effect=lambda _, p: self.probe(p, readiness=404)):
            self.assertTrue(all(dict(smoke_preview.run(smoke_preview.ORIGINS[0])).values()))
            report = dict(smoke_preview.run(smoke_preview.ORIGINS[0], require_worker=True))
        self.assertFalse(report["editor_pronto"])

    def test_sales_cannot_be_enabled_for_preview(self):
        with patch.object(smoke_preview, "read", side_effect=lambda _, p: self.probe(p, sales=True)):
            report = dict(smoke_preview.run(smoke_preview.ORIGINS[0]))
        self.assertFalse(report["vendas_desligadas"])

    def test_refuses_an_unrelated_origin_without_requests(self):
        with patch.object(smoke_preview, "read") as read:
            with self.assertRaises(ValueError):
                list(smoke_preview.run("https://example.org"))
            read.assert_not_called()
