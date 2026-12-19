# VELIA Company Starter

Product decision: $19.99 USD per month, up to five total seats including owner and observers, one company-only monthly AI allowance. No unlimited usage. Core task, calendar, chat and industry flows continue when the AI allowance is exhausted. Existing personal purchases, preexisting teams and USDT flows are untouched. Unused pilot allowance stays in the same company for the paid period and does not migrate or convert; this pilot has no activated subscribers.

## Implemented, payment disabled

- Owner/manager sees the offer and seat occupancy under Company → More → Company plan. Employees never see payment receipts or provider secrets and observers receive no billing projection.
- Server-only period and metering contracts write to the same Company database, under the company lock. Duplicate receipt cannot grant credits twice or across different companies. Company balance never falls back to personal balance. A capped active team cannot exceed five through concurrent invite acceptance.
- There is no HTTP route for purchasing, applying a receipt, manually adding credits, or charging Company operations. The existing Company basic work paths continue. In a future activated pilot, old personal-credit AI buttons must not silently use personal balance.

## Before enabling

1. Measure per-team usage, establish the monthly allowance and per-action cost. Wire paid actions to server-side reservation, successful settlement and failure release. A UI check is not an entitlement.
2. Create a distinct Creem *test-mode* recurring Company product at 1999 USD cents per month; bind checkout to company/owner/product/period server-side. Use signed webhooks and independently verify the invoice; see [Creem webhook docs](https://docs.creem.io/skills/creem-api/WEBHOOKS). Never reuse personal product identifiers or route these receipts to personal credits.
3. Verify real test-mode initial payment, renewal, cancellation, refunds, duplicates, two tenants, removal during use, and no fallback after exhaustion. Carry stable provider references across authority and Company storage with durable retry and reconciliation. Implement refund/chargeback handling and portal before production activation.
4. Enable live separately only after preflight; approved offer amount is not approval to invent credit volumes or perform a real purchase. Keep wallet secrets out of chat and repository.
