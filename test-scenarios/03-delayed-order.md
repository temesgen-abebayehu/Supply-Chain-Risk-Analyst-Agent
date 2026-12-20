# Scenario 03: Delayed existing order

Purpose: verify that a disruption increases risk without silently changing the existing order.

Use Scenario 02 and add this controlled signal:

- Type: News
- Source: Test fixture
- Detail: Supplier route delay for controlled testing
- Delay: 14 days
- Stale: false

## Expected result

- Delayed transit: 44 days
- Stock cover: 7.5 days
- The supply gap is larger than in Scenario 02.
- The delay appears as evidence in the Agent.
- The recovery plan prioritizes a faster allocation.
- The existing order is not silently changed.
- The response is identified as a modeled plan, not a confirmed carrier update.

