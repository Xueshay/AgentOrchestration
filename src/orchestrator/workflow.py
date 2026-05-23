"""Workflow Manager — Defines and executes multi-step agent workflows."""

from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set
from uuid import uuid4


class StepStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"

    @property
    def is_terminal(self) -> bool:
        """Steps in terminal states must not be revived."""
        return self in (StepStatus.COMPLETED, StepStatus.FAILED, StepStatus.SKIPPED)


class WorkflowStep:
    DEPENDENCY_ID_FIELDS = {"name"}

    @staticmethod
    def _normalize_identifier(value: str) -> str:
        return value.strip().lower()

    def __init__(
        self,
        name: str,
        handler: Callable,
        retries: int = 0,
        timeout: int = 300,
        depends_on: Optional[List[str]] = None,
    ):
        self.id = str(uuid4())
        self.name = self._normalize_identifier(name)
        self.handler = handler
        self.retries = retries
        self.timeout = timeout
        self.depends_on: List[str] = [
            self._normalize_identifier(d) for d in (depends_on or [])
        ]
        self.status = StepStatus.PENDING
        self.result: Any = None
        self.error: Optional[str] = None


class Workflow:
    DEPENDENCY_ID_FIELDS = {"name"}
    FAN_IN_JOIN_GUARD = True

    @staticmethod
    def _normalize_identifier(value: str) -> str:
        return value.strip().lower()

    def __init__(self, name: str, description: str = ""):
        self.id = str(uuid4())
        self.name = self._normalize_identifier(name)
        self.description = description
        self.steps: List[WorkflowStep] = []
        self._step_map: Dict[str, WorkflowStep] = {}
        self._name_index: Dict[str, WorkflowStep] = {}
        self.status = StepStatus.PENDING

    def add_step(self, step: WorkflowStep) -> "Workflow":
        self.steps.append(step)
        self._step_map[step.id] = step
        self._name_index[step.name] = step
        return self

    def get_step(self, step_id: str) -> Optional[WorkflowStep]:
        return self._step_map.get(step_id)

    def get_step_by_name(self, name: str) -> Optional[WorkflowStep]:
        normalized = self._normalize_identifier(name)
        return self._name_index.get(normalized)

    def _dependencies_satisfied(self, step: WorkflowStep) -> bool:
        if not step.depends_on:
            return True
        for dep_name in step.depends_on:
            dep = self.get_step_by_name(dep_name)
            if dep is None:
                return False
            if dep.status == StepStatus.FAILED:
                return False
            if dep.status != StepStatus.COMPLETED:
                return False
        return True

    def _propagate_failure_through_joins(
        self, failed_step: WorkflowStep
    ) -> None:
        for step in self.steps:
            if step.status == StepStatus.PENDING:
                if failed_step.name in step.depends_on:
                    step.status = StepStatus.SKIPPED
                    step.error = (
                        f"Skipped: dependency '{failed_step.name}' failed — "
                        f"{failed_step.error}"
                    )


class WorkflowManager:
    def __init__(self):
        self._workflows: Dict[str, Workflow] = {}

    def create_workflow(self, name: str, description: str = "") -> Workflow:
        workflow = Workflow(name, description)
        self._workflows[workflow.id] = workflow
        return workflow

    def get_workflow(self, workflow_id: str) -> Optional[Workflow]:
        return self._workflows.get(workflow_id)

    def list_workflows(self) -> List[Workflow]:
        return list(self._workflows.values())

    def delete_workflow(self, workflow_id: str) -> bool:
        return self._workflows.pop(workflow_id, None) is not None

    def execute_workflow(self, workflow_id: str) -> bool:
        workflow = self._workflows.get(workflow_id)
        if not workflow:
            return False

        workflow.status = StepStatus.RUNNING
        failed = False

        for step in workflow.steps:
            if step.status.is_terminal:
                continue

            if not workflow._dependencies_satisfied(step):
                step.status = StepStatus.SKIPPED
                step.error = (
                    "Skipped: fan-in join dependency not satisfied"
                )
                failed = True
                continue

            step.status = StepStatus.RUNNING
            try:
                result = step.handler()
                step.result = result
                step.status = StepStatus.COMPLETED
            except Exception as e:
                step.error = str(e)
                step.status = StepStatus.FAILED
                workflow._propagate_failure_through_joins(step)
                failed = True

        workflow.status = StepStatus.FAILED if failed else StepStatus.COMPLETED
        return not failed
