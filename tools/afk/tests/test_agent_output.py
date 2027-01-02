"""Guards what each kind of agent output must hold, and what it parses into."""

import json
from importlib import resources
from typing import Any

import jsonschema
import pytest

from afk.agent_output import (
    CAR_PULL_REQUEST,
    CAR_TICKET,
    PR_RUN,
    TICKET_RUN,
    UPDATE_BRANCH,
    Blocked,
    CarDone,
    CarPullRequestOutput,
    CarTicketOutput,
    Covered,
    Done,
    DutRun,
    FollowUp,
    InlineComment,
    InvalidOutput,
    NeedsCar,
    OutputKind,
    Passed,
    PrBody,
    PrRunOutput,
    PrText,
    ReportedFollowUps,
    SpecGap,
    Suite,
    ThreadReply,
    TicketRunOutput,
    UpdateBranchOutput,
)
from tests.agent_output import (
    PR_BODY,
    make_outcome_output,
    make_output,
    make_pr_run_output,
    make_update_branch_output,
)

COMMIT = "1" * 40
DUT_RUN = {
    "commit": COMMIT,
    "suites": [{"suite": "car", "result": "pass", "output": ""}],
}
FOLLOW_UP = {
    "title": "Fix the camera",
    "type": "bug",
    "components": ["camera", "web"],
    "body": "It breaks.",
}
COVERED = {"problem": "The log is noisy.", "covered_by": 12}
PR_TEXT = PrText(
    title="feat: add a thing",
    body=PrBody(
        summary="Adds a thing.",
        before="No thing.",
        after="A thing.",
        door="two-way",
        blast_radius="tiny",
    ),
)
PR_FIELDS = {"pr_title": "feat: add a thing", "pr_body": PR_BODY}
PARSED_DUT_RUN = DutRun(COMMIT, (Suite("car", "pass", ""),))
MISMATCH = "The agent's structured output does not match its schema at"


def without(output: dict[str, Any], *path: str) -> dict[str, Any]:
    """Return a copy of `output` without the field at `path`."""
    copy: dict[str, Any] = json.loads(json.dumps(output))
    holder = copy
    for key in path[:-1]:
        holder = holder[key]
    del holder[path[-1]]
    return copy


class TestParse:
    @pytest.mark.parametrize(
        ("kind", "output", "expected"),
        [
            pytest.param(
                TICKET_RUN,
                make_output(),
                TicketRunOutput(ReportedFollowUps(), Done(PR_TEXT, dut_run=None)),
                id="a finished ticket that needs no DUT run",
            ),
            pytest.param(
                TICKET_RUN,
                make_output(dut_run="copper"),
                TicketRunOutput(ReportedFollowUps(), Done(PR_TEXT, dut_run="copper")),
                id="a finished ticket that needs a DUT run",
            ),
            pytest.param(
                TICKET_RUN,
                make_outcome_output("needs_car", car_variant="copper", reason="Hot."),
                TicketRunOutput(ReportedFollowUps(), NeedsCar("copper", "Hot.")),
                id="a ticket that needs the car",
            ),
            pytest.param(
                TICKET_RUN,
                make_outcome_output("spec_gap", spec_gaps="Which port?"),
                TicketRunOutput(ReportedFollowUps(), SpecGap("Which port?")),
                id="a ticket with a spec gap",
            ),
            pytest.param(
                PR_RUN,
                make_pr_run_output(
                    thread_replies=[{"comment_id": 501, "body": "Done."}],
                    inline_comments=[{"path": "a.md", "line": 4, "body": "Note."}],
                    top_level_comments=["Summary."],
                    dut_run="copper",
                ),
                PrRunOutput(
                    ReportedFollowUps(),
                    (ThreadReply(501, "Done."),),
                    (InlineComment("a.md", 4, "Note."),),
                    ("Summary.",),
                    "copper",
                ),
                id="a run on a PR",
            ),
            pytest.param(
                UPDATE_BRANCH,
                make_update_branch_output(),
                UpdateBranchOutput(ReportedFollowUps(), "Kept both lines.", None),
                id="an update-branch run",
            ),
            pytest.param(
                CAR_PULL_REQUEST,
                make_outcome_output("passed", dut_runs=[DUT_RUN]),
                CarPullRequestOutput(ReportedFollowUps(), Passed((PARSED_DUT_RUN,))),
                id="a PR that passed its DUT run",
            ),
            pytest.param(
                CAR_PULL_REQUEST,
                make_outcome_output("blocked", reason="Stuck.", dut_runs=[]),
                CarPullRequestOutput(ReportedFollowUps(), Blocked("Stuck.", ())),
                id="a blocked PR without a DUT run",
            ),
            pytest.param(
                CAR_PULL_REQUEST,
                make_outcome_output("spec_gap", spec_gaps="Which port?"),
                CarPullRequestOutput(ReportedFollowUps(), SpecGap("Which port?")),
                id="a PR with a spec gap",
            ),
            pytest.param(
                CAR_TICKET,
                make_outcome_output("done", **PR_FIELDS, dut_runs=[DUT_RUN]),
                CarTicketOutput(
                    ReportedFollowUps(), CarDone(PR_TEXT, (PARSED_DUT_RUN,))
                ),
                id="a ticket fixed on the car",
            ),
            pytest.param(
                CAR_TICKET,
                make_outcome_output("blocked", reason="Stuck.", dut_runs=[DUT_RUN]),
                CarTicketOutput(
                    ReportedFollowUps(), Blocked("Stuck.", (PARSED_DUT_RUN,))
                ),
                id="a ticket blocked on the car",
            ),
            pytest.param(
                CAR_TICKET,
                make_outcome_output("spec_gap", spec_gaps="Which port?"),
                CarTicketOutput(ReportedFollowUps(), SpecGap("Which port?")),
                id="a ticket with a spec gap on the car",
            ),
        ],
    )
    def test_reads(
        self, kind: OutputKind[Any], output: dict[str, Any], expected: object
    ) -> None:
        assert kind.parse(json.dumps(output)) == expected

    def test_reads_the_follow_ups_and_those_already_covered(self) -> None:
        output = make_update_branch_output(
            follow_ups=[FOLLOW_UP], already_covered=[COVERED]
        )

        reported_follow_ups = ReportedFollowUps(
            (FollowUp("Fix the camera", "bug", ("camera", "web"), "It breaks."),),
            (Covered("The log is noisy.", 12),),
        )
        assert UPDATE_BRANCH.parse(json.dumps(output)) == UpdateBranchOutput(
            reported_follow_ups, "Kept both lines.", None
        )

    def test_reads_the_optional_merge_danger_notes(self) -> None:
        danger = {
            "door": "one-way",
            "door_note": "Drops a table.",
            "blast_radius": "data",
            "blast_radius_note": " ",
        }
        output = make_output(pr_body={**PR_BODY, "merge_danger": danger})

        body = PrBody(
            summary="Adds a thing.",
            before="No thing.",
            after="A thing.",
            door="one-way",
            blast_radius="data",
            door_note="Drops a table.",
            blast_radius_note=" ",
        )
        assert TICKET_RUN.parse(json.dumps(output)) == TicketRunOutput(
            ReportedFollowUps(), Done(PrText("feat: add a thing", body), None)
        )

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            pytest.param(
                "", "The agent handed over no structured output.", id="empty output"
            ),
            pytest.param(
                "not json",
                "The agent's structured output is not JSON.",
                id="text that is not JSON",
            ),
            pytest.param(
                "[" * 100_000,
                "The agent's structured output is not JSON.",
                id="JSON nested too deeply to read",
            ),
            pytest.param(
                "[]", f"{MISMATCH} `$`: it fails the rule `type`.", id="a JSON array"
            ),
        ],
    )
    def test_refuses(self, text: str, reason: str) -> None:
        assert TICKET_RUN.parse(text) == InvalidOutput(reason)

    @pytest.mark.parametrize(
        ("kind", "output", "path"),
        [
            *(
                pytest.param(
                    TICKET_RUN,
                    make_output(),
                    ("outcome", "done", field),
                    id=f"done without {field}",
                )
                for field in ("pr_title", "pr_body", "dut_run")
            ),
            *(
                pytest.param(
                    TICKET_RUN,
                    make_outcome_output(
                        "needs_car", car_variant="copper", reason="Hot."
                    ),
                    ("outcome", "needs_car", field),
                    id=f"needs_car without {field}",
                )
                for field in ("car_variant", "reason")
            ),
            pytest.param(
                TICKET_RUN,
                make_outcome_output("spec_gap", spec_gaps="?"),
                ("outcome", "spec_gap", "spec_gaps"),
                id="spec_gap without spec_gaps",
            ),
            pytest.param(
                TICKET_RUN,
                make_output(),
                ("outcome", "done", "pr_body", "evidence"),
                id="a PR body without evidence",
            ),
            pytest.param(
                TICKET_RUN, make_output(), ("outcome",), id="a ticket without outcome"
            ),
            *(
                pytest.param(
                    PR_RUN,
                    make_pr_run_output(),
                    (field,),
                    id=f"a run on a PR without {field}",
                )
                for field in make_pr_run_output()
            ),
            *(
                pytest.param(
                    UPDATE_BRANCH,
                    make_update_branch_output(),
                    (field,),
                    id=f"an update-branch run without {field}",
                )
                for field in make_update_branch_output()
            ),
            pytest.param(
                CAR_PULL_REQUEST,
                make_outcome_output("passed", dut_runs=[DUT_RUN]),
                ("outcome", "passed", "dut_runs"),
                id="passed without dut_runs",
            ),
            *(
                pytest.param(
                    kind,
                    make_outcome_output("blocked", reason="Stuck.", dut_runs=[]),
                    ("outcome", "blocked", field),
                    id=f"{target} blocked without {field}",
                )
                for kind, target in (
                    (CAR_PULL_REQUEST, "a PR"),
                    (CAR_TICKET, "a ticket"),
                )
                for field in ("reason", "dut_runs")
            ),
            *(
                pytest.param(
                    kind,
                    make_outcome_output("spec_gap", spec_gaps="?"),
                    ("outcome", "spec_gap", "spec_gaps"),
                    id=f"{target} on the car with a spec gap without spec_gaps",
                )
                for kind, target in (
                    (CAR_PULL_REQUEST, "a PR"),
                    (CAR_TICKET, "a ticket"),
                )
            ),
            *(
                pytest.param(
                    TICKET_RUN,
                    make_output(),
                    ("outcome", "done", "pr_body", *path),
                    id=f"a PR body without {'.'.join(path)}",
                )
                for path in (
                    ("summary",),
                    ("merge_danger",),
                    ("evidence", "before"),
                    ("evidence", "after"),
                    ("merge_danger", "door"),
                    ("merge_danger", "blast_radius"),
                )
            ),
            *(
                pytest.param(
                    CAR_TICKET,
                    make_outcome_output("done", **PR_FIELDS, dut_runs=[DUT_RUN]),
                    ("outcome", "done", field),
                    id=f"fixed on the car without {field}",
                )
                for field in ("pr_title", "pr_body", "dut_runs")
            ),
        ],
    )
    def test_names_the_missing_field_of(
        self, kind: OutputKind[Any], output: dict[str, Any], path: tuple[str, ...]
    ) -> None:
        holder = ".".join(("$", *path[:-1]))

        assert kind.parse(json.dumps(without(output, *path))) == InvalidOutput(
            f"{MISMATCH} `{holder}`: `{path[-1]}` is missing."
        )

    @pytest.mark.parametrize(
        ("kind", "output", "problem"),
        [
            pytest.param(
                TICKET_RUN,
                make_output(pr_title=" \n"),
                "`$.outcome.done.pr_title`: it fails the rule `pattern`.",
                id="a blank PR title",
            ),
            pytest.param(
                TICKET_RUN,
                make_output(pr_body={**PR_BODY, "summary": ""}),
                "`$.outcome.done.pr_body.summary`: it fails the rule `pattern`.",
                id="a blank PR summary",
            ),
            pytest.param(
                TICKET_RUN,
                make_outcome_output("needs_car", car_variant="copper", reason=""),
                "`$.outcome.needs_car.reason`: it fails the rule `pattern`.",
                id="a blank reason",
            ),
            pytest.param(
                TICKET_RUN,
                make_outcome_output("spec_gap", spec_gaps=" "),
                "`$.outcome.spec_gap.spec_gaps`: it fails the rule `pattern`.",
                id="blank spec gaps",
            ),
            pytest.param(
                UPDATE_BRANCH,
                make_update_branch_output(conflict_summary=" "),
                "`$.conflict_summary`: it fails the rule `pattern`.",
                id="a blank conflict summary",
            ),
            pytest.param(
                UPDATE_BRANCH,
                make_update_branch_output(follow_ups=[{**FOLLOW_UP, "title": ""}]),
                "`$.follow_ups[0].title`: it fails the rule `pattern`.",
                id="a follow-up with a blank title",
            ),
            pytest.param(
                UPDATE_BRANCH,
                make_update_branch_output(follow_ups=[{**FOLLOW_UP, "body": ""}]),
                "`$.follow_ups[0].body`: it fails the rule `pattern`.",
                id="a follow-up with a blank body",
            ),
            pytest.param(
                TICKET_RUN,
                make_output(dut_run="iron"),
                "`$.outcome.done.dut_run`: it fails the rule `enum`.",
                id="a DUT run on an unknown variant",
            ),
            pytest.param(
                TICKET_RUN,
                {**make_output(), "outcome": {}},
                "`$.outcome`: it fails the rule `minProperties`.",
                id="no outcome",
            ),
            pytest.param(
                TICKET_RUN,
                {
                    **make_output(),
                    "outcome": {
                        **make_output()["outcome"],
                        "spec_gap": {"spec_gaps": "?"},
                    },
                },
                "`$.outcome`: it fails the rule `maxProperties`.",
                id="two outcomes at once",
            ),
            pytest.param(
                TICKET_RUN,
                make_output(spec_gaps="?"),
                "`$.outcome.done`: `spec_gaps` is unknown.",
                id="a field of another outcome",
            ),
            pytest.param(
                CAR_PULL_REQUEST,
                make_outcome_output("done"),
                "`$.outcome`: `done` is unknown.",
                id="an outcome of another kind of run",
            ),
            pytest.param(
                PR_RUN,
                make_pr_run_output(needs_dut_run=True, outcome="done"),
                "`$`: `needs_dut_run`, `outcome` are unknown.",
                id="two unknown fields",
            ),
            pytest.param(
                CAR_PULL_REQUEST,
                make_outcome_output("passed", dut_runs=[]),
                "`$.outcome.passed.dut_runs`: it fails the rule `minItems`.",
                id="a pass without a DUT run",
            ),
            pytest.param(
                CAR_TICKET,
                make_outcome_output("done", **PR_FIELDS, dut_runs=[]),
                "`$.outcome.done.dut_runs`: it fails the rule `minItems`.",
                id="a fix without a DUT run",
            ),
        ],
    )
    def test_names_the_failed_rule_of(
        self, kind: OutputKind[Any], output: dict[str, Any], problem: str
    ) -> None:
        assert kind.parse(json.dumps(output)) == InvalidOutput(f"{MISMATCH} {problem}")


def read_schemas() -> dict[str, dict[str, Any]]:
    return {
        file.name: json.loads(file.read_text())
        for file in resources.files("afk.agent_output").iterdir()
        if file.name.endswith(".schema.json")
    }


SCHEMA_FILES = (
    "run.schema.json",
    "run_pr.schema.json",
    "update_branch.schema.json",
    "car_pull_request.schema.json",
    "car_ticket.schema.json",
)


class TestSchemas:
    def test_are_draft_07_without_a_union_at_the_top_level(self) -> None:
        schemas = read_schemas()
        for schema in schemas.values():
            jsonschema.Draft7Validator.check_schema(schema)

        dialects = {
            name: (schema["$schema"], {"allOf", "anyOf", "oneOf"} & schema.keys())
            for name, schema in schemas.items()
        }
        draft_07 = ("http://json-schema.org/draft-07/schema#", set())
        assert dialects == dict.fromkeys(SCHEMA_FILES, draft_07)

    def test_hold_the_same_follow_up_definitions(self) -> None:
        names = ("follow_ups", "already_covered")
        definitions = {
            file: [schema["properties"][name] for name in names]
            for file, schema in read_schemas().items()
        }

        assert definitions == dict.fromkeys(
            SCHEMA_FILES, definitions["run.schema.json"]
        )

    def test_hold_the_same_definition_of_a_shared_field(self) -> None:
        definitions: dict[str, list[object]] = {}
        for schema in read_schemas().values():
            outcomes = schema["properties"].get("outcome", {}).get("properties", {})
            for holder in (schema, *outcomes.values()):
                for name, definition in holder["properties"].items():
                    # Only some outcomes need a DUT run.
                    shared = {k: v for k, v in definition.items() if k != "minItems"}
                    definitions.setdefault(name, []).append(shared)

        names = ("pr_title", "pr_body", "spec_gaps", "reason", "dut_run", "dut_runs")
        differing = [
            n for n in names if any(d != definitions[n][0] for d in definitions[n])
        ]
        assert differing == []
