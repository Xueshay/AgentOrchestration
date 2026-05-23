import pytest
from src.orchestrator.workflow import (
    Workflow, WorkflowStep, WorkflowManager, StepStatus,
)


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

    def test_depends_on_normalized(self):
        step = WorkflowStep("Task", lambda: None, depends_on=["  Build  ", "TEST"])
        assert step.depends_on == ["build", "test"]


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

    def test_fan_in_join_guard_constant(self):
        assert Workflow.FAN_IN_JOIN_GUARD is True


class TestFanInJoinFailurePreservation:
    """Regression tests for fan-in join failure preservation (Issue #3283)."""

    def test_failure_preserved_through_fan_in(self):
        """When upstream fails, downstream fan-in step is skipped."""
        mgr = WorkflowManager()
        wf = mgr.create_workflow("FanInTest")
        results = []

        wf.add_step(WorkflowStep("upstream_a", lambda: results.append("a")))
        wf.add_step(WorkflowStep(
            "upstream_b",
            lambda: (_ for _ in ()).throw(Exception("upstream_b failed")),
        ))
        wf.add_step(WorkflowStep(
            "fan_in_join",
            lambda: results.append("join"),
            depends_on=["upstream_a", "upstream_b"],
        ))

        success = mgr.execute_workflow(wf.id)
        assert not success
        assert wf.status == StepStatus.FAILED

        a = wf.get_step_by_name("upstream_a")
        b = wf.get_step_by_name("upstream_b")
        join = wf.get_step_by_name("fan_in_join")

        assert a.status == StepStatus.COMPLETED
        assert b.status == StepStatus.FAILED
        assert join.status == StepStatus.SKIPPED
        assert results == ["a"]

    def test_multiple_downstream_skipped_on_failure(self):
        """Failure cascades to ALL downstream steps depending on the failed step."""
        mgr = WorkflowManager()
        wf = mgr.create_workflow("CascadeTest")

        wf.add_step(WorkflowStep(
            "build",
            lambda: (_ for _ in ()).throw(Exception("build failed")),
        ))
        wf.add_step(WorkflowStep("test", lambda: None, depends_on=["build"]))
        wf.add_step(WorkflowStep("deploy", lambda: None, depends_on=["build"]))
        wf.add_step(WorkflowStep("notify", lambda: None, depends_on=["test"]))

        mgr.execute_workflow(wf.id)
        assert wf.status == StepStatus.FAILED
        assert wf.get_step_by_name("build").status == StepStatus.FAILED
        assert wf.get_step_by_name("test").status == StepStatus.SKIPPED
        assert wf.get_step_by_name("deploy").status == StepStatus.SKIPPED
        assert wf.get_step_by_name("notify").status == StepStatus.SKIPPED

    def test_all_succeed_when_no_failures(self):
        """Fan-in succeeds when all upstream steps succeed."""
        mgr = WorkflowManager()
        wf = mgr.create_workflow("SuccessTest")
        results = []

        wf.add_step(WorkflowStep("fetch", lambda: results.append("fetch")))
        wf.add_step(WorkflowStep("validate", lambda: results.append("validate")))
        wf.add_step(WorkflowStep(
            "process",
            lambda: results.append("process"),
            depends_on=["fetch", "validate"],
        ))

        success = mgr.execute_workflow(wf.id)
        assert success
        assert wf.status == StepStatus.COMPLETED
        assert wf.get_step_by_name("process").status == StepStatus.COMPLETED
        assert results == ["fetch", "validate", "process"]

    def test_missing_dependency_skips_step(self):
        """A step depending on a non-existent step is skipped."""
        mgr = WorkflowManager()
        wf = mgr.create_workflow("MissingDep")

        wf.add_step(WorkflowStep("step_a", lambda: None))
        wf.add_step(WorkflowStep(
            "orphan", lambda: None, depends_on=["nonexistent"]
        ))

        success = mgr.execute_workflow(wf.id)
        assert not success
        assert wf.get_step_by_name("orphan").status == StepStatus.SKIPPED

    def test_independent_branches_not_skipped(self):
        """Only dependent steps are skipped; independent branches continue."""
        mgr = WorkflowManager()
        wf = mgr.create_workflow("IndependentTest")
        results = []

        wf.add_step(WorkflowStep(
            "branch_a",
            lambda: (_ for _ in ()).throw(Exception("a failed")),
        ))
        wf.add_step(WorkflowStep("branch_a_child", lambda: None, depends_on=["branch_a"]))
        wf.add_step(WorkflowStep("branch_b", lambda: results.append("b")))
        wf.add_step(WorkflowStep(
            "fan_in",
            lambda: results.append("fan_in"),
            depends_on=["branch_a", "branch_b"],
        ))

        mgr.execute_workflow(wf.id)
        assert wf.status == StepStatus.FAILED
        assert wf.get_step_by_name("branch_b").status == StepStatus.COMPLETED
        assert wf.get_step_by_name("branch_a_child").status == StepStatus.SKIPPED
        assert wf.get_step_by_name("fan_in").status == StepStatus.SKIPPED
        assert results == ["b"]

    def test_skip_error_message_includes_failure_source(self):
        """Skipped steps record which dependency failed."""
        mgr = WorkflowManager()
        wf = mgr.create_workflow("ErrorMsgTest")

        wf.add_step(WorkflowStep(
            "init", lambda: (_ for _ in ()).throw(Exception("BOOM"))
        ))
        wf.add_step(WorkflowStep("next", lambda: None, depends_on=["init"]))

        mgr.execute_workflow(wf.id)
        step = wf.get_step_by_name("next")
        assert step.status == StepStatus.SKIPPED
        assert "init" in step.error
        assert "BOOM" in step.error

    def test_terminal_status_not_revived(self):
        """Steps in terminal state are not re-executed on subsequent runs."""
        mgr = WorkflowManager()
        wf = mgr.create_workflow("TerminalTest")
        results = []

        wf.add_step(WorkflowStep("task", lambda: results.append("once")))
        mgr.execute_workflow(wf.id)
        mgr.execute_workflow(wf.id)
        assert results == ["once"]


class TestTerminalStatus:
    def test_completed_is_terminal(self):
        assert StepStatus.COMPLETED.is_terminal

    def test_failed_is_terminal(self):
        assert StepStatus.FAILED.is_terminal

    def test_skipped_is_terminal(self):
        assert StepStatus.SKIPPED.is_terminal

    def test_pending_is_not_terminal(self):
        assert not StepStatus.PENDING.is_terminal

    def test_running_is_not_terminal(self):
        assert not StepStatus.RUNNING.is_terminal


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
