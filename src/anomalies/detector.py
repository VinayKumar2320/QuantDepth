"""Market data quality & statistical anomaly detection engine."""

from __future__ import annotations

import uuid

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from src.models import (
    AnomalyClassification,
    AnomalyEvent,
    AnomalySeverity,
    DataSource,
)


def _new_event_id() -> str:
    return f"ANOM-{uuid.uuid4().hex[:8].upper()}"


def detect_anomalies(
    df: pd.DataFrame,
    expected_interval_seconds: int = 300,
    z_threshold: float = 3.5,
    mad_threshold: float = 4.5,
    stale_run_threshold: int = 8,
    spread_bps_threshold: float = 25.0,
    cross_exchange_bps_threshold: float = 150.0,
    use_isolation_forest: bool = False,
    data_source: DataSource = DataSource.SYNTHETIC,
) -> list[AnomalyEvent]:
    """Detect data quality issues and extreme market events with transparent classification.

    Never deletes genuine extreme market movements — classifies them using cross-exchange
    consistency, volume, timestamps, and freshness evidence.
    """
    if df.empty:
        return []

    work = df.copy()
    work["timestamp"] = pd.to_datetime(work["timestamp"], utc=True, errors="coerce")
    events: list[AnomalyEvent] = []

    # 1. Missing / unparseable timestamps
    bad_ts = work["timestamp"].isna().sum()
    if bad_ts > 0:
        events.append(
            AnomalyEvent(
                event_id=_new_event_id(),
                timestamp=pd.Timestamp.now("UTC").to_pydatetime(),
                exchange=str(work["exchange"].iloc[0]) if "exchange" in work.columns else "unknown",
                asset=str(work["asset"].iloc[0]) if "asset" in work.columns else "unknown",
                anomaly_type="missing_timestamp",
                severity=AnomalySeverity.HIGH,
                classification=AnomalyClassification.DATA_QUALITY_ISSUE,
                metric_value=float(bad_ts),
                threshold_value=0.0,
                evidence=f"Found {bad_ts} records with missing or unparseable timestamps.",
                possible_explanations=["Malformed API payload or corrupted CSV import."],
                alternative_explanations=["Incompatible timezone string format."],
                evidence_quality="high",
                recommended_steps=["Quarantine affected records and inspect raw ingestion logs."],
                data_source=data_source,
            )
        )
    work = work.dropna(subset=["timestamp"])

    # Compute cross-exchange consensus median at each timestamp for corroboration
    exchanges = sorted(work["exchange"].unique().tolist()) if "exchange" in work.columns else ["default"]
    consensus_map: dict[pd.Timestamp, float] = {}
    if len(exchanges) >= 2 and "price" in work.columns:
        piv = work.pivot_table(index="timestamp", columns="exchange", values="price", aggfunc="median")
        med = piv.median(axis=1)
        consensus_map = med.to_dict()

    for exch, grp in work.groupby("exchange", sort=False) if "exchange" in work.columns else [("default", work)]:
        asset = str(grp["asset"].iloc[0]) if "asset" in grp.columns else "UNKNOWN"
        grp_orig = grp.copy()

        # 2. Out-of-order timestamps check
        if len(grp_orig) > 1 and not grp_orig["timestamp"].is_monotonic_increasing:
            # Ignore pure duplicate blocks at end
            diffs_raw = grp_orig["timestamp"].diff().dropna()
            ooo_cnt = int((diffs_raw < pd.Timedelta(0)).sum())
            if ooo_cnt > 0:
                events.append(
                    AnomalyEvent(
                        event_id=_new_event_id(),
                        timestamp=grp_orig["timestamp"].iloc[0].to_pydatetime(),
                        exchange=str(exch),
                        asset=asset,
                        anomaly_type="out_of_order_timestamps",
                        severity=AnomalySeverity.LOW,
                        classification=AnomalyClassification.DATA_QUALITY_ISSUE,
                        metric_value=float(ooo_cnt),
                        threshold_value=0.0,
                        evidence=f"Detected {ooo_cnt} out-of-order timestamp transitions on {exch}.",
                        possible_explanations=["Async network packet reordering or appended duplicate records."],
                        alternative_explanations=["Combined multi-batch export without sorting."],
                        evidence_quality="high",
                        recommended_steps=["Sort records chronologically before return or TCA calculations."],
                        data_source=data_source,
                    )
                )

        # 3. Duplicate records
        dup_mask = grp_orig.duplicated(subset=["timestamp", "price", "volume"] if "volume" in grp_orig.columns else ["timestamp", "price"])
        if dup_mask.any():
            n_dups = int(dup_mask.sum())
            first_ts = grp_orig.loc[dup_mask, "timestamp"].iloc[0]
            events.append(
                AnomalyEvent(
                    event_id=_new_event_id(),
                    timestamp=first_ts.to_pydatetime(),
                    exchange=str(exch),
                    asset=asset,
                    anomaly_type="duplicate_records",
                    severity=AnomalySeverity.MEDIUM,
                    classification=AnomalyClassification.DATA_QUALITY_ISSUE,
                    metric_value=float(n_dups),
                    threshold_value=0.0,
                    evidence=f"Found {n_dups} exact duplicate records on {exch} ({asset}).",
                    possible_explanations=["Repeated poll/retry ingestion or overlapping pagination window."],
                    alternative_explanations=["Multiple identical trades sharing rounded timestamp."],
                    evidence_quality="high",
                    recommended_steps=["Enforce unique (exchange, symbol, timestamp/trade_id) DB constraints."],
                    data_source=data_source,
                )
            )

        g = grp_orig.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)

        # 4. Invalid prices / negative or zero volume
        if "price" in g.columns:
            bad_px = g[g["price"].isna() | (g["price"] <= 0)]
            if not bad_px.empty:
                events.append(
                    AnomalyEvent(
                        event_id=_new_event_id(),
                        timestamp=bad_px["timestamp"].iloc[0].to_pydatetime(),
                        exchange=str(exch),
                        asset=asset,
                        anomaly_type="invalid_price",
                        severity=AnomalySeverity.CRITICAL,
                        classification=AnomalyClassification.DATA_QUALITY_ISSUE,
                        metric_value=float(bad_px["price"].iloc[0]) if pd.notna(bad_px["price"].iloc[0]) else None,
                        threshold_value=0.0,
                        evidence=f"Detected {len(bad_px)} non-positive or null price observations.",
                        possible_explanations=["API serialization error or corrupt upstream feed."],
                        alternative_explanations=["Halted or uninitialized instrument."],
                        evidence_quality="high",
                        recommended_steps=["Exclude from pricing and escalate exchange feed health check."],
                        data_source=data_source,
                    )
                )

        if "volume" in g.columns:
            neg_vol = g[g["volume"] < 0]
            zero_vol = g[g["volume"] == 0]
            if not neg_vol.empty:
                events.append(
                    AnomalyEvent(
                        event_id=_new_event_id(),
                        timestamp=neg_vol["timestamp"].iloc[0].to_pydatetime(),
                        exchange=str(exch),
                        asset=asset,
                        anomaly_type="negative_quantity",
                        severity=AnomalySeverity.CRITICAL,
                        classification=AnomalyClassification.DATA_QUALITY_ISSUE,
                        metric_value=float(neg_vol["volume"].min()),
                        threshold_value=0.0,
                        evidence=f"Found {len(neg_vol)} negative quantity/volume record(s); min={neg_vol['volume'].min():.4f}.",
                        possible_explanations=["Signed trade-direction bug or corrupted data import."],
                        alternative_explanations=["Reversal/cancellation record incorrectly mapped to volume column."],
                        evidence_quality="high",
                        recommended_steps=["Reject record in ingestion validator before persistence."],
                        data_source=data_source,
                    )
                )
            if not zero_vol.empty:
                events.append(
                    AnomalyEvent(
                        event_id=_new_event_id(),
                        timestamp=zero_vol["timestamp"].iloc[0].to_pydatetime(),
                        exchange=str(exch),
                        asset=asset,
                        anomaly_type="zero_quantity",
                        severity=AnomalySeverity.LOW,
                        classification=AnomalyClassification.DATA_QUALITY_ISSUE,
                        metric_value=0.0,
                        threshold_value=0.0,
                        evidence=f"Found {len(zero_vol)} zero-volume observation(s) on {exch}.",
                        possible_explanations=["No trades executed during interval or missing volume field defaulted to 0."],
                        alternative_explanations=["Genuine illiquid bar."],
                        evidence_quality="medium",
                        recommended_steps=["Verify exchange trade tape for the flagged interval."],
                        data_source=data_source,
                    )
                )

        # 5. Crossed order book quotes
        if "bid" in g.columns and "ask" in g.columns:
            crossed = g[g["bid"] > g["ask"]]
            if not crossed.empty:
                events.append(
                    AnomalyEvent(
                        event_id=_new_event_id(),
                        timestamp=crossed["timestamp"].iloc[0].to_pydatetime(),
                        exchange=str(exch),
                        asset=asset,
                        anomaly_type="crossed_order_book",
                        severity=AnomalySeverity.CRITICAL,
                        classification=AnomalyClassification.DATA_QUALITY_ISSUE,
                        metric_value=float((crossed["bid"] - crossed["ask"]).max()),
                        threshold_value=0.0,
                        evidence=f"Bid exceeded ask on {len(crossed)} snapshot(s) on {exch}.",
                        possible_explanations=["Unsynchronized bid/ask update or stale top-of-book side."],
                        alternative_explanations=["Momentary matching-engine auction cross."],
                        evidence_quality="high",
                        recommended_steps=["Invalidate crossed book snapshot and re-sync sequence number."],
                        data_source=data_source,
                    )
                )

        # 6. Historical data gaps
        if len(g) > 2:
            td_sec = g["timestamp"].diff().dt.total_seconds()
            gap_mask = td_sec > expected_interval_seconds * 2.5
            for idx in g.index[gap_mask]:
                gap_s = float(td_sec.loc[idx])
                events.append(
                    AnomalyEvent(
                        event_id=_new_event_id(),
                        timestamp=g.loc[idx, "timestamp"].to_pydatetime(),
                        exchange=str(exch),
                        asset=asset,
                        anomaly_type="missing_historical_gap",
                        severity=AnomalySeverity.MEDIUM,
                        classification=AnomalyClassification.DATA_QUALITY_ISSUE,
                        metric_value=gap_s,
                        threshold_value=float(expected_interval_seconds * 2.5),
                        evidence=f"Gap of {gap_s / 60.0:.1f} min between consecutive observations (expected {expected_interval_seconds / 60.0:.1f} min).",
                        possible_explanations=["API outage, collector restart, or rate-limit drop."],
                        alternative_explanations=["Scheduled exchange maintenance window."],
                        evidence_quality="high",
                        recommended_steps=["Backfill missing window from exchange historical endpoint."],
                        data_source=data_source,
                    )
                )

        # 7. Stale quotes (identical price repeated for >= stale_run_threshold consecutive bars)
        if "price" in g.columns and len(g) >= stale_run_threshold:
            unchanged = g["price"].diff().fillna(1.0) == 0.0
            run_len = 0
            flagged_stale = False
            for idx, is_same in enumerate(unchanged):
                run_len = run_len + 1 if is_same else 0
                if run_len >= stale_run_threshold and not flagged_stale:
                    flagged_stale = True
                    events.append(
                        AnomalyEvent(
                            event_id=_new_event_id(),
                            timestamp=g.loc[idx, "timestamp"].to_pydatetime(),
                            exchange=str(exch),
                            asset=asset,
                            anomaly_type="stale_quote_feed",
                            severity=AnomalySeverity.HIGH,
                            classification=AnomalyClassification.DATA_QUALITY_ISSUE,
                            metric_value=float(run_len),
                            threshold_value=float(stale_run_threshold),
                            evidence=f"Unchanged price ({g.loc[idx, 'price']:.2f}) repeated for {run_len}+ consecutive intervals on {exch}.",
                            possible_explanations=["Frozen WebSocket/REST cache or stuck upstream quote feed."],
                            alternative_explanations=["Extremely quiet market with zero updates."],
                            evidence_quality="high" if len(exchanges) >= 2 else "medium",
                            recommended_steps=["Exclude venue from Smart Order Routing until fresh updates resume."],
                            data_source=data_source,
                        )
                    )
                elif not is_same:
                    flagged_stale = False

        # 8. Abnormal spread widening
        if "bid" in g.columns and "ask" in g.columns:
            mid = (g["bid"] + g["ask"]) / 2.0
            sp_bps = (g["ask"] - g["bid"]) / mid.replace(0, np.nan) * 10000.0
            wide = sp_bps > spread_bps_threshold
            if wide.any():
                max_idx = int(sp_bps.idxmax())
                max_sp = float(sp_bps.loc[max_idx])
                events.append(
                    AnomalyEvent(
                        event_id=_new_event_id(),
                        timestamp=g.loc[max_idx, "timestamp"].to_pydatetime(),
                        exchange=str(exch),
                        asset=asset,
                        anomaly_type="abnormal_spread_widening",
                        severity=AnomalySeverity.HIGH if max_sp > 50.0 else AnomalySeverity.MEDIUM,
                        classification=AnomalyClassification.EXCHANGE_SPECIFIC_EVENT
                        if len(exchanges) >= 2
                        else AnomalyClassification.INSUFFICIENT_EVIDENCE,
                        metric_value=round(max_sp, 2),
                        threshold_value=spread_bps_threshold,
                        evidence=f"Spread widened to {max_sp:.2f} bps across {int(wide.sum())} observation(s) on {exch}.",
                        possible_explanations=["Market maker withdrawal, inventory imbalance, or news-event liquidity vacuum."],
                        alternative_explanations=["One-sided API lag inflating top-of-book gap."],
                        evidence_quality="high",
                        recommended_steps=["Pause market orders on venue and compare live depth across peers."],
                        data_source=data_source,
                    )
                )

        # 9. Rolling Z-score & MAD price return spike detection + cross-exchange corroboration
        if "price" in g.columns and len(g) >= 20:
            ret = g["price"].pct_change()
            rm = ret.rolling(20, min_periods=10).mean().shift(1)
            rs = ret.rolling(20, min_periods=10).std(ddof=1).shift(1).replace(0, np.nan)
            z = (ret - rm) / rs
            med_r = ret.rolling(20, min_periods=10).median().shift(1)
            mad = (ret - med_r).abs().rolling(20, min_periods=10).median().shift(1).replace(0, np.nan) * 1.4826
            mad_z = (ret - med_r) / mad

            vol_spike = pd.Series(False, index=g.index)
            if "volume" in g.columns:
                vm = g["volume"].rolling(20, min_periods=10).median().shift(1).replace(0, np.nan)
                vol_spike = g["volume"] > 2.5 * vm

            spike_mask = (z.abs() > z_threshold) | (mad_z.abs() > mad_threshold)
            # Collapse contiguous spikes into events
            if spike_mask.any():
                peak_idx = int((z.abs().fillna(0) + mad_z.abs().fillna(0)).loc[spike_mask].idxmax())
                peak_ts = g.loc[peak_idx, "timestamp"]
                peak_px = float(g.loc[peak_idx, "price"])
                peak_z = float(z.loc[peak_idx]) if pd.notna(z.loc[peak_idx]) else 0.0
                peak_ret = float(ret.loc[peak_idx]) * 100.0 if pd.notna(ret.loc[peak_idx]) else 0.0
                corroborated = False
                dev_bps = 0.0
                if peak_ts in consensus_map and consensus_map[peak_ts] > 0:
                    dev_bps = abs(peak_px - consensus_map[peak_ts]) / consensus_map[peak_ts] * 10000.0
                    corroborated = dev_bps < cross_exchange_bps_threshold

                if len(exchanges) >= 2 and corroborated and bool(vol_spike.loc[peak_idx]):
                    classification = AnomalyClassification.GENUINE_MARKET_MOVE
                    expl = "Cross-exchange price move corroborated by peer venues and elevated trading volume."
                    ev_qual = "high"
                elif len(exchanges) >= 2 and not corroborated:
                    classification = AnomalyClassification.EXCHANGE_SPECIFIC_EVENT
                    expl = f"Price deviated {dev_bps:.1f} bps from cross-exchange median ({consensus_map[peak_ts]:,.2f})."
                    ev_qual = "high"
                else:
                    classification = AnomalyClassification.INSUFFICIENT_EVIDENCE
                    expl = "Large statistical return spike without multi-venue corroboration."
                    ev_qual = "medium"

                events.append(
                    AnomalyEvent(
                        event_id=_new_event_id(),
                        timestamp=peak_ts.to_pydatetime(),
                        exchange=str(exch),
                        asset=asset,
                        anomaly_type="price_return_spike",
                        severity=AnomalySeverity.CRITICAL if abs(peak_ret) > 4.0 else AnomalySeverity.HIGH,
                        classification=classification,
                        metric_value=round(peak_z, 2),
                        threshold_value=z_threshold,
                        evidence=f"Return={peak_ret:+.2f}%, rolling Z={peak_z:+.2f}, cross-venue dev={dev_bps:.1f} bps, vol_spike={bool(vol_spike.loc[peak_idx])}.",
                        possible_explanations=[expl],
                        alternative_explanations=[
                            "Fat-finger order, localized liquidation cascade, or stale reference quote on peers."
                        ],
                        evidence_quality=ev_qual,  # type: ignore[arg-type]
                        recommended_steps=[
                            "Do NOT delete genuine market moves; tag regime and verify trade tape across venues."
                        ],
                        data_source=data_source,
                    )
                )

        # 10. Optional Isolation Forest comparison detector
        if use_isolation_forest and "price" in g.columns and "volume" in g.columns and len(g) >= 30:
            feats = pd.DataFrame(
                {
                    "ret": g["price"].pct_change().fillna(0.0),
                    "vol": g["volume"].fillna(0.0),
                }
            )
            iso = IsolationForest(contamination=0.02, random_state=42)
            preds = iso.fit_predict(feats.values)
            n_iso = int((preds == -1).sum())
            if n_iso > 0:
                first_i = int(np.where(preds == -1)[0][0])
                events.append(
                    AnomalyEvent(
                        event_id=_new_event_id(),
                        timestamp=g.loc[first_i, "timestamp"].to_pydatetime(),
                        exchange=str(exch),
                        asset=asset,
                        anomaly_type="isolation_forest_outlier",
                        severity=AnomalySeverity.LOW,
                        classification=AnomalyClassification.INSUFFICIENT_EVIDENCE,
                        metric_value=float(n_iso),
                        threshold_value=0.02,
                        evidence=f"Isolation Forest flagged {n_iso} multivariate (return, volume) outlier points.",
                        possible_explanations=["Joint extreme return and volume combination."],
                        alternative_explanations=["Expected tail behavior in fat-tailed crypto returns."],
                        evidence_quality="low",
                        recommended_steps=["Cross-check against Z-score, MAD, and peer venue evidence."],
                        data_source=data_source,
                    )
                )

    return events


def events_to_df(events: list[AnomalyEvent]) -> pd.DataFrame:
    if not events:
        return pd.DataFrame()
    return pd.DataFrame(
        [
            {
                "event_id": e.event_id,
                "timestamp": e.timestamp.isoformat(),
                "exchange": e.exchange,
                "asset": e.asset,
                "anomaly_type": e.anomaly_type,
                "severity": e.severity.value,
                "classification": e.classification.value,
                "metric_value": e.metric_value,
                "evidence": e.evidence,
                "evidence_quality": e.evidence_quality,
                "possible_explanation": "; ".join(e.possible_explanations),
                "recommended_steps": "; ".join(e.recommended_steps),
            }
            for e in events
        ]
    )
