# Scenario 07: Currency exposure

Purpose: verify that the supplier quote currency is compared with the importer's base currency.

## Setup

- Importer country: Ethiopia
- Receiving facility: Modjo Dry Port
- Base currency: ETB
- Supplier: Ningbo Pump Systems
- Supplier country: China
- Origin facility: Shanghai
- Product: Commercial Water Pump 5HP
- Quote currency: USD
- Price: 120 USD per unit
- Quantity ordered: 5,000 units
- Stock on hand: 600 units
- Average daily sales: 80 units
- Shipping mode: Sea

## Expected result

- The Agent requests the USD-to-ETB rate from the provider or valid cache.
- The order stores the observed rate, source, and observation date.
- The UI clearly shows USD as the supplier quote currency and ETB as the importer currency.
- A valid cached rate is used if the live provider is unavailable.
- No currency value is invented when neither live nor cached data exists.

