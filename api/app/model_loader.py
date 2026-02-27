import random

class ModelManager:
    def __init__(self):
        self.model = None
        self.model_version: str | None = None
        self.model_name: str = "unknown"

    def load_from_file(self, model_path: str = None):
        self.model = "dummy"
        self.model_name = "dummy_model"
        self.model_version = "0.1.0"
        print("✅ Dummy model loaded")

    def predict(self, home_team: str, away_team: str) -> dict:
        if self.model is None:
            raise RuntimeError("Model not loaded")

        # Generate 3 random numbers and normalize to sum to 100%
        raw = [random.random() for _ in range(3)]
        total = sum(raw)
        home_win = round(raw[0] / total * 100, 2)
        draw = round(raw[1] / total * 100, 2)
        away_win = round(100 - home_win - draw, 2)

        return {
            "home_win": home_win,
            "draw": draw,
            "away_win": away_win,
        }


model_manager = ModelManager()