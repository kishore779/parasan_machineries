app_name = "parasan_management"
app_title = "Parasan app"
app_publisher = "kishore"
app_description = "Management for parasan"
app_email = "parasan@gmail.com"
app_license = "mit"


doctype_js = {"Quotation": "public/js/quotation.js"}

role_home_page = {"Director": "desk/parasan-home"}

after_request = ["parasan_management.parasan_app.events.stores_permissions.mask_store_response"]

doc_events = {
	"Stock Reconciliation": {"before_validate": "parasan_management.parasan_app.events.stores_permissions.restore_stock_count_valuation"},
	"Purchase Receipt": {"before_validate": "parasan_management.parasan_app.events.stores_permissions.restore_order_prices"},
	"Delivery Note": {"before_validate": "parasan_management.parasan_app.events.stores_permissions.restore_order_prices"},
	"Stock Entry": {"validate": "parasan_management.parasan_app.events.stock_entry.validate_production_access"},
	"Quotation": {
		"validate": "parasan_management.parasan_app.events.quotation.validate_discount",
		"before_submit": "parasan_management.parasan_app.events.quotation.validate_discount_approval",
		"before_print": "parasan_management.parasan_app.events.quotation.validate_quotation_print",
	},
	"Purchase Order": {
		"before_submit": "parasan_management.parasan_app.events.quotation.validate_purchase_order_approval",
		"before_print": "parasan_management.parasan_app.events.quotation.validate_purchase_order_print",
	},
	"Communication": {"before_insert": "parasan_management.parasan_app.events.quotation.validate_quotation_email"},
}
# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "parasan_management",
# 		"logo": "/assets/parasan_management/logo.png",
# 		"title": "Parasan app",
# 		"route": "/parasan_management",
# 		"has_permission": "parasan_management.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `parasan_management/dock/parasan_management/parasan_management.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/parasan_management/css/parasan_management.css"
# app_include_js = "/assets/parasan_management/js/parasan_management.js"

# include js, css files in header of web template
# web_include_css = "/assets/parasan_management/css/parasan_management.css"
# web_include_js = "/assets/parasan_management/js/parasan_management.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "parasan_management/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "parasan_management/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "parasan_management.utils.jinja_methods",
# 	"filters": "parasan_management.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "parasan_management.install.before_install"
# after_install = "parasan_management.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "parasan_management.uninstall.before_uninstall"
# after_uninstall = "parasan_management.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "parasan_management.utils.before_app_install"
# after_app_install = "parasan_management.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "parasan_management.utils.before_app_uninstall"
# after_app_uninstall = "parasan_management.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "parasan_management.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "parasan_management.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "parasan_management.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["parasan_management.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"parasan_management.tasks.all"
# 	],
# 	"daily": [
# 		"parasan_management.tasks.daily"
# 	],
# 	"hourly": [
# 		"parasan_management.tasks.hourly"
# 	],
# 	"weekly": [
# 		"parasan_management.tasks.weekly"
# 	],
# 	"monthly": [
# 		"parasan_management.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "parasan_management.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "parasan_management.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "parasan_management.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "parasan_management.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["parasan_management.utils.before_request"]
# after_request = ["parasan_management.utils.after_request"]

# Job Events
# ----------
# before_job = ["parasan_management.utils.before_job"]
# after_job = ["parasan_management.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"parasan_management.auth.validate"
# ]

# on_social_login = "parasan_management.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


fixtures = [
	{
		"dt": "Custom Field",
		"filters": [
			[
				"name",
				"in",
				[
					"Stock Entry-custom_machine_service_visit",
					"Sales Invoice-custom_machine_service_visit",
					"Company-custom_warranty_expense_account",
					"Company-custom_billable_service_cost_account",
					"Company-custom_service_visit_item",
					"Purchase Invoice-custom_rcm_receipt_date",
					"Purchase Invoice-custom_self_invoice_number",
					"Purchase Invoice-custom_self_invoice_date",
					"Purchase Invoice-custom_rcm_irn",
					"Serial No-custom_legacy_dispatch_date",
					"Quotation-custom_maximum_item_discount",
					"Quotation-custom_effective_discount_percentage",
					"Quotation-custom_director_approval_required",
				],
			]
		],
	},
	{"dt": "Role", "filters": [["name", "in", ["Director", "Maintenance User", "Maintenance Manager", "Service Visit Approver"]]]},
	{"dt": "Workflow State", "filters": [["name", "in", ["Planned", "Visited", "Closed", "Draft", "Pending Director Approval", "Approved"]]]},
	{"dt": "Workflow Action Master", "filters": [["name", "in", ["Mark Visited", "Close Visit", "Approve", "Send for Director Approval", "Reject"]]]},
	{"dt": "Workflow", "filters": [["name", "in", ["Machine Service Visit", "Purchase Order Workflow", "Quotation Discount Approval"]]]},
	{"dt": "Print Format", "filters": [["name", "=", "Parasan Tax Invoice"]]},
	{
		"dt": "Property Setter",
		"filters": [
			["doc_type", "in", ["Purchase Order", "Purchase Receipt"]],
			["field_name", "in", ["in_words", "base_in_words"]],
			["property", "=", "permlevel"],
		],
	},
	{
		"dt": "Number Card",
		"filters": [
			[
				"name",
				"in",
				[
					"November Net Sales",
					"Bank Book Balance",
					"Stock Value",
					"Money to Collect",
					"Money to Pay",
					"Low Stock",
					"Orders Pending Dispatch",
					"Service Visits This Month",
					"Total Sales",
				],
			]
		],
	},
	{"dt": "Custom HTML Block", "filters": [["name", "=", "Parasan Exchange Rate Status"]]},
]

jinja = {"methods": ["parasan_management.parasan_app.invoice_details.parasan_invoice_details"]}
