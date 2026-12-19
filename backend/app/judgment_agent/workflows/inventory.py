"""离线示例：停产七天，无补货，每天消耗一百件。"""
from agno.workflow import Step, StepInput, StepOutput, Workflow
from agno.workflow.types import HumanReview
from pydantic import BaseModel, ConfigDict


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    stock: int


def check(step_input: StepInput) -> StepOutput:
    snapshot = Snapshot.model_validate(step_input.input)
    if snapshot.stock < 0:
        return StepOutput(content={"status": "BLOCKED"}, stop=True)
    return StepOutput(content=snapshot.model_dump())


def calculate(step_input: StepInput) -> StepOutput:
    stock = step_input.previous_step_content["stock"]
    return StepOutput(content={"status": "DRAFT", "stock_days": stock / 100,
                               "gap": max(0, 700 - stock), "source": "MOCK-001"})


def required(name, executor):
    return Step(name=name, executor=executor, max_retries=0, skip_on_failure=False,
                human_review=HumanReview(on_error="fail", on_reject="cancel"))


workflow = Workflow(name="Inventory", id="inventory", input_schema=Snapshot,
                    steps=[required("check", check), required("calculate", calculate)])
