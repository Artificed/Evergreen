import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError

import roll_out

RELEASE = "abc123"
ALARM = "evergreen-test-rollout"
GROUPS = ("api", "processor", "webhook")
SHIFT_SECONDS = 300
ALARM_MESSAGE = "One or more alarms have been activated."


def aws_name(group: str) -> str:
    return f"evergreen-test-{group}"


@dataclass
class Deployment:
    function: str
    old: str
    new: str
    started: int
    status: str = "InProgress"
    message: str = ""


@dataclass
class Aws:
    now: int = 0
    aliases: dict[str, dict[str, float]] = field(default_factory=dict)
    deployments: list[Deployment] = field(default_factory=list)
    broken: dict[str, object] = field(default_factory=dict)
    alarm_on: Callable[[int], bool] = lambda _: False
    refused: str = ""
    offline_once: bool = False
    goes_back_by_itself: bool = True

    def wait(self, seconds: int) -> None:
        self.now += seconds
        for each in self.deployments:
            if each.status != "InProgress":
                continue
            if self.alarm_on(self.now):
                each.status, each.message = "Stopped", ALARM_MESSAGE
                if self.goes_back_by_itself:
                    self.aliases[each.function] = {each.old: 1}
            elif self.now - each.started >= SHIFT_SECONDS:
                each.status = "Succeeded"
                self.aliases[each.function] = {each.new: 1}

    def get_alias(self, **asked: str) -> dict[str, Any]:
        assert asked["Name"] == "live"
        [(main, _), *others] = self.aliases[asked["FunctionName"]].items()
        found: dict[str, Any] = {"FunctionVersion": main}
        if others:
            found["RoutingConfig"] = {"AdditionalVersionWeights": dict(others)}
        return found

    def update_alias(self, **asked: Any) -> None:  # noqa: ANN401
        assert asked["Name"] == "live"
        assert asked["RoutingConfig"] == {"AdditionalVersionWeights": {}}
        self.aliases[asked["FunctionName"]] = {asked["FunctionVersion"]: 1}

    def invoke(self, **asked: Any) -> dict[str, Any]:  # noqa: ANN401
        assert asked["Qualifier"] == "8"
        assert json.loads(asked["Payload"]) == {"check": "start"}
        said = self.broken.get(asked["FunctionName"], {"release": RELEASE})
        return {"Payload": BytesIO(json.dumps(said).encode())}

    def describe_alarms(self, **asked: list[str]) -> dict[str, Any]:
        assert asked == {"AlarmNames": [ALARM]}
        return {"MetricAlarms": [{"StateValue": "ALARM" if self.alarm_on(self.now) else "OK"}]}

    def create_deployment(self, **asked: Any) -> dict[str, str]:  # noqa: ANN401
        group = asked["deploymentGroupName"]
        if group == self.refused:
            raise ClientError({"Error": {"Code": "Busy", "Message": "Already busy"}}, "Create")
        assert asked["applicationName"] == "evergreen-test-rollout"
        assert asked["revision"]["revisionType"] == "AppSpecContent"
        [resource] = json.loads(asked["revision"]["appSpecContent"]["content"])["Resources"]
        assert resource[group]["Type"] == "AWS::Lambda::Function"
        change = resource[group]["Properties"]
        assert change["Alias"] == "live"
        function, old, new = change["Name"], change["CurrentVersion"], change["TargetVersion"]
        assert self.aliases[function] == {old: 1}
        self.aliases[function] = {old: 0.9, new: 0.1}
        self.deployments.append(Deployment(function, old, new, self.now))
        return {"deploymentId": str(len(self.deployments) - 1)}

    def get_deployment(self, **asked: str) -> dict[str, Any]:
        if self.offline_once:
            self.offline_once = False
            raise EndpointConnectionError(endpoint_url="https://codedeploy.example.com")
        found = self.deployments[int(asked["deploymentId"])]
        info: dict[str, Any] = {"status": found.status}
        if found.message:
            info["errorInformation"] = {"code": "ALARM_ACTIVE", "message": found.message}
        return {"deploymentInfo": info}


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> Aws:
    aws = Aws(aliases={aws_name(group): {"7": 1} for group in GROUPS})
    monkeypatch.setattr(roll_out, "sleep", aws.wait)
    monkeypatch.setattr(roll_out, "monotonic", lambda: aws.now)
    monkeypatch.setattr(boto3, "client", lambda _: aws)
    return aws


def output(alarm: str | None = ALARM) -> dict[str, Any]:
    return {
        "application": "evergreen-test-rollout",
        "alarm": alarm,
        "release": RELEASE,
        "functions": {
            group: {"name": aws_name(group), "alias": "live", "version": "8"} for group in GROUPS
        },
    }


@pytest.fixture
def roll(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Callable[..., None]:
    def run(alarm: str | None = ALARM) -> None:
        file = tmp_path / "rollout.json"
        file.write_text(json.dumps(output(alarm)))
        monkeypatch.setattr(sys, "argv", ["roll_out.py", str(file)])
        roll_out.main()

    return run


def everything_on(version: str) -> dict[str, dict[str, float]]:
    return {aws_name(group): {version: 1} for group in GROUPS}


def test_a_good_release_gets_all_the_traffic(
    aws: Aws, roll: Callable[..., None], capsys: pytest.CaptureFixture[str]
) -> None:
    roll()

    assert aws.aliases == everything_on("8")
    assert aws.now == SHIFT_SECONDS + roll_out.LAST_LOOK_SECONDS
    assert capsys.readouterr().out.splitlines()[-1] == "Release abc123 has all the traffic."


def test_a_release_that_does_not_start_gets_no_traffic(aws: Aws, roll: Callable[..., None]) -> None:
    aws.broken = {
        aws_name("api"): {"errorMessage": "No module named 'evergreen'", "errorType": "Import"},
        aws_name("webhook"): {"release": "an older one"},
    }

    with pytest.raises(SystemExit) as stopped:
        roll()

    assert str(stopped.value).splitlines() == [
        "The new release doesn't start.",
        "evergreen-test-api: No module named 'evergreen'",
        "evergreen-test-webhook: {'release': 'an older one'}",
    ]
    assert aws.deployments == []
    assert aws.aliases == everything_on("7")


def test_the_first_release_with_all_the_traffic_still_has_to_start(
    aws: Aws, roll: Callable[..., None]
) -> None:
    aws.aliases = everything_on("8")
    aws.broken = {aws_name("api"): {"errorMessage": "No module named 'evergreen'"}}

    with pytest.raises(SystemExit, match="evergreen-test-api: No module named"):
        roll()


@pytest.mark.parametrize("goes_back_by_itself", [True, False])
def test_a_release_that_logs_an_error_goes_back(
    aws: Aws, roll: Callable[..., None], *, goes_back_by_itself: bool
) -> None:
    aws.alarm_on = lambda now: now >= 90
    aws.goes_back_by_itself = goes_back_by_itself

    with pytest.raises(SystemExit) as stopped:
        roll()

    assert aws.aliases == everything_on("7")
    [reason, result] = str(stopped.value).splitlines()
    assert reason == ALARM_MESSAGE
    assert result.startswith("The old release has all the traffic again, 90 seconds after the")


def test_an_error_right_after_the_shift_still_brings_everything_back(
    aws: Aws, roll: Callable[..., None]
) -> None:
    aws.alarm_on = lambda now: now >= SHIFT_SECONDS + 60

    with pytest.raises(SystemExit, match="evergreen-test-rollout is on"):
        roll()

    assert {each.status for each in aws.deployments} == {"Succeeded"}
    assert aws.aliases == everything_on("7")


def test_one_function_that_can_not_move_brings_the_others_back(
    aws: Aws, roll: Callable[..., None]
) -> None:
    aws.refused = "webhook"

    with pytest.raises(SystemExit, match="Already busy"):
        roll()

    assert len(aws.deployments) == 2
    assert {each.status for each in aws.deployments} == {"Succeeded"}
    assert aws.aliases == everything_on("7")


def test_a_lost_connection_brings_everything_back(aws: Aws, roll: Callable[..., None]) -> None:
    aws.offline_once = True

    with pytest.raises(SystemExit, match="Could not connect to the endpoint"):
        roll()

    assert aws.aliases == everything_on("7")


def test_a_release_waits_until_the_alarm_of_the_last_one_is_off(
    aws: Aws, roll: Callable[..., None]
) -> None:
    aws.alarm_on = lambda now: now < 45

    roll()

    assert [each.started for each in aws.deployments] == [50, 50, 50]
    assert aws.aliases == everything_on("8")


def test_a_release_does_not_start_while_the_alarm_stays_on(
    aws: Aws, roll: Callable[..., None]
) -> None:
    aws.alarm_on = lambda _: True

    with pytest.raises(SystemExit, match="nothing has moved yet"):
        roll()

    assert aws.now == roll_out.QUIET_WITHIN_SECONDS
    assert aws.aliases == everything_on("7")


def test_only_functions_with_another_version_move(aws: Aws, roll: Callable[..., None]) -> None:
    aws.aliases[aws_name("api")] = {"8": 1}

    roll()

    moved = [each.function for each in aws.deployments]
    assert moved == [aws_name("processor"), aws_name("webhook")]


def test_a_release_that_is_already_live_changes_nothing(
    aws: Aws, roll: Callable[..., None], capsys: pytest.CaptureFixture[str]
) -> None:
    aws.aliases = everything_on("8")

    roll()

    assert (aws.now, aws.deployments) == (0, [])
    assert capsys.readouterr().out.splitlines()[-1] == "Every function already has this release."


def test_a_preview_has_no_alarm_to_wait_for(aws: Aws, roll: Callable[..., None]) -> None:
    roll(alarm=None)

    assert aws.now == SHIFT_SECONDS
    assert aws.aliases == everything_on("8")
