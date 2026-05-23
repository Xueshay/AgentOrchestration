import pytest
from src.orchestrator.workflow import Workflow, WorkflowStep, WorkflowManager, StepStatus


class TestWorkflowStepNormalization:
    """Regression tests for dependency identifier normalization (Issue #2407)."""

    def test_step_name_lowercased(self):
        step = WorkflowStep("MyStep", lambda: None)
        assert step.name == "mystep"

    def test_step_name_stripped(self):
        step = WorkflowStep("  Build  ", lambda: None)
        assert step.name == "build"

    def test_step_name_mixed_case(self):
        step = WorkflowStep("DeployToProduction", lambda: None)
        assert step.name == "deploytoproduction"

    def test_dependency_id_fields_constant(self):
        assert "name" in WorkflowStep.DEPENDENCY_ID_FIELDS


class TestWorkflowNormalization:
    def test_workflow_name_lowercased(self):
        wf = Workflow("Data Pipeline")
        assert wf.name == "data pipeline"

    def test_workflow_name_stripped(self):
        wf = Workflow("  ML Training  ")
        assert wf.name == "ml training"

    def test_case_insensitive_step_lookup_by_name(self):
        wf = Workflow("test")
        step1 = WorkflowStep("Build", lambda: None)
        step2 = WorkflowStep("Test", lambda: None)
        wf.add_step(step1)
        wf.add_step(step2)
        assert wf.get_step_by_name("build") is not None
        assert wf.get_step_by_name("BUILD") is not None
        assert wf.get_step_by_name("  build  ") is not None
        assert wf.get_step_by_name("test") is not None
        assert wf.get_step_by_name("non-existent") is None

    def test_duplicate_step_name_overwrites(self):
        wf = Workflow("test")
        step_a = WorkflowStep("Task", lambda: 1)
        step_b = WorkflowStep("TASK", lambda: 2)
        wf.add_step(step_a)
        wf.add_step(step_b)
        assert wf.get_step_by_name("task") is step_b

    def test_name_index_populated_on_add_step(self):
        wf = Workflow("wf")
        step = WorkflowStep("Validate", lambda: None)
        wf.add_step(step)
        assert wf.get_step_by_name("validate") is step
        assert wf.get_step_by_name("VALIDATE") is step

    def test_dependency_id_fields_constant(self):
        assert "name" in Workflow.DEPENDENCY_ID_FIELDS


class TestWorkflowManagerRegression:
    def test_create_and_retrieve(self):
        mgr = WorkflowManager()
        wf = mgr.create_workflow("My Pipeline")
        retrieved = mgr.get_workflow(wf.id)
        assert retrieved is not None
        assert retrieved.name == "my pipeline"

    def test_execute_workflow_with_normalized_steps(self):
        mgr = WorkflowManager()
        wf = mgr.create_workflow("Test WF")
        results = []
        wf.add_step(WorkflowStep("StepOne", lambda: results.append("one")))
        wf.add_step(WorkflowStep("StepTwo", lambda: results.append("two")))
        assert mgr.execute_workflow(wf.id)
        assert results == ["one", "two"]
        assert wf.status == StepStatus.COMPLETED

    def test_execute_workflow_nonexistent(self):
        mgr = WorkflowManager()
        assert mgr.execute_workflow("nonexistent") is False
