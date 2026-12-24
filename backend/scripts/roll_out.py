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
from botocore.exceptions import BotoCoreError, ClientError

from evergreen.entry import START_CHECK

if TYPE_CHECKING:
    from mypy_boto3_cloudwatch import CloudWatchClient
    from mypy_boto3_codedeploy import CodeDeployClient
    from mypy_boto3_lambda import LambdaClient

PAUSE_SECONDS = 10
QUIET_WITHIN_SECONDS = 300
LAST_LOOK_SECONDS = 120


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

    def run(self) -> None:
        live = {each: self.live_versions(each)[0] for each in self.release.functions}
        moving = {each: version for each, version in live.items() if version != each.version}
        if not moving:
            print("Every function already has this release.")
            return

        self.check_that_it_starts()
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
            raise SystemExit("\n".join(["The new release doesn't start.", *problems]))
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
        raise SystemExit(f"{self.release.alarm} is on, although nothing has moved yet.")

    def move(self, moving: Mapping[Function, str]) -> None:
        started = monotonic()
        running: set[str] = set()
        try:
            self.shift(moving, running)
            self.look_once_more()
        except (BotoCoreError, BrokenReleaseError, ClientError) as problem:
            self.wait_for(running)
            self.bring_back(moving)
            seconds = round(monotonic() - started)
            raise SystemExit(
                f"{problem}\nThe old release has all the traffic again, {seconds} seconds after the"
                " start. docs/runbooks/bad-release.md shows how to find the error."
            ) from problem

    def shift(self, moving: Mapping[Function, str], running: set[str]) -> None:
        for function, old in moving.items():
            running.add(self.start(function, old))
        print(f"The traffic of {len(running)} functions is moving.")
        if problems := self.wait_for(running):
            raise BrokenReleaseError("\n".join(sorted(problems)))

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

    def wait_for(self, running: set[str]) -> set[str]:
        problems = set()
        while running:
            sleep(PAUSE_SECONDS)
            for deployment in sorted(running):
                info = self.deployments.get_deployment(deploymentId=deployment)["deploymentInfo"]
                if info["status"] in ("Failed", "Stopped"):
                    problems.add(info["errorInformation"]["message"])
                if info["status"] in ("Failed", "Stopped", "Succeeded"):
                    running.remove(deployment)
        return problems

    def look_once_more(self) -> None:
        if self.release.alarm is None:
            return
        for _ in range(LAST_LOOK_SECONDS // PAUSE_SECONDS):
            sleep(PAUSE_SECONDS)
            if self.alarm_state() == "ALARM":
                raise BrokenReleaseError(f"{self.release.alarm} is on.")

    def bring_back(self, moving: Mapping[Function, str]) -> None:
        for function, old in moving.items():
            if self.live_versions(function) != [old]:
                self.functions.update_alias(
                    FunctionName=function.name,
                    Name=function.alias,
                    FunctionVersion=old,
                    RoutingConfig={"AdditionalVersionWeights": {}},
                )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Shift the traffic to the release that Terraform just put next to the old one."
    )
    parser.add_argument("rollout", type=Path, help="JSON file with Terraform's output `rollout`")
    release = read(json.loads(parser.parse_args().rollout.read_text()))
    clients = boto3.client("lambda"), boto3.client("codedeploy"), boto3.client("cloudwatch")
    Rollout(release, *clients).run()


if __name__ == "__main__":
    main()
