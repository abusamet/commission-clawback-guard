# Automation workflow — monthly commission run

1. Export the booking sheet to CSV with the columns in `examples/bookings.csv`.
2. Run the audit in strict mode so clawbacks fail the job loudly:

   ```bash
   python -m commission_clawback_guard bookings.csv --strict --format json > audit.json
   ```

3. Send each payee their settlement line (PAY / RECOVER / SETTLED) from the
   `payees` array; attach the CSV report for line-by-line questions.
4. Hold every EARLY_RELEASE and CANCELLED_CLAWBACK_DUE row for a human
   decision against the written agreement before money moves.
5. Archive `audit.json` with the month's vouchers so next month's run can be
   diffed against it.
