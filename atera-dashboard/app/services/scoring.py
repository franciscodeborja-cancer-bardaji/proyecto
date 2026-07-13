from app.schemas import CompanyStatus, Device


def calculate_priority_score(
    critical_alerts: int,
    high_alerts: int,
    medium_alerts: int,
    low_alerts: int,
    pending_reboots: int,
    pending_patches: int,
    has_affected_servers: bool,
) -> int:
    patch_score = min(pending_patches, 20)
    score = (
        critical_alerts * 10
        + high_alerts * 5
        + medium_alerts * 2
        + low_alerts
        + pending_reboots * 4
        + patch_score
    )
    if has_affected_servers:
        score += 10
    return score


def status_from_score(score: int) -> CompanyStatus:
    if score >= 40:
        return "critico"
    if score >= 12:
        return "atencion"
    return "correcto"


def has_affected_servers(devices: list[Device]) -> bool:
    return any(device.device_type == "server" and device.open_alerts > 0 for device in devices)
