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
