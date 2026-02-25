import random

class ModelManager:
    def __init__(self):
        self.model = None
        self.model_version: str | None = None
        self.model_name: str = "unknown"


    def load_from_file(self, model_path: str = None):
        self.model = "Dummy"
        self.model_version: "1"
        self.model_name: "Dummy model"
        print("model loaded")
    

    def predict(self, feature: list) -> float:
        if self.model is None:
            raise RuntimeError("Model not loaded")
        return(round(random.uniform(0, 1), 4))



model_manager = ModelManager()