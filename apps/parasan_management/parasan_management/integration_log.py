import frappe
from frappe.integrations.utils import create_request_log


def log_api_request(service, url, params, *, response=None, result=None, error=None, sent=True):
	"""Record an external API lookup without storing credentials or unrelated headers."""
	output = {"http_status": response.status_code if response is not None else None, "result": result}
	try:
		return create_request_log(
			{"method": "GET", "params": params, "sent": sent},
			service_name=service,
			url=url,
			request_description="External API lookup" if sent else "PIN validation (request not sent)",
			status="Failed" if error else "Completed",
			output=output,
			error=error,
		)
	except Exception:
		# A logging failure must not prevent staff from entering service address details.
		frappe.log_error(title=f"{service} request logging failed")
