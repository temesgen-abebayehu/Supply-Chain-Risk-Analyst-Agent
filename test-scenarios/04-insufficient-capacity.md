# Scenario 04: Supplier capacity is insufficient

Purpose: verify that the Agent reports a shortage when supplier capacity cannot cover demand.

## Setup

- Importer country: Ethiopia
- Receiving facility: Modjo Dry Port
- Base currency: ETB
- Supplier: Limited Capacity Pump Supplier
- Supplier country: China
- Origin facility: Shanghai
- Product: Commercial Water Pump 5HP
- Price: 120 USD per unit
- Sea transport: 15 USD per unit
- Air transport: 55 USD per unit
- Sea transit: 30 days
- Air transit: 7 days
- Weekly capacity: 100 units
- Minimum order: 100 units
- Quantity ordered: 500 units
- Stock on hand: 200 units
- Average daily sales: 300 units
- Shipping mode: Sea

## Expected result

- Stock cover: approximately 0.7 days
- Demand is greater than supplier capacity.
- The plan shows a shortage or infeasible result.
- The Agent does not claim that the shortage is covered.
- The next business decision is another supplier or a real capacity increase.

