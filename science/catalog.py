"""Build the public, source-aware issue catalog from validated web assets.

The catalog is deliberately derived from files that are already safe for the
website.  It never scans private forecast storage and it advances the Current
pointer only when a complete 100-member IFS package is present, or when an IFS
issue record explicitly carries ``"limited_current": true`` (a manually
reviewed limited-member release published while the cluster is unavailable).

An optional ``mme`` source holds multi-model ensemble-mean issues.  They have
no member count (``members: null``) and are complete when their forecast and
PDF are present.  Current is the newest complete on-cadence issue of IFS or
MME (MME wins a same-day tie), and ``default_source`` follows Current.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .validators import write_json

UTC = timezone.utc
PRODUCTION_MEMBERS = 100
RAW_PRODUCTS = {"rainfall_total", "temperature_mean"}
ANOMALY_PRODUCTS = {"rainfall_anomaly", "temperature_anomaly"}
CADENCE_WEEKDAYS = (2, 6)  # Wednesday and Sunday, datetime.weekday().
# Days whose issues may become Current: the Wednesday/Sunday cadence plus the Thursday
# and Saturday multi-model issues. CADENCE_WEEKDAYS still drives the ERA5 reference labels.
CURRENT_WEEKDAYS = (2, 3, 5, 6)  # Wednesday, Thursday, Saturday and Sunday.
TARGET_HOUR_UTC = 12
PRIMARY_SOURCE_ID = "ifs"
MME_SOURCE_ID = "mme"
CURRENT_SOURCE_IDS = (PRIMARY_SOURCE_ID, MME_SOURCE_ID)


def sha256(path: Path) -> str:
    """Return the streaming SHA-256 digest for *path*."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_datetime(value: str) -> datetime:
    """Parse an ISO timestamp and normalize it to UTC."""

    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def iso_z(value: datetime) -> str:
    """Serialize a UTC timestamp using a stable ``Z`` suffix."""

    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def next_expected_update(now: datetime) -> datetime:
    """Return the next Wednesday/Thursday/Saturday/Sunday publication target at 12:00 UTC."""

    normalized = now.astimezone(UTC)
    for offset in range(8):
        candidate_day = (normalized + timedelta(days=offset)).date()
        candidate = datetime.combine(
            candidate_day,
            datetime.min.time(),
            tzinfo=UTC,
        ).replace(hour=TARGET_HOUR_UTC)
        if candidate.weekday() in CURRENT_WEEKDAYS and candidate > normalized:
            return candidate
    raise AssertionError("a twice-weekly update must exist within eight days")


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected an object in {path}")
    return payload


def _public_asset(public_root: Path, relative: str) -> Path:
    candidate = (public_root / relative).resolve()
    root = public_root.resolve()
    if root not in candidate.parents:
        raise ValueError(f"public path escapes the public root: {relative}")
    return candidate


def _forecast_asset(public_root: Path, relative: str) -> Path:
    return _public_asset(public_root, f"data/{relative}")


def enrich_issue(
    issue: dict[str, Any],
    source_id: str,
    public_root: Path,
    now: datetime,
    protected_reference: bool = False,
) -> tuple[dict[str, Any], bool]:
    """Add capabilities, checksums, retention, and presentation metadata.

    ``protected_reference`` marks the issue that is already the latest ERA5
    reference.  apply_archive_retention.py never removes that issue's PDF, so
    while its interactive data is retained and the PDF is still on disk it keeps
    counting as retained past the 56-day window instead of dropping the
    reference pointer.
    """

    result = deepcopy(issue)
    forecast_path = _forecast_asset(public_root, str(result["forecast"]))
    existing_archive = result.get("archive", {})
    if (
        not forecast_path.is_file()
        and isinstance(existing_archive, dict)
        and existing_archive.get("interactive_available") is False
    ):
        # Metadata is retained indefinitely after the interactive asset expires.
        # The retention worker has already validated and removed the old file.
        return result, False
    forecast = _load_json(forecast_path)
    forecast_issue = forecast.get("issue", {})
    if forecast_issue.get("initial_condition_source", {}).get("id") != source_id:
        raise ValueError(f"source mismatch for {source_id}/{result['id']}")
    if source_id == MME_SOURCE_ID:
        if result["members"] is not None or forecast_issue.get("members", -1) is not None:
            raise ValueError(f"ensemble-mean issue must have members: null: {result['id']}")
    elif int(forecast_issue.get("members", -1)) != int(result["members"]):
        raise ValueError(f"member mismatch for {source_id}/{result['id']}")

    products = list(forecast.get("products", {}))
    product_set = set(products)
    if not RAW_PRODUCTS.issubset(product_set):
        raise ValueError(f"raw rainfall/temperature fields are missing: {forecast_path}")
    anomalies = ANOMALY_PRODUCTS.issubset(product_set)

    regional_relative = result.get("regional_outlook")
    regional_path = (
        _forecast_asset(public_root, str(regional_relative))
        if regional_relative
        else None
    )
    regional_available = bool(regional_path and regional_path.is_file())
    if regional_relative and not regional_available:
        raise FileNotFoundError(regional_path)

    downloads = forecast_issue.get("downloads", {})
    pdf_relative = downloads.get("india_pdf")
    pdf_path = (
        _public_asset(public_root, str(pdf_relative)) if pdf_relative else None
    )
    pdf_available = bool(pdf_path and pdf_path.is_file())
    pdf_checksum = sha256(pdf_path) if pdf_available and pdf_path else None
    declared_pdf_checksum = downloads.get("india_pdf_sha256")
    if declared_pdf_checksum and pdf_checksum != declared_pdf_checksum:
        raise ValueError(f"PDF checksum mismatch for {source_id}/{result['id']}")

    initialization = parse_datetime(str(result["initialization"]))
    published_at = str(forecast.get("generated_at") or result["initialization"])
    valid_through = str(forecast.get("weeks", [{}])[-1].get("valid_end", ""))
    ensemble_mean = source_id == MME_SOURCE_ID
    production = ensemble_mean or int(result["members"]) == PRODUCTION_MEMBERS
    limited_current = (
        source_id == PRIMARY_SOURCE_ID and result.get("limited_current") is True
    )
    member_class = (
        "ensemble_mean" if ensemble_mean else "production" if production else "limited"
    )
    if ensemble_mean:
        label = "Multi-model ensemble mean"
    elif not production:
        label = "Limited experiment"
    elif source_id == "era5":
        label = (
            "Delayed ERA5 reference"
            if initialization.weekday() in CADENCE_WEEKDAYS
            else "Ad-hoc ERA5 reference"
        )
    else:
        label = "Archived guidance"

    interactive_until = initialization + timedelta(days=365)
    pdf_until = initialization + timedelta(days=56)
    retained_interactive = forecast_path.is_file() and now <= interactive_until
    retained_pdf = pdf_available and (
        now <= pdf_until or (protected_reference and retained_interactive)
    )
    result.update(
        {
            "available_products": products,
            "capabilities": {
                "raw_fields": True,
                "anomalies": anomalies,
                "wind850_mean": "wind850_mean" in product_set,
                "wind850_anomaly": "wind850_anomaly" in product_set,
                "regional_probabilities": regional_available,
                "pdf": pdf_available,
            },
            "presentation": {
                "section": "archive",
                "label": label,
                "member_class": member_class,
            },
            "checksums": {
                "forecast_sha256": sha256(forecast_path),
                **(
                    {"regional_sha256": sha256(regional_path)}
                    if regional_available and regional_path
                    else {}
                ),
                **({"pdf_sha256": pdf_checksum} if pdf_checksum else {}),
            },
            "valid_through": valid_through,
            "published_at": published_at,
            **({"pdf": str(pdf_relative)} if retained_pdf and pdf_relative else {}),
            "archive": {
                "interactive_available": retained_interactive,
                "pdf_available": retained_pdf,
                "interactive_until": iso_z(interactive_until),
                "pdf_until": iso_z(pdf_until),
                "metadata": "indefinite",
            },
        }
    )
    complete = bool(
        (production or limited_current)
        and forecast_path.is_file()
        and retained_pdf
        and (not regional_relative or regional_available)
    )
    return result, complete


def _pointer(issue: dict[str, Any], source_id: str) -> dict[str, Any]:
    pointer = {
        "source_id": source_id,
        "issue_id": issue["id"],
        "initialization": issue["initialization"],
        "members": issue["members"],
        "forecast": issue["forecast"],
        "forecast_sha256": issue["checksums"]["forecast_sha256"],
        "valid_through": issue["valid_through"],
        "published_at": issue["published_at"],
        "available_products": issue["available_products"],
        "capabilities": issue["capabilities"],
    }
    if issue.get("regional_outlook"):
        pointer["regional_outlook"] = issue["regional_outlook"]
    if issue.get("pdf"):
        pointer["pdf"] = issue["pdf"]
    return pointer


def build_catalog(
    existing: dict[str, Any],
    public_root: Path,
    now: datetime,
) -> dict[str, Any]:
    """Return schema-v3 metadata while preserving unrelated viewer settings."""

    payload = deepcopy(existing)
    sources = payload.get("initial_condition_sources", [])
    source_ids = [source.get("id") for source in sources]
    if source_ids not in (
        ["gfs", "era5"],
        ["gfs", "era5", "ifs"],
        ["gfs", "era5", "ifs", "mme"],
    ):
        raise ValueError(
            "catalog sources must be ordered GFS, ERA5, then optional IFS and MME"
        )

    previous_reference = existing.get("latest_reference")
    protected = (
        (previous_reference.get("source_id"), str(previous_reference.get("issue_id")))
        if isinstance(previous_reference, dict)
        else None
    )
    complete_by_source: dict[str, list[dict[str, Any]]] = {
        source_id: [] for source_id in source_ids
    }
    for source in sources:
        source_id = str(source["id"])
        enriched: list[dict[str, Any]] = []
        for issue in source.get("issues", []):
            item, complete = enrich_issue(
                issue,
                source_id,
                public_root,
                now,
                protected_reference=(source_id, str(issue["id"])) == protected,
            )
            enriched.append(item)
            if complete:
                complete_by_source[source_id].append(item)
        enriched.sort(key=lambda item: item["id"], reverse=True)
        source["issues"] = enriched
        if complete_by_source[source_id]:
            source["default_issue"] = max(
                complete_by_source[source_id], key=lambda item: item["id"]
            )["id"]
        if source_id == "era5":
            source["availability"] = {
                "mode": "delayed_reference",
                "typical_lag_days": "5–7",
                "notice": "ERA5 is a delayed research reference, never live guidance.",
            }
        elif source_id == "ifs":
            source["availability"] = {
                "mode": "primary_experimental",
                "notice": (
                    "IFS initialization is the dashboard's primary experimental "
                    "guidance while the ocean skin-temperature SST proxy is evaluated."
                ),
            }

    if not complete_by_source.get(PRIMARY_SOURCE_ID):
        raise ValueError("no complete 100-member IFS issue; Current is unchanged")
    # Current guidance must sit on the published Wednesday/Thursday/Saturday/Sunday cadence, so an
    # ad-hoc off-cadence run never becomes the pointer that publication validation
    # then rejects.
    on_cadence = [
        (item, source_id)
        for source_id in CURRENT_SOURCE_IDS
        for item in complete_by_source.get(source_id, [])
        if parse_datetime(str(item["initialization"])).weekday() in CURRENT_WEEKDAYS
    ]
    if not on_cadence:
        raise ValueError(
            "no complete 100-member Wednesday/Thursday/Saturday/Sunday IFS issue; Current is unchanged"
        )
    current_issue, current_source_id = max(
        on_cadence,
        key=lambda pair: (pair[0]["id"], CURRENT_SOURCE_IDS.index(pair[1])),
    )
    current_issue["presentation"] = {
        "section": "current",
        "label": "Current guidance",
        "member_class": current_issue["presentation"]["member_class"],
    }
    reference_issue = (
        max(complete_by_source["era5"], key=lambda item: item["id"])
        if complete_by_source["era5"]
        else None
    )

    current = _pointer(current_issue, current_source_id)
    reference = _pointer(reference_issue, "era5") if reference_issue else None
    current_schedule_target = parse_datetime(
        str(current_issue["initialization"])
    ).replace(hour=TARGET_HOUR_UTC)
    next_expected = next_expected_update(current_schedule_target)
    stale_after = next_expected + timedelta(hours=12)
    last_successful_at = str(current_issue["published_at"])

    payload.update(
        {
            "schema_version": 3,
            "default_source": current_source_id,
            "generated_at": iso_z(now),
            "latest_successful_issue": current_issue["id"],
            "current": current,
            "latest_reference": reference,
            "publication": {
                "cadence_days_utc": ["Wednesday", "Thursday", "Saturday", "Sunday"],
                "target_time_utc": "12:00",
                "last_successful_at": last_successful_at,
                "next_expected_at": iso_z(next_expected),
            },
            "retention": {
                "interactive_days": 365,
                "pdf_days": 56,
                "metadata": "indefinite",
            },
            "operations": {
                "status": "on_schedule" if now <= stale_after else "stale",
                "last_successful_at": last_successful_at,
                "next_expected_at": iso_z(next_expected),
                "stale_after": iso_z(stale_after),
            },
            "cache": {
                "catalog": "no-store",
                "assets": "checksum-versioned",
            },
        }
    )
    if payload.get("global_viewer"):
        payload["global_viewer"].update(
            {
                "status": "dated_demo",
                "label": "Dated global demo — 28 July 2026",
                "automated": False,
            }
        )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--index",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "public/data/index.json",
    )
    parser.add_argument(
        "--public-root",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "public",
    )
    parser.add_argument(
        "--now",
        help="UTC ISO timestamp used for deterministic rehearsals and tests.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate derivation without modifying the catalog.",
    )
    args = parser.parse_args()
    now = parse_datetime(args.now) if args.now else datetime.now(UTC)
    existing = _load_json(args.index)
    payload = build_catalog(existing, args.public_root, now)
    if not args.check:
        write_json(args.index, payload)
        print(f"wrote schema-v3 catalog: {args.index}")
    else:
        print(
            "catalog valid: "
            f"current={payload['current']['issue_id']} "
            f"reference={payload.get('latest_reference', {}).get('issue_id', 'none')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
