# Logistics Order-to-Delivery (O2D) Workflow Redesign

> **Business Analysis Portfolio Case Study** | **Tools:** BPMN 2.0 · SQL · JIRA · Excel · Python\
> **Dataset:** Controlled 90-Day Simulated Logistics Logs (50,000 Orders · 6 Regional Hubs)

---

## Executive Summary

Mid-market B2B/B2C fulfillment operations depend on tight coordination across **Order Management (OMS)**, **Warehouse Management (WMS)**, and **Last-Mile Carrier** partners to meet a contractual **48-hour Order-to-Delivery (O2D) SLA**.

Using a simulated 50,000-order dataset across 6 regional hubs, this project diagnoses why median O2D cycle time reached **68.4 hours** (driving a **19.2% late-delivery rate** and **11.5% first-attempt NDR rate**) and delivers an end-to-end **To-Be BPMN 2.0 choreography**, **SQL diagnostics**, **JIRA Agile backlog**, and **UAT/ROI governance pack**.

### Headline Impact (Baseline vs. Target To-Be)

| KPI | As-Is Baseline | To-Be Redesigned | Net Improvement |
| :--- | :---: | :---: | :---: |
| **Median O2D Cycle Time** | 68.4 hrs | **43.5 hrs** | **-36.4%** |
| **48-Hour SLA Breach Rate** | 19.2% | **7.8%** | **-11.4 pp** |
| **Pack-to-Dispatch Dock Dwell** | 14.2 hrs | **6.8 hrs** | **-52.1%** |
| **First-Attempt NDR / RTO Rate** | 11.5% | **6.1%** | **-5.4 pp** |
| **Estimated Annual Cost Avoidance** | — | **INR 135.6 Lakhs / yr** | Reduced SLA penalties & RTO freight |

---

## Repository Structure & Portfolio Artifacts

| File / Artifact | Description |
| :--- | :--- |
| [`Logistics_O2D_Workflow_Redesign_Case_Study.docx`](./Logistics_O2D_Workflow_Redesign_Case_Study.docx) | Complete BA case study report: problem statement, stakeholder matrix, scope boundaries, SQL diagnostics, BPMN specs, JIRA stories, and UAT edge cases. |
| [`O2D_Case_Study_RTM_UAT_and_ROI_Pack.xlsx`](./O2D_Case_Study_RTM_UAT_and_ROI_Pack.xlsx) | Interactive Excel workbook with **Requirements Traceability Matrix (RTM) & UAT Tracker**, **Dynamic KPI/ROI Impact Model**, and **SQL Data Dictionary**. |
| [`o2d_bpmn_diagram.png`](./o2d_bpmn_diagram.png) | High-resolution 4-pool BPMN 2.0 `To-Be` swimlane diagram (`Customer`, `OMS/ERP`, `WMS`, `Last-Mile Carrier`). |
| [`o2d_stage_comparison.png`](./o2d_stage_comparison.png) | Visual stage-by-stage dwell time comparison chart (`As-Is` vs. `To-Be`). |
| [`generate_o2d_dataset.py`](./generate_o2d_dataset.py) | Reproducible Python script (`pandas` / `numpy`) generating the 3-table simulated logistics dataset. |
| [`o2d_simulated_dataset.zip`](./o2d_simulated_dataset.zip) | Pre-generated CSV exports (`fact_orders.csv`, `fact_delivery_attempts.csv`, `dim_hub_cutoffs.csv`). |

---

## Key Visuals

### 1. Stage-by-Stage Dwell Time Reduction

![O2D Stage Comparison](./o2d_stage_comparison.png)

### 2. BPMN 2.0 `To-Be` Process Choreography

![BPMN 2.0 To-Be Swimlane Diagram](./o2d_bpmn_diagram.png)

---

## Diagnostic Discovery (SQL & Root Causes)

Instead of treating late deliveries as a generic transit issue, the O2D lifecycle was decomposed into 4 measurable timestamp hops using `fact_orders`:

1. **Order-to-Allocation (ERP Sync Lag — 9.4h avg):** Orders placed after 16:00 waited for the next morning's batch sync, burning \~20% of the 48-hour SLA before picking began.
2. **Pack-to-Dispatch (FIFO Dock Dwell — 14.2h avg):** Warehouse teams picked strictly FIFO instead of grouping by line-haul truck cutoffs, causing packed parcels to miss evening departures.
3. **Unverified COD Dispatches (64% of NDRs):** Cash-on-Delivery orders with low pin-code confidence were dispatched blindly, generating preventable doorstep refusals and two-way RTO freight.

### Data Model Schema

* `fact_orders` *(50,000 rows)* — Order timestamps, hub code, payment mode (`PREPAID`/`COD`), SLA deadline, and status.
* `fact_delivery_attempts` *(6,500+ NDR/retry rows)* — Failed first attempts, NDR reason codes, rescheduled slots, and RTO conversion outcomes.
* `dim_hub_cutoffs` *(24 rows)* — Line-haul departure cutoff times and daily capacities across 6 hubs × 4 carrier lanes.

```sql
-- Stage-by-Stage Dwell Time Bottleneck Isolation by Hub
WITH stage_durations AS (
    SELECT
        o.order_id,
        o.hub_code,
        TIMESTAMPDIFF(MINUTE, o.order_placed_ts, o.wms_allocated_ts) / 60.0 AS hrs_order_to_alloc,
        TIMESTAMPDIFF(MINUTE, o.wms_allocated_ts, o.packed_ts) / 60.0       AS hrs_alloc_to_pack,
        TIMESTAMPDIFF(MINUTE, o.packed_ts, o.hub_manifest_ts) / 60.0        AS hrs_pack_to_dispatch,
        TIMESTAMPDIFF(MINUTE, o.hub_manifest_ts, o.delivered_ts) / 60.0     AS hrs_transit_to_deliver,
        CASE WHEN o.delivered_ts <= o.promised_sla_ts THEN 1 ELSE 0 END     AS met_sla
    FROM fact_orders o
    WHERE o.order_status = 'DELIVERED'
      AND o.order_placed_ts >= '2026-07-01'
)
SELECT
    hub_code,
    COUNT(*)                              AS total_orders,
    ROUND(AVG(hrs_order_to_alloc), 2)     AS avg_alloc_hrs,
    ROUND(AVG(hrs_alloc_to_pack), 2)      AS avg_pack_hrs,
    ROUND(AVG(hrs_pack_to_dispatch), 2)   AS avg_dispatch_dwell_hrs,
    ROUND(AVG(hrs_transit_to_deliver), 2) AS avg_transit_hrs,
    ROUND(100.0 * AVG(met_sla), 1)        AS sla_compliance_pct
FROM stage_durations
GROUP BY hub_code
ORDER BY sla_compliance_pct ASC;
```

---

## Agile Delivery & BPMN Design Highlights

* **Event-Driven Ingestion (`O2D-101`):** Replaces 6-hour ERP batch polling with `<30s` webhook ingestion and soft SKU reservation.
* **Cutoff-Driven Wave Picking (`O2D-102` / `O2D-119`):** Groups warehouse pick waves by `Carrier Cutoff - 90 mins` with an automated dock staging timer alert.
* **Pre-Dispatch COD Gate (`O2D-103` / `O2D-114`):** Uses an Inclusive Gateway (`O`) and paired boundary timers (**`PT4H`** non-interrupting Ops warning + **`PT24H`** interrupting stock release) to filter unverified high-risk COD orders before dispatch.
* **Self-Serve NDR Rescheduling:** Automated WhatsApp/SMS slot-selection link sent within 15 minutes of Attempt 1 failure; Attempt 2 dispatches only after buyer confirmation.

---

## How to Reproduce the Simulated Dataset

```bash
# 1. Install dependencies
pip install numpy pandas

# 2. Generate the 3 CSV tables (dim_hub_cutoffs, fact_orders, fact_delivery_attempts)
python generate_o2d_dataset.py
```

---

## Data Disclaimer & Author

* **Disclaimer:** This is a sanitized, simulated portfolio case study modeled on realistic mid-market B2B/B2C Indian parcel logistics workflows. All timestamps, hub names, and financial projections are synthetic for demonstration purposes.
<<<<<<< HEAD
* **Author:** Rishi Raj — Business Analyst (Enterprise Applications, SQL, Power BI, Agile/JIRA)
=======
* **Author:** Rishi Raj — Business Analyst (Enterprise Applications, SQL, Power BI, Agile/JIRA)
>>>>>>> c48897fe2e225e30f0fa52e5955aef43403b75b4
