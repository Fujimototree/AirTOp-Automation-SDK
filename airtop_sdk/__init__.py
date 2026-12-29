"""AirTOp Automation SDK. Importing does not read machine settings or launch AirTOp."""

from .core import Bridge, Table
from .evaluation import EvaluationService
from .experiments import ExperimentService
from .modeling import ModelingService
from .procedures import ProcedureService
from .traffic import TrafficService


__all__ = [
    "AirTOp",
    "Bridge",
    "Table",
    "ModelingService",
    "TrafficService",
    "EvaluationService",
    "ExperimentService",
    "ProcedureService",
]


class AirTOp:
    """All services share one configuration, job root and revision history."""

    def __init__(self, config):
        self.bridge = Bridge(config)
        self.models = ModelingService(self.bridge)
        self.procedures = ProcedureService(self.bridge)
        self.traffic = TrafficService(self.bridge)
        self.evaluation = EvaluationService(self.bridge)
        self.experiments = ExperimentService(self.bridge)

    def project(self, project_id):
        from .project import Project

        return Project(self, project_id)

    def import_project(self, source, *, version, label):
        from .project import import_project

        return import_project(self, source, version=version, label=label)
