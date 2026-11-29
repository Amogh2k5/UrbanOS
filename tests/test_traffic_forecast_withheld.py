"""The traffic forecast: labelled when on, produces nothing when off."""
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.app.mobility.traffic import predictor
from backend.app.mobility.traffic.agent import TrafficAgentState, load_predictions

SERVICE = "backend.app.mobility.traffic.prediction_service.get_traffic_prediction_service"


@pytest.fixture
def switched_off(monkeypatch):
    monkeypatch.setattr(predictor, "FORECAST_ENABLED", False)


def test_endpoint_can_be_switched_off_without_starting_the_service(switched_off):
    from backend.app.main import _build_app

    client = TestClient(_build_app())
    with patch("backend.app.main.get_traffic_prediction_service") as service:
        response = client.get("/api/traffic/predict")

    assert response.status_code == 503
    assert response.json()["detail"] == {
        "message": predictor.FORECAST_WITHHELD_REASON,
        "reason": "forecast_withheld",
    }
    service.assert_not_called()


def test_agent_loads_no_predictions_when_switched_off(switched_off):
    with patch(SERVICE) as service:
        state = load_predictions(TrafficAgentState())

    assert state.predictions_df is None
    assert predictor.FORECAST_WITHHELD_REASON in state.warnings
    service.assert_not_called()


def test_reports_that_use_the_forecast_carry_the_warning(monkeypatch):
    monkeypatch.setattr(predictor, "FORECAST_ENABLED", True)
    service = MagicMock()
    service.get_bundle.return_value = None
    with patch(SERVICE, return_value=service), \
         patch("backend.app.mobility.traffic.agent._PREDICTIONS_PATH") as fallback:
        fallback.exists.return_value = False
        state = load_predictions(TrafficAgentState())

    assert predictor.FORECAST_WARNING in state.warnings
