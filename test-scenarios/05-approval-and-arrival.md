# Scenario 05: Approval, email, calendar, and arrival

Purpose: verify the complete action workflow and ensure side effects happen only after approval.

Use Scenario 02 with a supplier email address you control.

## Test sequence

1. Open the order in Agent.
2. Prepare the recovery plan.
3. Confirm the preview shows the supplier recipient and importer copy.
4. Confirm the plan is pending.
5. Click `Discard`.
6. Verify that no supplier email or calendar event was created.
7. Prepare the recovery plan again.
8. Click `Approve and send`.
9. Verify the plan changes to approved/sent and the timeline records approval.
10. Verify the email uses the approved recovery-plan lines.
11. Verify the calendar follow-up is created after approval.
12. When the expected date arrives, record `Arrived`, `Late`, or `Not arrived`.

## Expected result

- Discard creates no external side effect.
- Approval sends the modeled recovery/amendment request to Ningbo Pump Systems.
- The importer receives a copy.
- The follow-up is visible in the approval result.
- Arrival status is recorded in the order history.

