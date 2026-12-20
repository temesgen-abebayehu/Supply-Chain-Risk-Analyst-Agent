# Scenario 06: User data isolation

Purpose: verify that one account cannot access another account's supply-chain data.

## Test data

Create two accounts:

- User A: `test-importer-a@example.com`
- User B: `test-importer-b@example.com`

Use different supplier and product names for each account.

## Expected result

- User A sees only User A's setup, orders, risks, plans, and actions.
- User B sees only User B's setup, orders, risks, plans, and actions.
- User B cannot open User A's order by ID.
- Logging out removes access until the user logs in again.
- Records from another owner do not appear in either account.

