# Launch Check

Go-live readiness checks for ERPNext on Frappe v16. It reads your data and changes nothing.

Before you start posting real transactions, **Launch Readiness** shows in one place what is still wrong with the opening setup: opening balances that do not net to zero, company defaults that are missing, stock without a valuation, duplicate customers and suppliers, and test documents left in draft.

![Launch Readiness on a demo company with go-live problems: 3 checks passed, 5 warnings, 2 blockers](screenshots/01-launch-readiness-problems.png)

After the blockers are fixed, then everything:

![Launch Readiness after the two blockers are fixed: 5 passed, 5 warnings, 0 blockers](screenshots/02-blockers-fixed.png)
![Launch Readiness with every check passing](screenshots/03-all-clear.png)

## Launch Readiness

Pick a company and a go-live date. Each check shows **Pass**, **Warning** or **Blocker**, a count, an amount where it applies, and a short hint on what to do.

- **Blocker:** ERPNext cannot post correctly until this is fixed.
- **Warning:** usually a mistake, but you may have a reason. Check it.

**Opening balances**
- A fiscal year covers the go-live date and includes the company (Blocker)
- General Ledger debits equal credits up to the go-live date (Blocker)
- The Temporary Opening account nets to zero, so every opening balance has been entered (Blocker)

**Company setup**
- Default receivable, payable, income and expense accounts, the cost center, and the round-off account and cost center are set. With perpetual inventory, the stock adjustment and inventory accounts too (Blocker)

**Stock**
- Stock on hand has a valuation rate, so its value is not zero (Warning)
- No negative stock balances (Warning)

**Masters**
- No two active customers share a tax ID, and no two active suppliers do (Warning)
- Items whose purchase or sales UOM differs from the stock UOM have a conversion factor (Warning)

**Documents**
- No draft transactions are left, listed by document type (Warning)

## Who can use it

Users with the System Manager, Accounts Manager or Stock Manager role.

## Requirements

- Frappe v16 and ERPNext v16

## Installation

```bash
bench get-app https://github.com/s1dharthpv/launch_check --branch develop
bench --site your-site install-app launch_check
```

Then open the report "Launch Readiness" from the search bar.

## Limitations

- Tested on a small demo company with the standard Indian chart of accounts. Try it on a copy of your data first.
- The checks are general rules. Some will not apply to your business, for example a company that sells services only has no stock. A check that does not apply passes or shows zero.
- Duplicate detection compares tax IDs exactly. It does not match similar names or phone numbers.
- The UOM check looks only at the item's own conversion table.
- Country compliance is not checked: GST numbers, HSN codes, e-invoicing and similar.
- Customers and suppliers are not tied to a company in ERPNext, so the duplicate check covers all of them.
- Reports do not apply per-user company permissions. Control access with roles.
- It does not fix anything and gives no accounting or audit advice. The decision stays with you and your implementer.

## Support

See [SUPPORT.md](SUPPORT.md). Privacy details are in [PRIVACY.md](PRIVACY.md).

## Contributing

This app uses `pre-commit` for formatting and linting.

```bash
cd apps/launch_check
pre-commit install
```

Tests run with `bench --site your-site run-tests --app launch_check` on a site with `allow_tests` enabled.

## License

MIT
