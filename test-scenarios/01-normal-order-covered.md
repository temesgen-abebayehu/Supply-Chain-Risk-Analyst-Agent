# Scenario 01: Normal order is covered

Purpose: verify that the Agent does not create a recovery plan when stock covers supplier transit time.

## Setup

- Importer country: Ethiopia
- Receiving facility: Modjo Dry Port
- Base currency: ETB
- Supplier: Ningbo Pump Systems
- Supplier country: China
- Origin facility: Shanghai
- Product: Commercial Water Pump 5HP
- Price: 120 USD per unit
- Sea transport: 15 USD per unit
- Air transport: 55 USD per unit
- Sea transit: 30 days
- Air transit: 7 days
- Weekly capacity: 1,500 units
- Minimum order: 100 units
- Quantity ordered: 5,000 units
- Stock on hand: 3,000 units
- Average daily sales: 80 units
- Shipping mode: Sea

## Expected result

- Stock cover: 37.5 days
- Supplier transit: 30 days
- Supply gap: 0 days
- Agent status: Monitoring
- No recovery plan is required.

