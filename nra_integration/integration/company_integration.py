import frappe
import requests
import json
# ignore

@frappe.whitelist()
def verify_api_key(api_key=None):
    """
    Verifies the Digitax API Key using the /info endpoint.
    """
    if not api_key:
        settings = frappe.get_single("NRA Settings")
        api_key = settings.get_password("api_key")

    if not api_key:
        frappe.throw("API Key is required for verification.")

    url = "https://api.digitax.tech/ng/v1/info"
    headers = {
        "accept": "application/json",
        "X-API-Key": api_key
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            return {
                "status": "success",
                "message": "API Key verified successfully.",
                "data": response.json()
            }
        else:
            return {
                "status": "failed",
                "message": f"Verification failed with status code {response.status_code}: {response.text}"
            }
    except Exception as e:
        return {
            "status": "failed",
            "message": f"An error occurred during verification: {str(e)}"
        }

@frappe.whitelist()
def manual_sync_company_to_digitax(company_name):
    """
    Whitelisted method to manually trigger sync for a company.
    Returns the sync result so the form can show the real failure reason.
    """
    if not frappe.db.exists("Company", company_name):
        frappe.throw(f"Company {company_name} not found")

    doc = frappe.get_doc("Company", company_name)
    result = sync_company_to_digitax(doc)

    if result["status"] == "failed":
        frappe.db.set_value("Company", doc.name, "digitax_sync_status", "Failed", update_modified=False)
        frappe.db.commit()

    return result

def sync_company_to_digitax(doc, method=None):
    """
    Core logic to sync Company to Digitax.
    Fetches account info (GET /info) and stores the Digitax branch ID on the Company.
    Returns {"status": "success" | "failed", ...}; doc_events ignore the return value.
    """
    settings = frappe.get_single("NRA Settings")
    if not settings.enable_digitax_integration:
        return {"status": "failed", "message": "Digitax integration is disabled in NRA Settings."}

    api_key = settings.get_password("api_key", raise_exception=False)
    if not api_key:
        return {"status": "failed", "message": "Digitax API key is not set in NRA Settings."}

    url = "https://api.digitax.tech/ng/v1/info"
    headers = {
        "accept": "application/json",
        "X-API-Key": api_key
    }

    try:
        response = requests.get(url, headers=headers, timeout=15)
    except Exception as e:
        frappe.db.set_value("Company", doc.name, "digitax_sync_status", "Failed", update_modified=False)
        frappe.log_error(frappe.get_traceback(), "Digitax Exception")
        frappe.db.commit()
        return {"status": "failed", "message": f"Error contacting Digitax: {e}"}

    if response.status_code != 200:
        frappe.db.set_value("Company", doc.name, "digitax_sync_status", "Failed", update_modified=False)
        frappe.log_error(f"Digitax Company Sync Failed: {response.text}", "Digitax Error")
        frappe.db.commit()
        return {
            "status": "failed",
            "message": f"Digitax returned {response.status_code}: {response.text[:500]}"
        }

    data = response.json()
    # GET /info returns a top-level Branch object; its "id" is the branch ID.
    company_id = data.get("company_id") or data.get("id")
    if not company_id:
        frappe.db.set_value("Company", doc.name, "digitax_sync_status", "Failed", update_modified=False)
        frappe.log_error(f"Digitax /info response had no id: {response.text}", "Digitax Error")
        frappe.db.commit()
        return {"status": "failed", "message": "Digitax /info response had no id."}

    update_data = {
        "digitax_company_id": company_id,
        "digitax_sync_status": "Success",
    }
    lob_id = data.get("line_of_business_id") or data.get("default_lob_id")
    if lob_id:
        update_data["digitax_line_of_business_id"] = lob_id

    frappe.db.set_value("Company", doc.name, update_data, update_modified=False)
    frappe.db.commit()
    return {"status": "success", "digitax_id": company_id}
