# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Frappe app (installed on ERPNext, frappe/erpnext v15 on this bench) that syncs ERPNext records to the Nigerian e-invoicing provider Digitax (`https://api.digitax.tech/ng/v1`, docs at https://ng.docs.digitax.tech). The app's name says "NRA", but all the API code and field names say "digitax".

## Commands

Run `bench` commands from the bench root (`../..` relative to this repo).

```bash
# Tests. The site needs allow_tests enabled: bench --site <site> set-config allow_tests true
bench --site <site> run-tests --app nra_integration
bench --site <site> run-tests --module nra_integration.tests.test_item_integration
bench --site <site> run-tests --module nra_integration.tests.test_item_integration --test test_sync_item_to_digitax_success

# Apply patches and re-create custom fields (after_migrate hook)
bench --site <site> migrate

# Regenerate fixtures after changing HSN Code, State, Local Government List, or Invoice Type records
bench --site <site> export-fixtures --app nra_integration

# Lint and format (ruff, eslint, prettier), from this repo
pre-commit run --all-files
```

CI runs server tests on pushes to `develop` and on PRs. PRs also run pre-commit, Frappe Semgrep rules, and pip-audit.

## Architecture

The sync code has three layers, one file per ERPNext doctype in each:

- `customizations/*_custom.py` adds custom fields to standard doctypes (Item, Company, Address, Customer, Sales Invoice). Each file has `create_custom_fields` and `delete_custom_fields`, wired into `after_install`, `after_migrate`, and `after_uninstall` in `hooks.py`.
- `integration/*_integration.py` holds the Digitax API calls and the whitelisted methods.
- `public/js/*_custom.js` adds form buttons that call those whitelisted methods. `sales_invoice_list.js` adds the bulk upload button.

`features/item_hsn_search.py` is the HSN Code link-field search used by the Item form.

There are two Frappe modules. `nra_integration` holds `NRA Settings` (a Single with the enable flag and API key) and `HSN Code`. `digi_tax` holds the log doctypes and the reference data (`State`, `Local Government List`, `Invoice Type`), most of which ships as fixtures.

### When each record syncs

| Record | Automatic trigger | Manual entry point | Digitax endpoint |
| --- | --- | --- | --- |
| Item | `on_update` | `manual_sync_item_to_digitax` | `POST /items` |
| Company | `on_update` | `manual_sync_company_to_digitax` | `GET /info` (pull only) |
| Customer | none | `integrate_customer_to_digitax` (create), `get_customer_digitax_id` (match by TIN, then name) | `POST` or `GET /parties` |
| Sales Invoice | `on_submit` | `manual_sync_invoice_to_digitax`, `bulk_sync_invoices_to_digitax` | `POST /invoices` |
| Credit note (`is_return` invoice) | through the Sales Invoice paths | same | `POST /credit-notes` |

### Dependency order

An invoice needs IDs from earlier syncs: `digitax_item_id` on every item, and `digitax_customer_id` on the customer when the invoice kind is B2B. A credit note needs `digitax_invoice_id` on the original invoice, and Digitax must have signed that invoice (`signed_at` is set). `credit_note_integration.get_digitax_invoice` checks this by paging through `GET /invoices`, because that endpoint has no filter by ID.

### QR codes

The QR data is often not ready in the `POST /invoices` response. `customizations/sales_invoice_qr.py` retries `GET /invoices/{id}` and stores `qr_code_data` in `nra_qr_code`. `generate_digitax_qr` then renders a PNG to `public/files` and stores the URL in `digitax_qr`. Credit notes do not attach a QR during sync.

## Conventions and pitfalls

- **Custom field changes:** only `sales_invoice_custom.py` updates fields that already exist. The other `*_custom.py` files create missing fields and skip the rest, so a changed definition there needs a patch in `patches/` and a line in `patches.txt`. Add new fields to `delete_custom_fields` as well.
- **Sync results:** methods return `{"status": "success" | "failed", ...}` for the JS callers, and `doc_events` ignore that return value. A failed API call during `on_submit` therefore does not block submission; it only sets `digitax_sync_status` to `Failed`. A `frappe.throw` in the sync path (missing item ID, customer ID, or tax) does block submission.
- **Logging:** Item syncs write to `Digi Tax Item Log List`. Customer, invoice, and credit note syncs write to `Digi Tax Error Log List`, including successes. Failed calls need their log entry committed explicitly, which is why the integration code calls `frappe.db.commit()`.
- **Duplicates:** `sync_item_to_digitax` returns early when `digitax_item_id` is set, because `on_update` fires on every save. The invoice sync has no server-side guard, so calling it again posts the invoice again.
- **Tax and price logic:** the per-item tax rate and tax-inclusive unit price calculation is duplicated in `sales_invoice_integration.py` and `credit_note_integration.py`. Change both.
- **Item tax categories:** `ITEM_TAX_TEMPLATE_TO_DIGITAX_CATEGORY` in `item_integration.py` maps template titles to Digitax codes. Titles that are not in the map fall back to `STANDARD_VAT`.
- **Imports:** `credit_note_integration` imports `sales_invoice_integration` at module level, so `sales_invoice_integration` must import it inside functions to avoid a circular import.
- **Dependencies:** the code imports `requests`, `qrcode`, and `pycountry`, but `pyproject.toml` does not declare them. `requests` and `pycountry` come from Frappe and ERPNext. Frappe and ERPNext do not declare `qrcode` directly (Frappe's `PyQRCode` is a different package).
- **Tests:** mock the API with `@patch('requests.post')` or `@patch('requests.get')`. The modules call `requests.post(...)` through the module, so this patch target works. Inserting an Item fires `on_update`, so the sync runs during `insert()` when the integration is enabled.
- **Formatting:** `.editorconfig` specifies tabs, but the existing Python and JS use 4 spaces. Match the file you are editing.
