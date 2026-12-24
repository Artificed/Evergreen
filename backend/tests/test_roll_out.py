import json
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.awsrequest import AWSResponse
from botocore.compat import HTTPHeaders
from botocore.exceptions import ClientError, EndpointConnectionError

import roll_out

RELEASE = "abc123"
ALARM = "evergreen-test-rollout"
GROUPS = ("api", "canary", "processor", "webhook")
VISIT_SECONDS = 5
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

    @property
    def way_back(self) -> bool:
        return self.old == ""


class AlreadyCompletedError(ClientError):
    def __init__(self) -> None:
        code = "DeploymentAlreadyCompletedException"
        super().__init__({"Error": {"Code": code, "Message": "It has ended"}}, "StopDeployment")


class Errors:
    DeploymentAlreadyCompletedException = AlreadyCompletedError


@dataclass
class Aws:
    exceptions = Errors
    now: int = 0
    aliases: dict[str, dict[str, float]] = field(default_factory=dict)
    deployments: list[Deployment] = field(default_factory=list)
    broken: dict[str, object] = field(default_factory=dict)
    visits: list[int] = field(default_factory=list)
    visit_fails: Callable[[int], bool] = lambda _: False
    alarm_on: Callable[[int], bool] = lambda _: False
    refused: str = ""
    offline_once: bool = False
    failing_updates: list[str] = field(default_factory=list)
    unstoppable: tuple[str, ...] = ()
    goes_back_by_itself: bool = True

    def wait(self, seconds: int) -> None:
        self.now += seconds
        for each in [each for each in self.deployments if each.status == "InProgress"]:
            if each.way_back:
                self.finish(each)
            elif self.alarm_on(self.now):
                each.message = ALARM_MESSAGE
                self.stop(each)
            elif self.now - each.started >= SHIFT_SECONDS:
                self.finish(each)

    def stop(self, deployment: Deployment) -> None:
        deployment.status = "Stopped"
        if self.goes_back_by_itself:
            back = Deployment(deployment.function, "", deployment.old, self.now)
            self.deployments.append(back)

    def finish(self, deployment: Deployment) -> None:
        deployment.status = "Succeeded"
        self.aliases[deployment.function] = {deployment.new: 1}

    def last_deployment(self, function: str) -> Deployment | None:
        return next((each for each in self.deployments[::-1] if each.function == function), None)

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
        function = asked["FunctionName"]
        last = self.last_deployment(function)
        assert last is None or last.status != "InProgress"
        if function in self.failing_updates:
            self.failing_updates.remove(function)
            raise ClientError({"Error": {"Code": "Slow", "Message": "Rate exceeded"}}, "Update")
        self.aliases[function] = {asked["FunctionVersion"]: 1}

    def invoke(self, **asked: Any) -> dict[str, Any]:  # noqa: ANN401
        assert asked["Qualifier"] == "8"
        if asked["Payload"] == b"{}":
            return self.visit(asked["FunctionName"])
        assert json.loads(asked["Payload"]) == {"check": "start"}
        said = self.broken.get(asked["FunctionName"], {"release": RELEASE})
        return {"Payload": BytesIO(json.dumps(said).encode())}

    def visit(self, function: str) -> dict[str, Any]:
        assert function == aws_name("canary")
        self.visits.append(self.now)
        self.wait(VISIT_SECONDS)
        if self.visit_fails(self.now):
            error = {"errorMessage": "An event wasn't applied", "errorType": "CanaryError"}
            return {"FunctionError": "Unhandled", "Payload": BytesIO(json.dumps(error).encode())}
        return {"Payload": BytesIO(b"{}")}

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

    def stop_deployment(self, **asked: Any) -> None:  # noqa: ANN401
        assert asked["autoRollbackEnabled"] is True
        found = self.deployments[int(asked["deploymentId"])]
        if found.function in self.unstoppable:
            raise ClientError({"Error": {"Code": "Denied", "Message": "Not allowed"}}, "Stop")
        if found.status != "InProgress":
            raise AlreadyCompletedError
        self.stop(found)

    def get_deployment_group(self, **asked: str) -> dict[str, Any]:
        assert asked["applicationName"] == "evergreen-test-rollout"
        last = self.last_deployment(aws_name(asked["deploymentGroupName"]))
        info = {"lastAttemptedDeployment": {"status": last.status}} if last else {}
        return {"deploymentGroupInfo": info}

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
    monkeypatch.setattr(boto3, "client", lambda *_, **__: aws)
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
    assert aws.visits == list(range(0, aws.now, VISIT_SECONDS))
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


@pytest.mark.parametrize(("goes_back_by_itself", "seconds"), [(True, 100), (False, 90)])
def test_a_release_that_logs_an_error_goes_back(
    aws: Aws, roll: Callable[..., None], seconds: int, *, goes_back_by_itself: bool
) -> None:
    aws.alarm_on = lambda now: now >= 90
    aws.goes_back_by_itself = goes_back_by_itself

    with pytest.raises(SystemExit) as stopped:
        roll()

    assert aws.aliases == everything_on("7")
    [reason, result] = str(stopped.value).splitlines()
    assert reason == ALARM_MESSAGE
    assert result.startswith(f"The old release has all the traffic again, {seconds} seconds after")


def test_a_failed_visit_brings_everything_back_at_once(aws: Aws, roll: Callable[..., None]) -> None:
    aws.visit_fails = lambda now: now >= 20
    aws.alarm_on = lambda now: now >= 90

    with pytest.raises(SystemExit) as stopped:
        roll()

    assert aws.aliases == everything_on("7")
    assert aws.visits == [0, 5, 10, 15]
    [reason, result] = str(stopped.value).splitlines()
    assert reason == "The canary failed. An event wasn't applied"
    assert result.startswith("The old release has all the traffic again, 30 seconds after")


def test_the_alarm_can_be_faster_than_the_failed_visit(
    aws: Aws, roll: Callable[..., None], capsys: pytest.CaptureFixture[str]
) -> None:
    aws.visit_fails = aws.alarm_on = lambda now: now >= 20

    with pytest.raises(SystemExit, match="The canary failed"):
        roll()

    assert aws.aliases == everything_on("7")
    assert "couldn't be stopped" not in capsys.readouterr().out


def test_a_function_that_can_not_be_stopped_goes_back_later(
    aws: Aws, roll: Callable[..., None], capsys: pytest.CaptureFixture[str]
) -> None:
    aws.visit_fails = lambda now: now >= 20
    aws.unstoppable = (aws_name("api"),)

    with pytest.raises(SystemExit, match="The old release has all the traffic again, 300 seconds"):
        roll()

    assert aws.aliases == everything_on("7")
    assert capsys.readouterr().out.count("couldn't be stopped") == 1


def test_a_preview_is_not_allowed_to_stop_anything(
    aws: Aws, roll: Callable[..., None], capsys: pytest.CaptureFixture[str]
) -> None:
    aws.visit_fails = lambda _: True
    aws.unstoppable = tuple(aws.aliases)

    with pytest.raises(SystemExit, match="The canary failed"):
        roll(alarm=None)

    assert aws.aliases == everything_on("7")
    assert "couldn't be stopped" not in capsys.readouterr().out


def test_a_release_that_somebody_stops_goes_back(aws: Aws, roll: Callable[..., None]) -> None:
    def stop(now: int) -> bool:
        if now == 30:
            aws.deployments[0].status = "Stopped"
            aws.aliases[aws.deployments[0].function] = {"7": 1}
        return False

    aws.alarm_on = stop

    with pytest.raises(SystemExit, match="0 ended as Stopped"):
        roll()

    assert aws.aliases == everything_on("7")


def test_a_failed_call_on_the_way_back_is_repeated(
    aws: Aws, roll: Callable[..., None], capsys: pytest.CaptureFixture[str]
) -> None:
    aws.alarm_on = lambda now: now >= SHIFT_SECONDS + 60
    aws.failing_updates = [aws_name("api")] * 2

    with pytest.raises(SystemExit, match="The old release has all the traffic again, 380 seconds"):
        roll()

    assert aws.aliases == everything_on("7")
    assert capsys.readouterr().out.count("evergreen-test-api couldn't go back yet") == 2


def test_a_function_that_can_not_go_back_is_named(aws: Aws, roll: Callable[..., None]) -> None:
    aws.alarm_on = lambda now: now >= SHIFT_SECONDS + 60
    aws.failing_updates = [aws_name("processor")] * 1000

    with pytest.raises(SystemExit, match=r"still have the new release: evergreen-test-processor\."):
        roll()

    assert aws.aliases == everything_on("7") | {aws_name("processor"): {"8": 1}}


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

    assert [each.status for each in aws.deployments] == ["Stopped"] * 3 + ["Succeeded"] * 3
    assert aws.now == roll_out.PAUSE_SECONDS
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

    assert {each.started for each in aws.deployments} == {50}
    assert aws.aliases == everything_on("8")


def test_a_release_does_not_start_while_the_alarm_stays_on(
    aws: Aws, roll: Callable[..., None]
) -> None:
    aws.alarm_on = lambda _: True

    with pytest.raises(SystemExit, match="nothing has moved yet"):
        roll()

    assert aws.now == roll_out.QUIET_WITHIN_SECONDS
    assert aws.aliases == everything_on("7")


def test_a_release_waits_until_the_traffic_has_stopped_moving(
    aws: Aws, roll: Callable[..., None]
) -> None:
    api = aws_name("api")
    aws.aliases[api] = {"6": 0.9, "7": 0.1}
    aws.deployments = [Deployment(api, "6", "7", started=-100)]

    roll()

    moves = [(each.old, each.new, each.started) for each in aws.deployments if each.function == api]
    assert moves == [("6", "7", -100), ("7", "8", 200)]
    assert aws.aliases == everything_on("8")


def test_a_release_does_not_wait_forever(
    aws: Aws, roll: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    aws.deployments = [Deployment(aws_name("api"), "6", "7", started=0)]
    monkeypatch.setattr(aws, "finish", lambda _: None)

    with pytest.raises(SystemExit, match="still moving to another release"):
        roll()

    assert aws.now == roll_out.IDLE_WITHIN_SECONDS
    assert len(aws.deployments) == 1


def test_only_functions_with_another_version_move(aws: Aws, roll: Callable[..., None]) -> None:
    aws.aliases[aws_name("api")] = {"8": 1}

    roll()

    moved = [each.function for each in aws.deployments]
    assert moved == [aws_name("canary"), aws_name("processor"), aws_name("webhook")]


def test_a_release_that_is_already_live_only_gets_a_visit(
    aws: Aws, roll: Callable[..., None], capsys: pytest.CaptureFixture[str]
) -> None:
    aws.aliases = everything_on("8")

    roll()

    assert (aws.visits, aws.deployments) == ([0], [])
    assert capsys.readouterr().out.splitlines()[-1] == "Every function already has this release."


def test_a_new_environment_that_does_not_work_is_an_error(
    aws: Aws, roll: Callable[..., None]
) -> None:
    aws.aliases = everything_on("8")
    aws.visit_fails = lambda _: True

    with pytest.raises(SystemExit, match="The canary failed"):
        roll()


def test_a_preview_has_no_alarm_to_wait_for(aws: Aws, roll: Callable[..., None]) -> None:
    roll(alarm=None)

    assert aws.now == SHIFT_SECONDS + VISIT_SECONDS
    assert aws.aliases == everything_on("8")


class Body(BytesIO):
    def stream(self) -> Iterator[bytes]:
        yield self.read()


def aws_says(status: int, **answer: str) -> AWSResponse:
    body = Body(json.dumps(answer).encode())
    return AWSResponse("https://codedeploy.example.com", status, HTTPHeaders(), body)


def test_a_busy_codedeploy_gets_the_same_request_again(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr("botocore.endpoint.time.sleep", waits.append)
    _, codedeploy, _ = roll_out.connect()
    busy = [aws_says(400, __type="ThrottlingException", message="Rate exceeded") for _ in range(8)]
    answers = iter([*busy, aws_says(200, deploymentId="d-1")])
    events: Any = codedeploy.meta.events
    events.register("before-send.codedeploy.CreateDeployment", lambda **_: next(answers))

    assert codedeploy.create_deployment(applicationName="any")["deploymentId"] == "d-1"
    assert len(waits) == len(busy)
