"""Default rule catalogue and safe database seeding."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.security import DetectionRule


DEFAULT_SECURITY_RULES: tuple[dict, ...] = (
    {
        "id": "ssh-brute-force",
        "rule_name": "SSH brute force",
        "rule_type": "threshold",
        "description": "Repeated failed SSH authentication from one source address.",
        "enabled": True,
        "threshold": 5,
        "time_window_seconds": 300,
        "sustained_seconds": None,
        "severity": "high",
        "recommended_action": (
            "Review the affected account and SSH logs, verify whether the address is "
            "expected, and restrict SSH exposure if it is not required."
        ),
        "rule_config": {"event_types": ["ssh_auth_failed"], "group_by": "source_ip"},
    },
    {
        "id": "suspicious-port-scan",
        "rule_name": "Suspicious port scanning",
        "rule_type": "distinct_threshold",
        "description": "One source reaches multiple distinct destination ports in UFW evidence.",
        "enabled": True,
        "threshold": 10,
        "time_window_seconds": 60,
        "sustained_seconds": None,
        "severity": "medium",
        "recommended_action": (
            "Review the UFW evidence and exposed services. Treat the source as suspicious, "
            "not confirmed malicious, until corroborated."
        ),
        "rule_config": {
            "event_types": ["firewall_block"],
            "group_by": "source_ip",
            "distinct_by": "destination_port",
        },
    },
    {
        "id": "mikrotik-login-brute-force",
        "rule_name": "MikroTik login brute force",
        "rule_type": "threshold",
        "description": "Repeated RouterOS management login failures from one source address.",
        "enabled": True,
        "threshold": 5,
        "time_window_seconds": 300,
        "sustained_seconds": None,
        "severity": "high",
        "recommended_action": (
            "Verify whether the source is an authorized administrator, review RouterOS "
            "management exposure, and restrict access through the approved network procedure."
        ),
        "rule_config": {
            "event_types": ["mikrotik_auth_failed"],
            "group_by": "source_ip",
        },
    },
    {
        "id": "mikrotik-port-scan",
        "rule_name": "MikroTik port scan",
        "rule_type": "distinct_threshold",
        "description": "One source reaches multiple distinct ports in logged RouterOS drop evidence.",
        "enabled": True,
        "threshold": 10,
        "time_window_seconds": 60,
        "sustained_seconds": None,
        "severity": "medium",
        "recommended_action": (
            "Review the RouterOS firewall evidence and exposed services, confirm the source "
            "is not an authorized scanner, and apply a reviewed temporary control if needed."
        ),
        "rule_config": {
            "event_types": ["mikrotik_firewall_drop"],
            "group_by": "source_ip",
            "distinct_by": "destination_port",
        },
    },
    {
        "id": "mikrotik-firewall-flood",
        "rule_name": "MikroTik firewall drop flood",
        "rule_type": "threshold",
        "description": "RouterOS logs a high rate of dropped connections from one source.",
        "enabled": True,
        "threshold": 100,
        "time_window_seconds": 60,
        "sustained_seconds": None,
        "severity": "high",
        "recommended_action": (
            "Validate traffic volume and router resource usage, preserve the firewall evidence, "
            "and use approved rate limiting only after confirming the traffic is unwanted."
        ),
        "rule_config": {
            "event_types": ["mikrotik_firewall_drop"],
            "group_by": "source_ip",
        },
    },
    {
        "id": "abnormal-cpu-usage",
        "rule_name": "Sustained abnormal CPU usage",
        "rule_type": "sustained_threshold",
        "description": "Host CPU remains above the configured percentage for a sustained period.",
        "enabled": True,
        "threshold": 90,
        "time_window_seconds": 300,
        "sustained_seconds": 300,
        "severity": "medium",
        "recommended_action": (
            "Inspect the top processes and workload history. High CPU alone is not evidence "
            "of malware; confirm whether the workload is expected."
        ),
        "rule_config": {"metric": "cpu_percent"},
    },
    {
        "id": "suspicious-authentication",
        "rule_name": "Suspicious authentication",
        "rule_type": "authentication_sequence",
        "description": "Root attempts or a successful SSH login following repeated failures.",
        "enabled": True,
        "threshold": 3,
        "time_window_seconds": 300,
        "sustained_seconds": None,
        "severity": "high",
        "recommended_action": (
            "Confirm the account owner and source address, review session activity, and rotate "
            "credentials if the login cannot be explained."
        ),
        "rule_config": {
            "failure_event": "ssh_auth_failed",
            "success_event": "ssh_auth_success",
            "root_user": "root",
        },
    },
    {
        "id": "critical-service-failure",
        "rule_name": "Critical service failure",
        "rule_type": "state_change",
        "description": "An installed monitored service unexpectedly becomes inactive.",
        "enabled": True,
        "threshold": 1,
        "time_window_seconds": 60,
        "sustained_seconds": None,
        "severity": "medium",
        "recommended_action": (
            "Review the service journal and configuration, confirm whether maintenance was "
            "planned, then restore the service through the normal administration process."
        ),
        "rule_config": {
            "event_types": ["service_inactive"],
            "use_event_severity": True,
        },
    },
    {
        "id": "firewall-configuration-change",
        "rule_name": "Firewall configuration change",
        "rule_type": "state_change",
        "description": "A readable UFW ruleset changed after a trusted baseline was established.",
        "enabled": True,
        "threshold": 1,
        "time_window_seconds": 60,
        "sustained_seconds": None,
        "severity": "high",
        "recommended_action": (
            "Compare the current UFW rules with the approved configuration and identify the "
            "administrator or deployment that made the change."
        ),
        "rule_config": {"event_types": ["firewall_config_changed"]},
    },
    {
        "id": "sudo-auth-failure",
        "rule_name": "Repeated sudo authentication failures",
        "rule_type": "threshold",
        "description": "Multiple sudo authentication failures occur in a short period.",
        "enabled": True,
        "threshold": 3,
        "time_window_seconds": 120,
        "sustained_seconds": None,
        "severity": "high",
        "recommended_action": "Review the local user session and sudo journal entries.",
        "rule_config": {"event_types": ["sudo_auth_failure"], "group_by": "username"},
    },
    {
        "id": "sensitive-web-path-scan",
        "rule_name": "Sensitive web path probing",
        "rule_type": "threshold",
        "description": "Repeated requests target common sensitive application paths.",
        "enabled": True,
        "threshold": 3,
        "time_window_seconds": 60,
        "sustained_seconds": None,
        "severity": "high",
        "recommended_action": "Review web access logs and confirm sensitive files are not exposed.",
        "rule_config": {"event_types": ["sensitive_path_probe"], "group_by": "source_ip"},
    },
)


def seed_detection_rules(db: Session) -> None:
    existing = set(db.scalars(select(DetectionRule.id)).all())
    changed = False
    for definition in DEFAULT_SECURITY_RULES:
        if definition["id"] in existing:
            continue
        db.add(DetectionRule(**definition, sync_status="unknown"))
        changed = True
    if changed:
        db.commit()
