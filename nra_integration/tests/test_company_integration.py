import frappe
from frappe.tests.utils import FrappeTestCase
from unittest.mock import patch
from nra_integration.integration.company_integration import manual_sync_company_to_digitax


class TestCompanyIntegration(FrappeTestCase):
    def setUp(self):
        self.set_settings(enabled=1, api_key="test_key")
        self.company = frappe.get_all("Company", pluck="name", limit=1)[0]
        frappe.db.set_value("Company", self.company, {
            "digitax_company_id": None,
            "digitax_sync_status": "Pending",
        }, update_modified=False)

    def set_settings(self, enabled, api_key):
        doc = frappe.get_single("NRA Settings")
        doc.enable_digitax_integration = enabled
        doc.api_key = api_key
        doc.save()

    @patch('requests.get')
    def test_sync_success(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {"id": "branch_X", "taxpayer_name": "Test"}

        result = manual_sync_company_to_digitax(self.company)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["digitax_id"], "branch_X")
        self.assertEqual(frappe.db.get_value("Company", self.company, "digitax_company_id"), "branch_X")
        self.assertEqual(frappe.db.get_value("Company", self.company, "digitax_sync_status"), "Success")

    @patch('requests.get')
    def test_sync_http_error(self, mock_get):
        mock_get.return_value.status_code = 401
        mock_get.return_value.text = '{"message": "Unauthorized"}'

        result = manual_sync_company_to_digitax(self.company)

        self.assertEqual(result["status"], "failed")
        self.assertIn("401", result["message"])
        self.assertEqual(frappe.db.get_value("Company", self.company, "digitax_sync_status"), "Failed")

    @patch('requests.get')
    def test_sync_disabled(self, mock_get):
        self.set_settings(enabled=0, api_key="test_key")

        result = manual_sync_company_to_digitax(self.company)

        self.assertEqual(result["status"], "failed")
        self.assertIn("disabled", result["message"])
        mock_get.assert_not_called()

    @patch('requests.get')
    def test_sync_no_api_key(self, mock_get):
        self.set_settings(enabled=1, api_key="")

        result = manual_sync_company_to_digitax(self.company)

        self.assertEqual(result["status"], "failed")
        self.assertIn("API key", result["message"])
        mock_get.assert_not_called()
