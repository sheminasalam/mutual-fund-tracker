Convert the attached CAMS/KFintech Consolidated Account Statement into the COMPACT Mutual Fund Tracker JSON format below.

The goal is to keep the JSON SMALL without losing the actual completed allotment data. Group recurring SIPs into compact sip_blocks, but store every real allotment as a compact row inside its block. The add-on must not have to guess or reconstruct completed SIP dates, NAVs or units.

IMPORTANT RULES:
1. Return the complete JSON only inside ONE fenced Markdown code block labeled `json`. Do not add explanations, commentary, or any text before or after the code block. The JSON inside the code block must be valid JSON only, with no Markdown or prose inside it. Use the code block's download/save control to make the JSON downloadable; do not rely on a separate file attachment.
2. Extract investor identity from the consolidated statement cover page. Put one or more investors in a top-level investors array. If the statement has one investor, use one object with ref="investor_1". If names/contact details differ and the statement clearly represents multiple investors, create separate investor objects.
3. Preserve full investor name, all email IDs visible on the statement, phone/mobile, PAN when shown, and postal address. Do not invent missing details.
4. One fund object per scheme per investor_ref. If the same scheme has multiple folios, consolidate them into one fund object for that investor and list all folios.
5. Preserve the statement's scheme name, ISIN, folios, closing unit balance, Total Cost Value, valuation date, NAV and market value.
6. COMPLETED SIPs MUST REMAIN COMPACT IN SIP_BLOCKS. Keep completed recurring SIP history compact by grouping allotments into history.sip_blocks. Do NOT emit one full JSON transaction object per ordinary monthly SIP. Instead, each sip_block contains shared block metadata and an `allotments` array of compact rows.
7. Every sip_block MUST contain `allotments`. Each allotment row MUST be an array in this exact order: [actual_allotment_date, actual_allotted_units, actual_transaction_NAV]. Example: ["2021-03-10", 30.484, 164.0096]. Each row represents exactly ONE completed SIP allotment shown in the statement. Never omit a row because it is part of a regular monthly series.
8. `amount` and `charges` in a sip_block apply to EACH allotment row in that block. `amount` is the per-installment principal excluding charges/stamp duty; `charges` is the per-installment charge. Split blocks whenever amount, charges, folio, SIP schedule day or any other shared block property changes. If a single SIP is exceptional or differs from the surrounding series, represent it as a one-row sip_block rather than losing or averaging it.
9. `count` MUST equal the number of rows in `allotments`. `start_date` and `end_date` MUST be the first and last ACTUAL allotment dates in the block, not scheduled dates. Sort allotment rows by actual date.
10. `sip_day` is only the inferred SCHEDULED SIP day (1-31) for describing the recurring instruction. It is metadata only. It MUST NOT be used to generate or alter any completed allotment date, NAV or unit value. If the scheduled day cannot be reliably determined, use null.
11. For every allotment row, copy the actual transaction/allotment date, allotted units and NAV printed in the statement. Never calculate units as amount divided by NAV when the statement provides units. Never look up another NAV to replace the statement NAV. Never reconstruct or approximate completed SIP transactions from sip.day, a SIP schedule, a current SIP configuration, or an external NAV history.
12. The importer calculates each row's cashflow as -(amount + charges). If the statement indicates a different cash debit or a material charge that cannot be represented by the block-level amount/charges, do not force it into that block. Use a one-row block with the correct amount/charges if possible; otherwise describe the transaction in unresolved rather than guessing.
13. If there are two or more SIP purchases in the same month, include every one as a separate row in `allotments`. Do not combine their units, amount, NAV or dates. A block may contain multiple rows from the same month when their shared metadata is identical.
14. If a SIP amount changes, charges change materially, schedule day changes, folio changes, or the series otherwise becomes non-contiguous, split it into separate sip_blocks. Do not average amounts, charges, NAVs or units.
15. A skipped, rejected, cancelled, failed or absent SIP is NOT an allotment. Do not create a row for it. A missing month is not an investment. If the statement explicitly records a rejected/cancelled/reversal item with a financial/unit effect, represent that item under history.transactions using the appropriate supported type and signs; otherwise describe it in unresolved.
16. `history.transactions` is for non-recurring financial transactions such as lumpsum purchases, redemptions, switches, fees and supported adjustments. Do not duplicate SIP allotment rows there. Every actual financial transaction line must be represented exactly once, either as a SIP allotment row or as a history.transactions object.
17. For irregular purchases/lumpsums, use exact history.transactions rows with type `lumpsum` or `buy`, actual statement date, amount, units, NAV, charges, cashflow and folio.
18. For redemptions/sells, use positive amount, negative units, and positive cashflow equal to proceeds net of charges/TDS only when explicitly available. Preserve the actual NAV and date when shown.
19. Switch-in and switch-out are non-cash portfolio movements: cashflow 0; switch-in positive units; switch-out negative units. Preserve each actual switch transaction separately.
20. Every adjustment/reversal must include an explicit signed cashflow. Use 0 only when the statement clearly shows a non-cash bookkeeping/unit correction. Use a negative cashflow for an investor contribution or fee, and a positive cashflow for a refund/proceeds. Never omit this field or guess zero; if the cashflow cannot be established, put the row in unresolved instead of importing it.
21. Use only these transaction types in history.transactions: lumpsum, buy, sell, switch_in, switch_out, adjustment, fee. Never invent an unknown type; describe uncertain statement rows in unresolved.
22. Ignore purely administrative rows such as address updates, nominee updates, KYC updates and similar non-financial events.
23. Do not invent missing transaction rows or use a closing-balance difference as a substitute for transaction history. If some statement rows are unreadable, cropped, ambiguous or cannot be transcribed reliably, list the fund/folio/date range and the specific missing information in unresolved. Do not silently omit the uncertainty.
24. `scheme_code` is OPTIONAL input metadata. NEVER guess it. The add-on will verify/correct the code from ISIN and scheme name against AMFI. Prefer supplying the ISIN and exact scheme name; if you are not certain of the scheme_code, set it to an empty string. Put unresolved identification issues in unresolved.
25. `closing_balance.cost_value` comes from Total Cost Value in the statement. Do not replace it with an arithmetic sum if the statement gives a closing value.
26. `closing_balance.units` comes from Closing Unit Balance. Do not change it to force the transaction ledger to reconcile.
27. Do not use today's NAV in place of the statement's valuation NAV.
28. `statement_generated_date` is required in source and should be the actual date the consolidated statement was generated/downloaded. Use statement_to only if the statement does not separately show a reliable generation date.
29. If the statement is consolidated using an email address and the cover page shows that email, include it in investors[].emails. If multiple statement emails are being merged for the same person, list all of them in that one investor's emails array when the source provides them.
30. The current SIP configuration belongs in the fund's `sip` object using the latest active SIP amount and scheduled day. If the SIP is no longer active, set enabled to false while preserving the last known amount/day when available. The SIP configuration is not a substitute for historical allotment rows.
31. The add-on may ask the user to reconcile a SIP that falls after statement_to and before the latest available NAV. Do not fabricate a completed historical allotment for that period. Preserve the current SIP configuration so the add-on can handle the pending cycle separately.
32. Never output a schedule-only sip_block without an `allotments` array. A legacy block containing only amount/count/start_date/end_date/sip_day is not sufficient for new imports because it forces the add-on to reconstruct completed transactions.

COMPACT JSON FORMAT:
{
  "format_version": 2,
  "source": {"type":"CAMS_CONSOLIDATED_STATEMENT","statement_from":"YYYY-MM-DD","statement_to":"YYYY-MM-DD","statement_generated_date":"YYYY-MM-DD"},
  "investors": [
    {"ref":"investor_1","name":"Full name","emails":["email@example.com"],"phone":"+91...","pan":"...","address":{"line1":"","line2":"","city":"","state":"","postal_code":"","country":"India"}}
  ],
  "unresolved": [],
  "funds": [
    {
      "investor_ref": "investor_1",
      "scheme_code": "",
      "scheme_name": "Canonical scheme name",
      "isin": "INF...",
      "folios": ["folio1"],
      "sip": {"enabled": true, "amount": 2500, "day": 20},
      "closing_balance": {"valuation_date":"2026-08-12","units":1000.123,"cost_value":125000,"nav":125.0,"market_value":130000},
      "history": {
        "sip_blocks": [
          {
            "amount":4999.75,
            "charges":0.25,
            "count":2,
            "start_date":"2021-03-10",
            "end_date":"2021-03-25",
            "sip_day":10,
            "folio":"folio1",
            "allotments":[
              ["2021-03-10",30.484,164.0096],
              ["2021-03-25",29.463,169.6938]
            ]
          }
        ],
        "transactions": [
          {"date":"2026-02-05","type":"lumpsum","amount":50000,"units":350.123,"nav":142.80,"charges":0,"cashflow":-50000,"folio":"folio1","note":"Lumpsum purchase"}
        ]
      }
    }
  ]
}

BEFORE RETURNING, VERIFY:
- JSON is valid and contains no prose inside the JSON code block.
- No scheme is duplicated for the same investor.
- Every completed SIP allotment is present exactly once as one compact row in a sip_block.allotments array.
- Every sip_block has an allotments array; count equals the number of rows; start_date/end_date equal the first/last actual allotment dates.
- SIP dates are actual statement allotment dates, not scheduled dates or dates inferred from a calendar.
- SIP units and NAVs are copied from the statement, not calculated, looked up or reconstructed.
- Same-month multiple SIPs are all present as separate rows, including multiple allotments on the same date when shown separately.
- Blocks are split when amount, charges, folio, schedule day or another shared block property changes.
- No transaction row is created for a missing/scheduled-only SIP month.
- No SIP allotment is duplicated in history.transactions.
- Redemptions, switches, fees and adjustments are preserved with correct signs and explicit cashflows.
- Fund/folio mapping is correct.
- Closing units, Total Cost Value, valuation date, NAV and market value match the statement.
- Any unreadable, ambiguous, missing or unverified data is explicitly listed in unresolved rather than guessed or silently omitted.
