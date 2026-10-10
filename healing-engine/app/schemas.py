from pydantic import BaseModel

from . import config


class SimulateRequest(BaseModel):
    fault_type: str
    target: str

    def validate_choice(self):
        if self.fault_type not in config.FAULT_TYPES:
            raise ValueError(f"fault_type must be one of {config.FAULT_TYPES}")
        if self.target not in config.SERVICES:
            raise ValueError(f"target must be one of {config.SERVICES}")
        if self.fault_type == "dep_down" and self.target != "dbsvc":
            raise ValueError("dep_down is only valid on target=dbsvc")


class ClearRequest(BaseModel):
    target: str


class PolicyRequest(BaseModel):
    active: str
