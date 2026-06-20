def test_predict_success(client):
    payload = {"scorer": "Cristiano Ronaldo", "team": "Portugal"}
    response = client.post("/predict", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["scorer"] == "Cristiano Ronaldo"
    assert data["team"] == "Portugal"
    assert "predicted_label" in data
    assert "confidence" in data
    assert "probabilities" in data
    assert "prediction_id" in data


def test_predict_persists_model_version(client, mock_model):
    mock_model.model_version = "file-local"
    response = client.post(
        "/predict",
        json={"scorer": "Cristiano Ronaldo", "team": "Portugal"},
    )
    assert response.status_code == 200
    assert response.json()["model_version"] == "file-local"


def test_predict_blank_scorer_returns_400(client):
    payload = {"scorer": "   ", "team": "Portugal"}
    response = client.post("/predict", json=payload)
    assert response.status_code == 400


def test_predict_blank_team_returns_400(client):
    payload = {"scorer": "Cristiano Ronaldo", "team": "   "}
    response = client.post("/predict", json=payload)
    assert response.status_code == 400


def test_predict_missing_scorer_returns_422(client):
    response = client.post("/predict", json={"team": "Portugal"})
    assert response.status_code == 422


def test_predict_missing_team_returns_422(client):
    response = client.post("/predict", json={"scorer": "Cristiano Ronaldo"})
    assert response.status_code == 422


def test_predict_with_opponent(client):
    payload = {"scorer": "Cristiano Ronaldo", "team": "Portugal", "opponent": "Spain"}
    response = client.post("/predict", json=payload)
    assert response.status_code == 200


def test_predict_default_source_is_webapp(client):
    payload = {"scorer": "Cristiano Ronaldo", "team": "Portugal"}
    response = client.post("/predict", json=payload)
    assert response.status_code == 200


def test_batch_predict_persists_model_version(client, mock_model):
    import io

    mock_model.model_version = "3"
    csv_content = "scorer,team,opponent\nCristiano Ronaldo,Portugal,Spain\n"
    response = client.post(
        "/batch_predict",
        files={"file": ("batch.csv", io.BytesIO(csv_content.encode()), "text/csv")},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["successful"] == 1
    assert data["predictions"][0]["model_version"] == "3"


def test_model_info_endpoint(client):
    response = client.get("/model/info")
    assert response.status_code == 200
    data = response.json()
    assert "model_name" in data
    assert "model_version" in data
    assert "known_scorers_count" in data
    assert "known_teams_count" in data


def test_batch_predict_valid_csv_returns_200_with_predictions(client):
    import io

    csv_content = "scorer,team,opponent\nCristiano Ronaldo,Portugal,Spain\nLionel Messi,Argentina,Brazil\n"
    response = client.post(
        "/batch_predict",
        files={"file": ("batch.csv", io.BytesIO(csv_content.encode()), "text/csv")},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert data["successful"] == 2
    assert data["failed"] == 0
    assert len(data["predictions"]) == 2
    first = data["predictions"][0]
    assert "scorer" in first
    assert "team" in first
    assert "predicted_label" in first
    assert "confidence" in first
    assert "prediction_id" in first


def test_batch_predict_missing_columns_returns_400(client):
    import io

    csv_content = "name,country\nCristiano Ronaldo,Portugal\n"
    response = client.post(
        "/batch_predict",
        files={"file": ("bad.csv", io.BytesIO(csv_content.encode()), "text/csv")},
    )
    assert response.status_code == 400
    detail = response.json()["detail"].lower()
    assert "scorer" in detail or "columns" in detail


def test_history_date_filter_returns_filtered_records(client, mock_db):
    from types import SimpleNamespace
    from datetime import datetime

    fake = SimpleNamespace(
        id=1,
        scorer_name="Cristiano Ronaldo",
        team_name="Portugal",
        predicted_label="Late (61-90 min)",
        predicted_class=2,
        confidence=0.45,
        probabilities={"Early (0-30)": 0.2, "Mid (31-60)": 0.2, "Late (61-90)": 0.45, "Extra Time (90+)": 0.15},
        model_version="1",
        source="webapp",
        status="success",
        created_at=datetime(2026, 6, 1, 12, 0, 0),
    )
    (
        mock_db.query.return_value
        .order_by.return_value
        .filter.return_value
        .filter.return_value
        .limit.return_value.all.return_value
    ) = [fake]

    response = client.get(
        "/predict/history?start_date=2026-06-01T00:00:00&end_date=2026-06-30T00:00:00"
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["scorer"] == "Cristiano Ronaldo"
    assert data[0]["team"] == "Portugal"


def test_history_scorer_filter_returns_matching_records(client, mock_db):
    from types import SimpleNamespace
    from datetime import datetime

    fake = SimpleNamespace(
        id=2,
        scorer_name="Lionel Messi",
        team_name="Argentina",
        predicted_label="Mid (31-60 min)",
        predicted_class=1,
        confidence=0.55,
        probabilities={"Early (0-30)": 0.1, "Mid (31-60)": 0.55, "Late (61-90)": 0.2, "Extra Time (90+)": 0.15},
        model_version="1",
        source="webapp",
        status="success",
        created_at=datetime(2026, 6, 2, 10, 0, 0),
    )
    (
        mock_db.query.return_value
        .order_by.return_value
        .filter.return_value
        .limit.return_value.all.return_value
    ) = [fake]

    response = client.get("/predict/history?scorer=Messi")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["scorer"] == "Lionel Messi"
