import numpy as np
import pandas as pd


def generate_o2d_dataset(seed: int = 42, output_dir: str = "."):
    rng = np.random.default_rng(seed)

    # 1. dim_hub_cutoffs (6 hubs x 4 carrier lanes = 24 rows)
    hub_specs = [
        # hub_code, orders, alloc_mean, pack_mean, dwell_mean, transit_mean, target_sla_pct
        ("HUB-BOM-01", 11200, 9.8, 12.4, 15.6, 33.8, 0.764),
        ("HUB-DEL-02", 10450, 9.5, 12.1, 14.9, 33.2, 0.789),
        ("HUB-BLR-03",  9100, 9.2, 11.5, 13.8, 32.5, 0.812),
        ("HUB-CCU-04",  7450, 9.4, 11.9, 14.1, 33.4, 0.805),
        ("HUB-HYD-05",  6300, 8.9, 11.2, 12.9, 32.1, 0.836),
        ("HUB-AMD-06",  5500, 9.1, 11.4, 13.2, 32.4, 0.828),
    ]

    carriers = ["CAR-DELHIVERY", "CAR-BLUEDART", "CAR-ECOM", "CAR-XPRESSBEES"]
    cutoffs = ["14:00:00", "17:30:00", "20:00:00", "22:30:00"]
    cutoff_rows = []
    for hub_code, orders, *_ in hub_specs:
        daily_cap = int(np.ceil(orders / 90.0 * 1.25))
        for carrier_id, cutoff_time in zip(carriers, cutoffs):
            cutoff_rows.append({
                "hub_code": hub_code,
                "carrier_id": carrier_id,
                "linehaul_cutoff_time": cutoff_time,
                "daily_capacity_units": daily_cap,
            })
    dim_hub_cutoffs = pd.DataFrame(cutoff_rows)

    # 2. fact_orders (50,000 rows across 90 days starting 2026-07-01)
    start_ts = pd.Timestamp("2026-07-01 00:00:00")
    window_minutes = 90 * 24 * 60

    order_frames = []
    order_counter = 1

    pin_prefixes = {
        "HUB-BOM-01": "400",
        "HUB-DEL-02": "110",
        "HUB-BLR-03": "560",
        "HUB-CCU-04": "700",
        "HUB-HYD-05": "500",
        "HUB-AMD-06": "380",
    }

    for hub_code, n_orders, alloc_m, pack_m, dwell_m, transit_m, target_sla in hub_specs:
        placed_offsets = rng.uniform(0, window_minutes, size=n_orders)
        order_placed_ts = [start_ts + pd.Timedelta(minutes=float(x)) for x in placed_offsets]

        alloc_hrs = np.clip(rng.gamma(shape=2.2, scale=alloc_m / 2.2, size=n_orders), 0.2, 36.0)
        pack_hrs = np.clip(rng.gamma(shape=2.5, scale=pack_m / 2.5, size=n_orders), 0.5, 40.0)
        dwell_hrs = np.clip(rng.gamma(shape=2.0, scale=dwell_m / 2.0, size=n_orders), 0.5, 48.0)

        raw_transit = np.clip(rng.gamma(shape=4.0, scale=transit_m / 4.0, size=n_orders), 4.0, 96.0)
        sla_window_hrs = 48.0
        total_pre_transit = alloc_hrs + pack_hrs + dwell_hrs

        is_delivered = rng.random(n_orders) < 0.94
        transit_hrs = raw_transit.copy()
        desired_on_time = rng.random(n_orders) < target_sla
        for i in range(n_orders):
            remaining_budget = max(2.0, sla_window_hrs - total_pre_transit[i])
            if desired_on_time[i]:
                transit_hrs[i] = min(transit_hrs[i], remaining_budget * rng.uniform(0.5, 0.95))
            else:
                transit_hrs[i] = max(transit_hrs[i], remaining_budget * rng.uniform(1.1, 1.9))

        transit_hrs = transit_hrs * (transit_m / np.mean(transit_hrs))

        wms_allocated_ts = [t + pd.Timedelta(hours=float(h)) for t, h in zip(order_placed_ts, alloc_hrs)]
        packed_ts = [t + pd.Timedelta(hours=float(h)) for t, h in zip(wms_allocated_ts, pack_hrs)]
        hub_manifest_ts = [t + pd.Timedelta(hours=float(h)) for t, h in zip(packed_ts, dwell_hrs)]
        delivered_ts = [
            (t + pd.Timedelta(hours=float(h))) if ok else pd.NaT
            for t, h, ok in zip(hub_manifest_ts, transit_hrs, is_delivered)
        ]
        promised_sla_ts = [t + pd.Timedelta(hours=sla_window_hrs) for t in order_placed_ts]

        order_ids = [f"ORD-{order_counter + i:07d}" for i in range(n_orders)]
        order_counter += n_orders

        customer_ids = [f"CUST-{int(x):06d}" for x in rng.integers(1, 18000, size=n_orders)]
        prefix = pin_prefixes[hub_code]
        pin_codes = [f"{prefix}{int(x):03d}" for x in rng.integers(0, 1000, size=n_orders)]
        payment_modes = rng.choice(["COD", "PREPAID"], size=n_orders, p=[0.46, 0.54])
        shipping_tiers = rng.choice(["STANDARD", "EXPRESS", "B2B_PRIORITY"], size=n_orders, p=[0.62, 0.25, 0.13])
        statuses = np.where(
            is_delivered,
            "DELIVERED",
            rng.choice(["RTO", "IN_TRANSIT"], size=n_orders, p=[0.75, 0.25]),
        )

        order_frames.append(pd.DataFrame({
            "order_id": order_ids,
            "customer_id": customer_ids,
            "hub_code": hub_code,
            "pin_code": pin_codes,
            "payment_mode": payment_modes,
            "shipping_tier": shipping_tiers,
            "order_placed_ts": order_placed_ts,
            "wms_allocated_ts": wms_allocated_ts,
            "packed_ts": packed_ts,
            "hub_manifest_ts": hub_manifest_ts,
            "delivered_ts": delivered_ts,
            "promised_sla_ts": promised_sla_ts,
            "order_status": statuses,
        }))

    fact_orders = pd.concat(order_frames, ignore_index=True)

    # 3. fact_delivery_attempts
    n_total = len(fact_orders)
    fail_mask = rng.random(n_total) < 0.115
    cod_bias = fact_orders["payment_mode"].values == "COD"
    fail_mask = fail_mask & (cod_bias | (rng.random(n_total) < 0.55))

    ndr_codes = [
        "CUSTOMER_UNAVAILABLE",
        "INCOMPLETE_ADDRESS",
        "COD_CASH_NOT_READY",
        "BUYER_RESCHEDULED",
        "PREMISES_CLOSED",
    ]
    ndr_probs = [0.34, 0.24, 0.18, 0.14, 0.10]

    attempt_rows = []
    attempt_id = 1
    failed_orders = fact_orders.loc[fail_mask]

    for row in failed_orders.itertuples(index=False):
        reason = rng.choice(ndr_codes, p=ndr_probs)
        attempt_ts = row.hub_manifest_ts + pd.Timedelta(hours=float(rng.uniform(12, 36)))
        rto_flag = (row.order_status == "RTO") or (rng.random() < 0.42)
        slot_ts = attempt_ts + pd.Timedelta(hours=24) if not rto_flag else pd.NaT

        attempt_rows.append({
            "attempt_id": f"ATT-{attempt_id:07d}",
            "order_id": row.order_id,
            "attempt_number": 1,
            "attempt_ts": attempt_ts,
            "attempt_status": "FAILED",
            "ndr_reason_code": reason,
            "rescheduled_slot_ts": slot_ts,
            "final_outcome": "RTO" if rto_flag else "DELIVERED",
        })
        attempt_id += 1

        if not rto_flag:
            attempt_rows.append({
                "attempt_id": f"ATT-{attempt_id:07d}",
                "order_id": row.order_id,
                "attempt_number": 2,
                "attempt_ts": slot_ts + pd.Timedelta(hours=float(rng.uniform(1, 6))),
                "attempt_status": "SUCCESS",
                "ndr_reason_code": "NONE",
                "rescheduled_slot_ts": slot_ts,
                "final_outcome": "DELIVERED",
            })
            attempt_id += 1

    fact_delivery_attempts = pd.DataFrame(attempt_rows)

    dim_hub_cutoffs.to_csv(f"{output_dir}/dim_hub_cutoffs.csv", index=False)
    fact_orders.to_csv(f"{output_dir}/fact_orders.csv", index=False)
    fact_delivery_attempts.to_csv(f"{output_dir}/fact_delivery_attempts.csv", index=False)

    return dim_hub_cutoffs, fact_orders, fact_delivery_attempts


if __name__ == "__main__":
    cutoffs, orders, attempts = generate_o2d_dataset()
    print("dim_hub_cutoffs:", cutoffs.shape)
    print("fact_orders:", orders.shape)
    print("fact_delivery_attempts:", attempts.shape)
