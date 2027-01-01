"""Parse an agent's structured output into typed values, or refuse it."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import resources
from typing import Any, ClassVar, Generic, TypeVar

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
class Reported:
    """The follow-ups that an agent reports beside its work."""

    follow_ups: tuple[FollowUp, ...] = ()
    already_covered: tuple[Covered, ...] = ()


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


@dataclass(frozen=True)
class NeedsCar:
    """Finding a ticket's fix needs the car."""

    car_variant: str
    reason: str
    name: ClassVar[str] = "needs_car"


@dataclass(frozen=True)
class SpecGap:
    """The work stopped at a spec gap, whose comment is `spec_gaps`."""

    spec_gaps: str
    name: ClassVar[str] = "spec_gap"


@dataclass(frozen=True)
class Passed:
    """A PR passed its DUT run, the last of `dut_runs`, which holds at least one."""

    dut_runs: tuple[DutRun, ...]


@dataclass(frozen=True)
class Fixed:
    """A ticket was fixed on the car; `dut_runs` holds at least one."""

    pr: PrText
    dut_runs: tuple[DutRun, ...]


@dataclass(frozen=True)
class Blocked:
    """A car agent session's agent gave up."""

    reason: str
    dut_runs: tuple[DutRun, ...]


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

    reported: Reported


@dataclass(frozen=True)
class TicketRunOutput(AgentOutput):
    """The output of an AFK run on a ticket."""

    outcome: Done | NeedsCar | SpecGap


@dataclass(frozen=True)
class PrRunOutput(AgentOutput):
    """The output of an AFK run on a PR."""

    thread_replies: tuple[ThreadReply, ...]
    inline_comments: tuple[InlineComment, ...]
    top_level_comments: tuple[str, ...]
    dut_run: str | None


@dataclass(frozen=True)
class UpdateBranchOutput(AgentOutput):
    """The output of an update-branch run whose agent resolved a conflict."""

    conflict_summary: str
    dut_run: str | None


@dataclass(frozen=True)
class CarPullRequestOutput(AgentOutput):
    """The output of a car agent session on a PR."""

    outcome: Passed | Blocked | SpecGap


@dataclass(frozen=True)
class CarTicketOutput(AgentOutput):
    """The output of a car agent session on a ticket."""

    outcome: Fixed | Blocked | SpecGap


Output_co = TypeVar("Output_co", bound=AgentOutput, covariant=True)


@dataclass(frozen=True)
class OutputKind(Generic[Output_co]):
    """One kind of run's output: its schema, and the type that it parses into."""

    schema_file: str
    build: Callable[[Mapping[str, Any]], Output_co]

    @property
    def schema(self) -> str:
        """The JSON schema, for the agent and for the check on receipt."""
        return resources.files(__name__).joinpath(self.schema_file).read_text()

    def parse(self, text: str) -> Output_co | InvalidOutput:
        """Return the output in the handed-over `text`, or why it is refused."""
        if not text.strip():
            return InvalidOutput("The agent handed over no structured output.")
        try:
            output = json.loads(text)
            jsonschema.validate(output, json.loads(self.schema))
        # A deeply nested text overflows the JSON reader.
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


def _reported(output: Mapping[str, Any]) -> Reported:
    return Reported(
        tuple(
            FollowUp(f["title"], f["type"], tuple(f["components"]), f["body"])
            for f in output.get("follow_ups", ())
        ),
        tuple(Covered(**covered) for covered in output.get("already_covered", ())),
    )


def _pr_text(fields: Mapping[str, Any]) -> PrText:
    body = fields["pr_body"]
    return PrText(
        fields["pr_title"],
        PrBody(summary=body["summary"], **body["evidence"], **body["merge_danger"]),
    )


def _dut_run(variant: str) -> str | None:
    return None if variant == "none" else variant


def _dut_runs(fields: Mapping[str, Any]) -> tuple[DutRun, ...]:
    return tuple(
        DutRun(run["commit"], tuple(Suite(**suite) for suite in run["suites"]))
        for run in fields["dut_runs"]
    )


Outcome = TypeVar("Outcome")


def _outcome(
    output: Mapping[str, Any], **builders: Callable[[Mapping[str, Any]], Outcome]
) -> Outcome:
    """Build the one outcome that the schema lets `output` hold."""
    [(name, fields)] = output["outcome"].items()
    return builders[name](fields)


def _done(fields: Mapping[str, Any]) -> Done:
    return Done(_pr_text(fields), _dut_run(fields["dut_run"]))


def _needs_car(fields: Mapping[str, Any]) -> NeedsCar:
    return NeedsCar(**fields)


def _spec_gap(fields: Mapping[str, Any]) -> SpecGap:
    return SpecGap(**fields)


def _passed(fields: Mapping[str, Any]) -> Passed:
    return Passed(_dut_runs(fields))


def _fixed(fields: Mapping[str, Any]) -> Fixed:
    return Fixed(_pr_text(fields), _dut_runs(fields))


def _blocked(fields: Mapping[str, Any]) -> Blocked:
    return Blocked(fields["reason"], _dut_runs(fields))


def _ticket_run(output: Mapping[str, Any]) -> TicketRunOutput:
    outcome = _outcome(output, done=_done, needs_car=_needs_car, spec_gap=_spec_gap)
    return TicketRunOutput(_reported(output), outcome)


def _pr_run(output: Mapping[str, Any]) -> PrRunOutput:
    return PrRunOutput(
        _reported(output),
        tuple(ThreadReply(**reply) for reply in output["thread_replies"]),
        tuple(InlineComment(**comment) for comment in output["inline_comments"]),
        tuple(output["top_level_comments"]),
        _dut_run(output["dut_run"]),
    )


def _update_branch(output: Mapping[str, Any]) -> UpdateBranchOutput:
    dut_run = _dut_run(output["dut_run"])
    return UpdateBranchOutput(_reported(output), output["conflict_summary"], dut_run)


def _car_pull_request(output: Mapping[str, Any]) -> CarPullRequestOutput:
    outcome = _outcome(output, passed=_passed, blocked=_blocked, spec_gap=_spec_gap)
    return CarPullRequestOutput(_reported(output), outcome)


def _car_ticket(output: Mapping[str, Any]) -> CarTicketOutput:
    outcome = _outcome(output, done=_fixed, blocked=_blocked, spec_gap=_spec_gap)
    return CarTicketOutput(_reported(output), outcome)


TICKET_RUN = OutputKind("run.schema.json", _ticket_run)
PR_RUN = OutputKind("run_pr.schema.json", _pr_run)
UPDATE_BRANCH = OutputKind("update_branch.schema.json", _update_branch)
CAR_PULL_REQUEST = OutputKind("car_pull_request.schema.json", _car_pull_request)
CAR_TICKET = OutputKind("car_ticket.schema.json", _car_ticket)
