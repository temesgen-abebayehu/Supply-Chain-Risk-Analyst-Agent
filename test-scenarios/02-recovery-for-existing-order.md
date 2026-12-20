# Scenario 02: Recovery for an existing order

Purpose: verify that the Agent evaluates the existing order first and plans only the timing shortfall.

Use the setup from Scenario 01 and change the order to:

- Product: Commercial Water Pump 5HP
- Supplier: Ningbo Pump Systems
- Quantity ordered: 5,000 units
- Stock on hand: 600 units
- Average daily sales: 80 units
- Shipping mode: Sea

## Expected result

- Stock cover: 7.5 days
- Sea transit: 30 days
- Supply gap: 22.5 days
- The existing 5,000-unit order is evaluated first.
- The recovery plan contains only the timing recovery quantity.
- The plan is approximately 1,640 air units for the eight-week example.
- The UI says `Recovery plan for the current order`.
- The plan remains pending until approval.

