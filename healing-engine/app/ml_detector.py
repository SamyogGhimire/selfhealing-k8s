import pathlib

import joblib
import numpy as np

from . import features

MODEL_PATH = pathlib.Path(__file__).resolve().parent.parent / "models" / "iforest.joblib"


class MLDetector:
    """Isolation Forest over per-service metric vectors, trained on normal traffic.

    Scores each service. The forest only nominates a service for diagnosis; the
    threshold rules must also show the service is near its limits (see
    features.ml_flagged), so a statistical blip alone cannot trigger an action.
    """

    def __init__(self, path: pathlib.Path = MODEL_PATH):
        self.path = path
        self.model = None
        self.columns = features.VECTOR_COLUMNS
        if path.exists():
            bundle = joblib.load(path)
            self.model = bundle["model"]
            self.columns = bundle["columns"]

    @property
    def available(self) -> bool:
        return self.model is not None

    def annotate(self, snaps: dict) -> dict:
        if not self.available:
            return snaps
        for snap in snaps.values():
            vector = np.array([features.to_vector(snap)])
            snap["ml_score"] = round(float(self.model.decision_function(vector)[0]), 4)
            snap["ml_outlier"] = bool(self.model.predict(vector)[0] == -1)
        return snaps


def save(model, path: pathlib.Path = MODEL_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "columns": features.VECTOR_COLUMNS}, path)
