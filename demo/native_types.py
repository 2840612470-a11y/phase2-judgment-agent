"""Agno 3.3.5 原生八种步骤示例。只做整数运算，不依赖 V5、数据库或模型服务。

在仓库根执行 backend/.venv/Scripts/python.exe -B demo/native_types.py -13 8 0
先看 build_demo() 的对象树，再看各函数如何通过 StepInput 读取数据。
"""
import argparse
import asyncio

from agno.agent import Agent
from agno.run.base import RunStatus
from agno.team import Team
from agno.workflow import (
    Condition, HumanReview, Loop, Parallel, Router, Step, StepInput, StepOutput, Steps, Workflow,
)
from agno.workflow.types import StepType


def build_demo() -> Workflow:
    # 同一组步骤可以直接作为子流程使用。子流程有自己的输入和运行结果。
    subflow = Workflow(
        name="子流程",
        steps=[Step(name="生成摘要", executor=summary)],
        telemetry=False,
    )
    return Workflow(
        name="整数分析",
        telemetry=False,
        steps=[
            parse_number,  # 1. Function：直接放入 Python 函数。
            Step(name="绝对值", executor=absolute),  # 2. Step：显式指定执行器。
            Condition(  # 3. Condition：布尔值决定执行哪一个子集合。
                name="判断正负",
                evaluator=is_negative,
                steps=[Step(name="负数", executor=negative)],
                else_steps=[Step(name="非负数", executor=non_negative)],
            ),
            Parallel(  # 4. Parallel：两个分支都执行，互不读取对方的结果。
                Step(name="平方", executor=square),
                Step(name="两倍", executor=double),
                name="并行计算",
            ),
            Router(  # 5. Router：选择器返回候选项的名字。
                name="判断奇偶",
                selector=choose_parity,
                choices=[
                    Steps(  # 6. Steps：两步合成一个候选项，选中后依次执行。
                        name="奇数分支",
                        steps=[
                            Step(name="加一", executor=increment),
                            Step(name="再除以二", executor=divide_previous),
                        ],
                    ),
                    Step(name="偶数分支", executor=divide_even),
                ],
            ),
            Loop(  # 7. Loop：从绝对值开始反复整除 2，到 0 结束。
                name="逐次折半",
                steps=[Step(name="折半", executor=halve)],
                forward_iteration_output=True,
                max_iterations=32,
                end_condition=at_zero,
            ),
            subflow,  # 8. Workflow：直接嵌套一个独立工作流。
        ],
    )


def parse_number(step_input: StepInput) -> StepOutput:
    return StepOutput(content=int(step_input.input))


def absolute(step_input: StepInput) -> StepOutput:
    return StepOutput(content=abs(step_input.previous_step_content))


def is_negative(step_input: StepInput) -> bool:
    return int(step_input.input) < 0


def negative(step_input: StepInput) -> StepOutput:
    return StepOutput(content="负数")


def non_negative(step_input: StepInput) -> StepOutput:
    return StepOutput(content="非负数")


def square(step_input: StepInput) -> StepOutput:
    return StepOutput(content=step_input.get_step_content("绝对值") ** 2)


def double(step_input: StepInput) -> StepOutput:
    return StepOutput(content=step_input.get_step_content("绝对值") * 2)


def choose_parity(step_input: StepInput) -> str:
    return "奇数分支" if int(step_input.input) % 2 else "偶数分支"


def increment(step_input: StepInput) -> StepOutput:
    return StepOutput(content=abs(int(step_input.input)) + 1)


def divide_previous(step_input: StepInput) -> StepOutput:
    return StepOutput(content=step_input.previous_step_content // 2)


def divide_even(step_input: StepInput) -> StepOutput:
    return StepOutput(content=abs(int(step_input.input)) // 2)


def halve(step_input: StepInput) -> StepOutput:
    previous = step_input.previous_step_content
    if isinstance(previous, dict) and "remaining" in previous:
        n, count = previous["remaining"], previous["rounds"]
    else:
        n, count = abs(int(step_input.input)), 0
    return StepOutput(content={"remaining": n // 2, "rounds": count + 1})


def at_zero(outputs: list[StepOutput]) -> bool:
    return outputs[-1].content["remaining"] == 0


def summary(step_input: StepInput) -> StepOutput:
    data = step_input.input
    return StepOutput(content={"折半次数": data["rounds"], "最终值": data["remaining"]})


def executor_examples() -> list[Step]:
    """Step 的四种执行目标，四选一。这里仅装配，不发起模型请求或人工审批。"""
    agent = Agent(name="成员", telemetry=False)
    team = Team(name="小组", members=[agent], telemetry=False)
    nested = Workflow(name="独立流程", steps=[parse_number], telemetry=False)
    return [
        Step(name="函数执行器", executor=parse_number),
        Step(name="智能体执行器", agent=agent),
        Step(name="团队执行器", team=team),
        Step(name="子流程执行器", workflow=nested, human_review=HumanReview(requires_confirmation=True)),
    ]


def show_results(outputs: list[StepOutput], indent: str = "") -> None:
    """仅打印 Agno 已执行的步骤，未命中的分支不补造结果。"""
    for output in outputs:
        kind = getattr(output.step_type, "value", output.step_type)
        if output.step_name == parse_number.__name__:
            kind = f"Function（Agno 包装为 {kind}）"
        value = "" if output.steps else f" → {output.content}"
        print(f"{indent}{kind} · {output.step_name}{value}")
        if output.steps:
            show_results(output.steps, indent + "    ")


async def main(numbers: list[int]) -> None:
    print("Agno StepType:", ", ".join(t.value for t in StepType))
    print("Step 执行目标（仅装配）:", "、".join(s.name for s in executor_examples()))
    for n in numbers:
        if abs(n).bit_length() > 32:
            raise ValueError("本示例限制绝对值不超过 2**32 - 1")
        print(f"\n输入 {n}")
        run = await build_demo().arun(input=str(n), stream=False)
        show_results(run.step_results)
        if run.status != RunStatus.completed:
            raise RuntimeError(f"流程未完成：{run.status.value}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("numbers", nargs="*", type=int, default=[-13, 8, 0])
    asyncio.run(main(parser.parse_args().numbers))
