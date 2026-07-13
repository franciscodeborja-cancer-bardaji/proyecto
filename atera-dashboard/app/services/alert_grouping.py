from collections import defaultdict
from hashlib import sha256

from app.schemas import Alert, GroupedAlert, Severity


SEVERITY_RANK: dict[str, int] = {
    "unknown": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


def max_severity(values: list[str]) -> Severity:
    value = max(values, key=lambda item: SEVERITY_RANK.get(item, 0), default="unknown")
    return value if value in SEVERITY_RANK else "unknown"


def make_grouped_key(company_id: str, device_name: str, alert_type: str) -> str:
    raw = "\x1f".join((company_id.strip(), device_name.strip(), alert_type.strip()))
    return sha256(raw.encode("utf-8")).hexdigest()


def group_alerts(
    alerts: list[Alert], review_states: dict[str, object] | None = None
) -> list[GroupedAlert]:
    grouped: dict[tuple[str, str, str], list[Alert]] = defaultdict(list)
    for alert in alerts:
        grouped[(alert.company_id, alert.device_name, alert.alert_type)].append(alert)

    result: list[GroupedAlert] = []
    for (_, _, _), items in grouped.items():
        sorted_items = sorted(items, key=lambda alert: alert.last_seen_at or alert.created_at)
        open_count = sum(1 for alert in items if alert.status == "open")
        first = sorted_items[0]
        last = sorted_items[-1]
        grouped_key = make_grouped_key(first.company_id, first.device_name, first.alert_type)
        review = (review_states or {}).get(grouped_key)
        result.append(
            GroupedAlert(
                grouped_key=grouped_key,
                company_id=first.company_id,
                company_name=first.company_name,
                device_name=first.device_name,
                alert_type=first.alert_type,
                severity_max=max_severity([alert.severity for alert in items]),
                count=len(items),
                first_seen=first.created_at,
                last_seen=last.last_seen_at or last.created_at,
                status="open" if open_count else "resolved",
                review_status=getattr(review, "review_status", "nueva"),
                internal_note=getattr(review, "internal_note", None),
                client_note=getattr(review, "client_note", None),
            )
        )

    return sorted(
        result,
        key=lambda group: (SEVERITY_RANK.get(group.severity_max, 0), group.last_seen),
        reverse=True,
    )
