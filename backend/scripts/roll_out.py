import argparse
import json
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING, Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from evergreen.entry import START_CHECK

if TYPE_CHECKING:
    from mypy_boto3_cloudwatch import CloudWatchClient
    from mypy_boto3_codedeploy import CodeDeployClient
    from mypy_boto3_lambda import LambdaClient

PAUSE_SECONDS = 10
IDLE_WITHIN_SECONDS = 600
QUIET_WITHIN_SECONDS = 300
LAST_LOOK_SECONDS = 120
BACK_WITHIN_SECONDS = 600
LONGEST_VISIT_SECONDS = 200
CODEDEPLOY_ATTEMPTS = 10
ENDED = ("Failed", "Stopped", "Succeeded")


class BrokenReleaseError(Exception):
    pass


@dataclass(frozen=True)
class Function:
    group: str
    name: str
    alias: str
    version: str


@dataclass(frozen=True)
class Release:
    commit: str
    application: str
    alarm: str | None
    functions: tuple[Function, ...]

    @property
    def step_by_step(self) -> bool:
        return self.alarm is not None

    @property
    def canary(self) -> Function:
        return next(each for each in self.functions if each.group == "canary")


def read(output: Mapping[str, Any]) -> Release:
    functions = tuple(Function(group, **each) for group, each in output["functions"].items())
    return Release(output["release"], output["application"], output["alarm"], functions)


class Rollout:
    def __init__(
        self,
        release: Release,
        functions: LambdaClient,
        deployments: CodeDeployClient,
        alarms: CloudWatchClient,
    ) -> None:
        self.release = release
        self.functions = functions
        self.deployments = deployments
        self.alarms = alarms
        self.running: dict[str, Function] = {}

    def run(self) -> None:
        self.check_that_it_starts()
        self.wait_until_idle()
        live = {each: self.live_versions(each)[0] for each in self.release.functions}
        moving = {each: version for each, version in live.items() if version != each.version}
        if not moving:
            print("Every function already has this release.")
            self.visit()
            return

        self.wait_for_quiet()
        self.move(moving)
        print(f"Release {self.release.commit} has all the traffic.")

    def live_versions(self, function: Function) -> list[str]:
        alias = self.functions.get_alias(FunctionName=function.name, Name=function.alias)
        others = alias.get("RoutingConfig", {}).get("AdditionalVersionWeights", {})
        return [alias["FunctionVersion"], *others]

    def check_that_it_starts(self) -> None:
        functions = self.release.functions
        with ThreadPoolExecutor(len(functions)) as pool:
            problems = [problem for problem in pool.map(self.start_problem, functions) if problem]
        if problems:
            raise BrokenReleaseError("\n".join(["The new release doesn't start.", *problems]))
        print("The new version of every function starts.")

    def start_problem(self, function: Function) -> str | None:
        answer = self.functions.invoke(
            FunctionName=function.name,
            Qualifier=function.version,
            Payload=json.dumps(START_CHECK).encode(),
        )
        said = json.loads(answer["Payload"].read())
        if said == {"release": self.release.commit}:
            return None
        return f"{function.name}: {said.get('errorMessage', said)}"

    def wait_until_idle(self) -> None:
        for _ in range(IDLE_WITHIN_SECONDS // PAUSE_SECONDS):
            if not any(self.is_moving(each) for each in self.release.functions):
                return
            sleep(PAUSE_SECONDS)
        raise BrokenReleaseError("The traffic is still moving to another release.")

    def is_moving(self, function: Function) -> bool:
        group = self.deployments.get_deployment_group(
            applicationName=self.release.application, deploymentGroupName=function.group
        )["deploymentGroupInfo"]
        last = group.get("lastAttemptedDeployment")
        return last is not None and last["status"] not in ENDED

    def alarm_state(self) -> str:
        if self.release.alarm is None:
            return "OK"
        [alarm] = self.alarms.describe_alarms(AlarmNames=[self.release.alarm])["MetricAlarms"]
        return alarm["StateValue"]

    def wait_for_quiet(self) -> None:
        for _ in range(QUIET_WITHIN_SECONDS // PAUSE_SECONDS):
            if self.alarm_state() == "OK":
                return
            sleep(PAUSE_SECONDS)
        raise BrokenReleaseError(f"{self.release.alarm} is on, although nothing has moved yet.")

    def move(self, moving: Mapping[Function, str]) -> None:
        started = monotonic()
        try:
            self.shift(moving)
            self.look_once_more()
        except (BotoCoreError, BrokenReleaseError, ClientError) as problem:
            if self.release.step_by_step:
                self.stop_everything()
            if left := self.bring_back(moving):
                result = f"These functions still have the new release: {', '.join(left)}."
            else:
                seconds = round(monotonic() - started)
                result = (
                    f"The old release has all the traffic again, {seconds} seconds after the start."
                )
            raise BrokenReleaseError(
                f"{problem}\n{result} docs/runbooks/bad-release.md shows what to do."
            ) from problem

    def shift(self, moving: Mapping[Function, str]) -> None:
        for function, old in moving.items():
            self.running[self.start(function, old)] = function
        print(f"The traffic of {len(moving)} functions is moving.")
        while self.running:
            self.visit()
            if problems := self.ended_badly():
                raise BrokenReleaseError("\n".join(sorted(problems)))

    def visit(self) -> None:
        canary = self.release.canary
        answer = self.functions.invoke(
            FunctionName=canary.name, Qualifier=canary.version, Payload=b"{}"
        )
        if "FunctionError" in answer:
            problem = json.loads(answer["Payload"].read())["errorMessage"]
            raise BrokenReleaseError(f"The canary failed. {problem}")

    def start(self, function: Function, old: str) -> str:
        change = {
            "Name": function.name,
            "Alias": function.alias,
            "CurrentVersion": old,
            "TargetVersion": function.version,
        }
        resource = {function.group: {"Type": "AWS::Lambda::Function", "Properties": change}}
        content = json.dumps({"version": 0.0, "Resources": [resource]})
        started = self.deployments.create_deployment(
            applicationName=self.release.application,
            deploymentGroupName=function.group,
            description=self.release.commit,
            revision={
                "revisionType": "AppSpecContent",
                "appSpecContent": {
                    "content": content,
                    "sha256": sha256(content.encode()).hexdigest(),
                },
            },
        )
        return started["deploymentId"]

    def ended_badly(self) -> set[str]:
        problems = set()
        for deployment in list(self.running):
            info = self.deployments.get_deployment(deploymentId=deployment)["deploymentInfo"]
            if info["status"] in ENDED:
                del self.running[deployment]
                if info["status"] != "Succeeded":
                    reason = info.get("errorInformation", {}).get("message")
                    problems.add(reason or f"{deployment} ended as {info['status']}.")
        return problems

    def look_once_more(self) -> None:
        ends = monotonic() + (LAST_LOOK_SECONDS if self.release.step_by_step else 0)
        while True:
            self.visit()
            if self.alarm_state() == "ALARM":
                raise BrokenReleaseError(f"{self.release.alarm} is on.")
            if monotonic() >= ends:
                return

    def stop_everything(self) -> None:
        for deployment, function in self.running.items():
            try:
                self.deployments.stop_deployment(deploymentId=deployment, autoRollbackEnabled=True)
            except self.deployments.exceptions.DeploymentAlreadyCompletedException:
                continue
            except (BotoCoreError, ClientError) as problem:
                print(f"{function.name} couldn't be stopped. {problem}")

    def bring_back(self, moving: Mapping[Function, str]) -> list[str]:
        left = dict(moving)
        ends = monotonic() + BACK_WITHIN_SECONDS
        while left := {each: old for each, old in left.items() if not self.is_back(each, old)}:
            if monotonic() >= ends:
                break
            sleep(PAUSE_SECONDS)
        return [each.name for each in left]

    def is_back(self, function: Function, old: str) -> bool:
        try:
            if self.is_moving(function):
                return False
            if self.live_versions(function) != [old]:
                self.functions.update_alias(
                    FunctionName=function.name,
                    Name=function.alias,
                    FunctionVersion=old,
                    RoutingConfig={"AdditionalVersionWeights": {}},
                )
        except (BotoCoreError, ClientError) as problem:
            print(f"{function.name} couldn't go back yet. {problem}")
            return False
        return True


def connect() -> tuple[LambdaClient, CodeDeployClient, CloudWatchClient]:
    visits = Config(read_timeout=LONGEST_VISIT_SECONDS)
    patient = Config(retries={"mode": "standard", "total_max_attempts": CODEDEPLOY_ATTEMPTS})
    return (
        boto3.client("lambda", config=visits),
        boto3.client("codedeploy", config=patient),
        boto3.client("cloudwatch"),
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Shift the traffic to the release that Terraform just put next to the old one."
    )
    parser.add_argument("rollout", type=Path, help="JSON file with Terraform's output `rollout`")
    release = read(json.loads(parser.parse_args().rollout.read_text()))
    try:
        Rollout(release, *connect()).run()
    except BrokenReleaseError as problem:
        raise SystemExit(str(problem)) from problem


if __name__ == "__main__":
    main()
