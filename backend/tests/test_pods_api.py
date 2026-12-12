def test_list_pods_empty(client):
    response = client.get("/api/v1/pods")

    assert response.status_code == 200
    assert response.get_json()["data"] == []


def test_create_pod(client):
    response = client.post(
        "/api/v1/pods",
        json={"name": "Pod Alpha", "description": "Retail operations"},
    )

    assert response.status_code == 201
    data = response.get_json()["data"]

    assert data["name"] == "Pod Alpha"
    assert data["description"] == "Retail operations"
    assert data["pod_lead_id"] is None
    assert data["employee_count"] == 0
    assert data["brand_count"] == 0


def test_create_duplicate_pod_rejected(client):
    client.post("/api/v1/pods", json={"name": "Pod Alpha"})

    response = client.post("/api/v1/pods", json={"name": "Pod Alpha"})

    assert response.status_code == 409


def test_create_pod_requires_name(client):
    response = client.post("/api/v1/pods", json={"description": "No name"})

    assert response.status_code == 400


def test_update_pod(client):
    created = client.post("/api/v1/pods", json={"name": "Pod Alpha"})
    pod_id = created.get_json()["data"]["id"]

    response = client.patch(
        f"/api/v1/pods/{pod_id}",
        json={"name": "Pod Beta", "description": "Updated description"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["name"] == "Pod Beta"
    assert response.get_json()["data"]["description"] == "Updated description"


def test_update_pod_not_found(client):
    response = client.patch("/api/v1/pods/999", json={"name": "Missing"})

    assert response.status_code == 404


def test_update_pod_rejects_non_pod_lead(client, db_session):
    from datetime import date

    from app.models import Employee, Pod

    pod = Pod(name="Pod Alpha")
    db_session.add(pod)
    db_session.flush()

    employee = Employee(
        employee_code="EMP-001",
        full_name="Ananya Nair",
        email="ananya@test.local",
        role_title="EXEC",
        pod_id=pod.id,
        joined_on=date(2026, 1, 1),
    )
    db_session.add(employee)
    db_session.commit()

    response = client.patch(
        f"/api/v1/pods/{pod.id}",
        json={"pod_lead_id": employee.id},
    )

    assert response.status_code == 400
