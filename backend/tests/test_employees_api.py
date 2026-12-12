from datetime import date

from app.extensions import db
from app.models import Employee, Pod


def create_pod(name="Pod Alpha"):
    pod = Pod(name=name)
    db.session.add(pod)
    db.session.commit()
    return pod


def employee_payload(pod_id, **overrides):
    data = {
        "employee_code": "EMP001",
        "full_name": "Aarav Sharma",
        "email": "aarav@example.com",
        "role_title": "EXEC",
        "pod_id": pod_id,
        "weekly_off_type": "FIXED",
        "fixed_weekly_offs": ["SUN"],
        "required_weekly_offs_per_week": 1,
        "preferred_weekly_offs": ["SUN"],
        "preferred_shift": "GENERAL",
        "max_daily_workload": 1.0,
        "preferred_max_brands_per_day": 2,
        "is_rosterable": True,
        "is_active": True,
        "joined_on": "2026-01-01",
        "relieved_on": None,
    }
    data.update(overrides)
    return data


def test_list_employees_empty(client):
    response = client.get("/api/v1/employees")
    assert response.status_code == 200
    assert response.get_json()["data"] == []


def test_create_employee(client):
    pod = create_pod()
    response = client.post(
        "/api/v1/employees",
        json=employee_payload(pod.id),
    )
    assert response.status_code == 201
    data = response.get_json()["data"]
    assert data["full_name"] == "Aarav Sharma"
    assert data["pod_name"] == pod.name
    assert data["is_active"] is True


def test_create_employee_rejects_invalid_pod(client):
    response = client.post(
        "/api/v1/employees",
        json=employee_payload(9999),
    )
    assert response.status_code == 400


def test_create_employee_rejects_invalid_weekday(client):
    pod = create_pod()
    response = client.post(
        "/api/v1/employees",
        json=employee_payload(pod.id, fixed_weekly_offs=["FUNDAY"]),
    )
    assert response.status_code == 400


def test_create_employee_rejects_malformed_weekday_value(client):
    pod = create_pod()
    response = client.post(
        "/api/v1/employees",
        json=employee_payload(pod.id, fixed_weekly_offs=[["SUN"]]),
    )
    assert response.status_code == 400


def test_create_employee_rejects_duplicate_code_or_email(client):
    pod = create_pod()
    payload = employee_payload(pod.id)
    assert client.post("/api/v1/employees", json=payload).status_code == 201

    duplicate_code = employee_payload(
        pod.id, email="different@example.com"
    )
    assert client.post(
        "/api/v1/employees", json=duplicate_code
    ).status_code == 409

    duplicate_email = employee_payload(
        pod.id, employee_code="EMP002"
    )
    assert client.post(
        "/api/v1/employees", json=duplicate_email
    ).status_code == 409


def test_update_employee(client):
    pod = create_pod()
    employee = Employee(**{
        key: value
        for key, value in employee_payload(pod.id).items()
        if key not in ("joined_on", "relieved_on")
    }, joined_on=date(2026, 1, 1))
    db.session.add(employee)
    db.session.commit()

    response = client.patch(
        f"/api/v1/employees/{employee.id}",
        json={"full_name": "Aarav Updated", "preferred_shift": "MORNING"},
    )
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["full_name"] == "Aarav Updated"
    assert data["preferred_shift"] == "MORNING"


def test_update_employee_can_deactivate(client):
    pod = create_pod()
    employee = Employee(
        **{
            key: value
            for key, value in employee_payload(pod.id).items()
            if key not in ("joined_on", "relieved_on")
        },
        joined_on=date(2026, 1, 1),
    )
    db.session.add(employee)
    db.session.commit()

    response = client.patch(
        f"/api/v1/employees/{employee.id}",
        json={"is_active": False},
    )
    assert response.status_code == 200
    assert response.get_json()["data"]["is_active"] is False


def test_update_employee_not_found(client):
    response = client.patch(
        "/api/v1/employees/9999",
        json={"full_name": "Unknown"},
    )
    assert response.status_code == 404


def test_create_employee_rejects_invalid_workload(client):
    pod = create_pod()
    response = client.post(
        "/api/v1/employees",
        json=employee_payload(pod.id, max_daily_workload=2.0),
    )
    assert response.status_code == 400


def test_create_employee_rejects_invalid_dates(client):
    pod = create_pod()
    response = client.post(
        "/api/v1/employees",
        json=employee_payload(pod.id, joined_on="not-a-date"),
    )
    assert response.status_code == 400


def test_assigned_pod_lead_cannot_change_role_or_pod(client):
    pod = create_pod()
    other_pod = create_pod("Pod Beta")

    lead = Employee(
        **{
            key: value
            for key, value in employee_payload(
                pod.id,
                employee_code="LEAD01",
                email="lead@example.com",
                role_title="POD_LEAD",
            ).items()
            if key not in ("joined_on", "relieved_on")
        },
        joined_on=date(2026, 1, 1),
    )
    db.session.add(lead)
    db.session.commit()

    pod.pod_lead_id = lead.id
    db.session.commit()

    role_response = client.patch(
        f"/api/v1/employees/{lead.id}",
        json={"role_title": "EXEC"},
    )
    assert role_response.status_code == 400

    pod_response = client.patch(
        f"/api/v1/employees/{lead.id}",
        json={"pod_id": other_pod.id},
    )
    assert pod_response.status_code == 400
