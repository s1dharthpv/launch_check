app_name = "launch_check"
app_title = "Launch Check"
app_publisher = "Sidharth PV"
app_description = "Read-only go-live readiness checks for ERPNext: opening balances, company setup, stock, masters and drafts"
app_email = "sidharth.thamban@gmail.com"
app_license = "mit"

required_apps = ["erpnext"]

before_tests = "launch_check.tests.setup.before_tests"
