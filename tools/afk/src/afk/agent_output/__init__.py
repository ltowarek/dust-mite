"""Parse an agent's structured output into typed values, or refuse it."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import resources
from typing import Any, ClassVar, Self

import jsonschema


@dataclass(frozen=True)
class InvalidOutput:
    """Why an agent's output is refused, as a full sentence."""

    reason: str


@dataclass(frozen=True)
class FollowUp:
    """A follow-up ticket to file."""

    title: str
    type: str
    components: tuple[str, ...]
    body: str


@dataclass(frozen=True)
class Covered:
    """A follow-up that a ticket or PR already covers."""

    problem: str
    covered_by: int


@dataclass(frozen=True)
class ReportedFollowUps:
    """The follow-ups that an agent reports beside its work."""

    follow_ups: tuple[FollowUp, ...] = ()
    already_covered: tuple[Covered, ...] = ()

    @classmethod
    def parse(cls, output: Mapping[str, Any]) -> Self:
        """Read both lists, either of which the agent may leave out."""
        return cls(
            tuple(
                FollowUp(f["title"], f["type"], tuple(f["components"]), f["body"])
                for f in output.get("follow_ups", ())
            ),
            tuple(Covered(**covered) for covered in output.get("already_covered", ())),
        )


@dataclass(frozen=True)
class PrBody:
    """The content of the pr skill's sections."""

    summary: str
    before: str
    after: str
    door: str
    blast_radius: str
    door_note: str = ""
    blast_radius_note: str = ""


@dataclass(frozen=True)
class PrText:
    """A PR's title, and the sections of its body."""

    title: str
    body: PrBody

    @classmethod
    def parse(cls, fields: Mapping[str, Any]) -> Self:
        """Read the `pr_title` and `pr_body` of an outcome."""
        body = fields["pr_body"]
        return cls(
            fields["pr_title"],
            PrBody(summary=body["summary"], **body["evidence"], **body["merge_danger"]),
        )


@dataclass(frozen=True)
class Suite:
    """One suite's result in a DUT run."""

    suite: str
    result: str
    output: str


@dataclass(frozen=True)
class DutRun:
    """A DUT run that a car agent session's agent made on `commit`."""

    commit: str
    suites: tuple[Suite, ...]


@dataclass(frozen=True)
class Done:
    """An AFK run finished its ticket; `dut_run` is the variant to confirm it on."""

    pr: PrText
    dut_run: str | None
    name: ClassVar[str] = "done"

    @classmethod
    def parse(cls, fields: Mapping[str, Any]) -> Self:
        """Read the fields of the outcome."""
        return cls(PrText.parse(fields), _dut_run(fields["dut_run"]))


@dataclass(frozen=True)
class NeedsCar:
    """Finding a ticket's fix needs the car."""

    car_variant: str
    reason: str
    name: ClassVar[str] = "needs_car"

    @classmethod
    def parse(cls, fields: Mapping[str, Any]) -> Self:
        """Read the fields of the outcome."""
        return cls(**fields)


@dataclass(frozen=True)
class SpecGap:
    """The work stopped at a spec gap, whose comment is `spec_gaps`."""

    spec_gaps: str
    name: ClassVar[str] = "spec_gap"

    @classmethod
    def parse(cls, fields: Mapping[str, Any]) -> Self:
        """Read the fields of the outcome."""
        return cls(**fields)


@dataclass(frozen=True)
class Passed:
    """A PR passed its DUT run, the last of `dut_runs`, which holds at least one."""

    dut_runs: tuple[DutRun, ...]

    @classmethod
    def parse(cls, fields: Mapping[str, Any]) -> Self:
        """Read the fields of the outcome."""
        return cls(_dut_runs(fields))


@dataclass(frozen=True)
class CarDone:
    """A ticket was fixed on the car; `dut_runs` holds at least one."""

    pr: PrText
    dut_runs: tuple[DutRun, ...]

    @classmethod
    def parse(cls, fields: Mapping[str, Any]) -> Self:
        """Read the fields of the outcome."""
        return cls(PrText.parse(fields), _dut_runs(fields))


@dataclass(frozen=True)
class Blocked:
    """A car agent session's agent gave up."""

    reason: str
    dut_runs: tuple[DutRun, ...]

    @classmethod
    def parse(cls, fields: Mapping[str, Any]) -> Self:
        """Read the fields of the outcome."""
        return cls(fields["reason"], _dut_runs(fields))


@dataclass(frozen=True)
class ThreadReply:
    """A reply in the review thread of `comment_id`."""

    comment_id: int
    body: str


@dataclass(frozen=True)
class InlineComment:
    """A new comment on a line of a PR's diff."""

    path: str
    line: int
    body: str


@dataclass(frozen=True)
class AgentOutput:
    """What every kind of output holds."""

    reported_follow_ups: ReportedFollowUps


@dataclass(frozen=True)
class TicketRunOutput(AgentOutput):
    """The output of an AFK run on a ticket."""

    outcome: Done | NeedsCar | SpecGap

    @classmethod
    def parse(cls, output: Mapping[str, Any]) -> Self:
        """Read the whole output."""
        outcome = _outcome(
            output, done=Done.parse, needs_car=NeedsCar.parse, spec_gap=SpecGap.parse
        )
        return cls(ReportedFollowUps.parse(output), outcome)


@dataclass(frozen=True)
class PrRunOutput(AgentOutput):
    """The output of an AFK run on a PR."""

    thread_replies: tuple[ThreadReply, ...]
    inline_comments: tuple[InlineComment, ...]
    top_level_comments: tuple[str, ...]
    dut_run: str | None

    @classmethod
    def parse(cls, output: Mapping[str, Any]) -> Self:
        """Read the whole output."""
        return cls(
            ReportedFollowUps.parse(output),
            tuple(ThreadReply(**reply) for reply in output["thread_replies"]),
            tuple(InlineComment(**comment) for comment in output["inline_comments"]),
            tuple(output["top_level_comments"]),
            _dut_run(output["dut_run"]),
        )


@dataclass(frozen=True)
class UpdateBranchOutput(AgentOutput):
    """The output of an update-branch run whose agent resolved a conflict."""

    conflict_summary: str
    dut_run: str | None

    @classmethod
    def parse(cls, output: Mapping[str, Any]) -> Self:
        """Read the whole output."""
        dut_run = _dut_run(output["dut_run"])
        return cls(ReportedFollowUps.parse(output), output["conflict_summary"], dut_run)


@dataclass(frozen=True)
class CarPullRequestOutput(AgentOutput):
    """The output of a car agent session on a PR."""

    outcome: Passed | Blocked | SpecGap

    @classmethod
    def parse(cls, output: Mapping[str, Any]) -> Self:
        """Read the whole output."""
        outcome = _outcome(
            output, passed=Passed.parse, blocked=Blocked.parse, spec_gap=SpecGap.parse
        )
        return cls(ReportedFollowUps.parse(output), outcome)


@dataclass(frozen=True)
class CarTicketOutput(AgentOutput):
    """The output of a car agent session on a ticket."""

    outcome: CarDone | Blocked | SpecGap

    @classmethod
    def parse(cls, output: Mapping[str, Any]) -> Self:
        """Read the whole output."""
        outcome = _outcome(
            output, done=CarDone.parse, blocked=Blocked.parse, spec_gap=SpecGap.parse
        )
        return cls(ReportedFollowUps.parse(output), outcome)


@dataclass(frozen=True)
class OutputKind[Output: AgentOutput]:
    """One kind of run's output: its schema, and the type that it parses into."""

    schema_file: str
    build: Callable[[Mapping[str, Any]], Output]

    @property
    def schema(self) -> str:
        """The JSON schema, for the agent and for the check on receipt."""
        return resources.files(__name__).joinpath(self.schema_file).read_text()

    def parse(self, text: str) -> Output | InvalidOutput:
        """Return the output in the handed-over `text`, or why it is refused."""
        if not text.strip():
            return InvalidOutput("The agent handed over no structured output.")
        try:
            output = json.loads(text)
            jsonschema.validate(output, json.loads(self.schema))
        except (ValueError, RecursionError):
            return InvalidOutput("The agent's structured output is not JSON.")
        except jsonschema.ValidationError as error:
            return InvalidOutput(
                "The agent's structured output does not match its schema at "
                f"`{error.json_path}`: {_problem(error)}."
            )
        return self.build(output)


def _problem(error: jsonschema.ValidationError) -> str:
    """Return the missing or unknown fields, or the failed rule."""
    required: Any = error.validator_value
    instance: Any = error.instance
    schema: Any = error.schema
    match error.validator:
        case "required":
            fields = [field for field in required if field not in instance]
            state = "missing"
        case "additionalProperties":
            fields = sorted(instance.keys() - schema["properties"].keys())
            state = "unknown"
        case rule:
            return f"it fails the rule `{rule}`"
    names = ", ".join(f"`{field}`" for field in fields)
    return f"{names} {'is' if len(fields) == 1 else 'are'} {state}"


def _dut_run(variant: str) -> str | None:
    return None if variant == "none" else variant


def _dut_runs(fields: Mapping[str, Any]) -> tuple[DutRun, ...]:
    return tuple(
        DutRun(run["commit"], tuple(Suite(**suite) for suite in run["suites"]))
        for run in fields["dut_runs"]
    )


def _outcome[Outcome](
    output: Mapping[str, Any], **builders: Callable[[Mapping[str, Any]], Outcome]
) -> Outcome:
    """Build the one outcome that the schema lets `output` hold."""
    [(name, fields)] = output["outcome"].items()
    return builders[name](fields)


TICKET_RUN = OutputKind("run.schema.json", TicketRunOutput.parse)
PR_RUN = OutputKind("run_pr.schema.json", PrRunOutput.parse)
UPDATE_BRANCH = OutputKind("update_branch.schema.json", UpdateBranchOutput.parse)
CAR_PULL_REQUEST = OutputKind(
    "car_pull_request.schema.json", CarPullRequestOutput.parse
)
CAR_TICKET = OutputKind("car_ticket.schema.json", CarTicketOutput.parse)
