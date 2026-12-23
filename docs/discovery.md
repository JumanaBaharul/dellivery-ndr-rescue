# Dellivery NDR Rescue | Pilot discovery

## What happens today

A failed first attempt creates a non-delivery report (NDR). Forty desk agents in Gurugram work a spreadsheet and phone customers. They reach about 35%, sometimes after the courier has already marked the shipment for return to origin (RTO). About 18% of COD orders fail on attempt one. Each return costs the merchant ₹150–200 in freight. The brief quotes a separate 31% pilot RTO baseline. Confirm its denominator and maturity window with Ritu before comparing rates.

Customers need a short conversation in their language. Fatima's team needs an exception queue, reliable changes and a way to interrupt automation. Couriers need one accurate instruction per confirmed change. Ritu and brand owners need evidence that deliveries improve within a ₹10 recovery budget. Karan's team needs traffic capped at 30 calls per minute per key.

## What to ship first

The supplied 2,000 NDRs include 757 unreachable customers, 462 address issues, 270 later delivery requests, 266 refusals and 245 cash issues. Scheduling covers over half the feed. Start there and add corrected address, prepaid and confirmed return. Language preference is absent on 613 records. Default to English and follow the customer's script and phrasing.

Poll the open feed, deduplicate by tenant and NDR, and open a web conversation. Ask for a serviceable PIN, house and landmark for corrections. Keep the original city. Dates are IST today to +3 days excluding Sundays. Require explicit confirmation before an operational change. Hand ambiguous cases to a person on request. After 30 minutes without a first reply send one reminder, then assign the desk after another 30. STOP overrides automation and desk messages. Abuse ends the conversation.

The five-day scope excludes real WhatsApp distribution, voice, refunds, discount authority, taking payment details and changing courier capacity. TMS issues payment links. Customer chat links require secure distribution in a real rollout. Polling tolerates missed webhooks. Budget headroom for writes and watch ingestion lag.

## How to judge the pilot

In week one, randomize eligible customers within brand and failure reason to chat or the existing call workflow. Preserve customer assignment across shipments. Review all write failures, refusals and corrections daily, plus a sample of successful cases in each language. Compare mature cohorts at four weeks.

| Measure | Definition and target |
|---|---|
| Outreach | First outbound within 30 minutes of failed attempt for all eligible NDRs. Track replies separately from sends. |
| RTO | Final returns / eligible shipments in the same mature cohort. Validate the 31% baseline and aim below 24%. |
| Reattempt success | Delivered on the next run / completed reattempts, above 70%. Report pending runs separately. |
| Resolution | Median first contact to accepted action under two hours. Include returns and disclose open backlog. |
| Cost | Channel, model and desk spend / verified recovered deliveries, under ₹10. Compare incremental savings with control. |
| Guardrails | Zero duplicate bookings, post-opt-out outreach, unauthorized promises or raw PII in logs. |

The console reports intermediate TMS acceptance. Delivery and causality require downstream courier outcomes and a control group.

## Incident response

If a customer reports the wrong date, take over, check the confirmation and shipment timeline, and contact dispatch before another write. The sandbox exposes no cancellation endpoint. Tell the customer what is known and ask dispatch to verify any correction. Pause the affected flow if systemic. Reconcile by action key, document impact and add the exact language pattern to regression tests. Review opt-outs, ambiguous confirmations, unsupported PINs and human queue age daily.