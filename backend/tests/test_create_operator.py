import sys
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any

import boto3
import pytest
import segno
from moto import mock_aws

import create_operator

if TYPE_CHECKING:
    from mypy_boto3_cognito_idp import CognitoIdentityProviderClient

PAGE = "https://evergreen.example/operator"
Run = Callable[..., str]


class Cognito:
    def __init__(self, client: CognitoIdentityProviderClient) -> None:
        self.client = client
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.pool = self.make_pool("staging")
        client.meta.events.register("provide-client-params.cognito-identity-provider", self.note)

    def note(self, params: dict[str, Any], model: Any, **_: object) -> None:  # noqa: ANN401
        self.calls.append((model.name, params))

    def make_pool(self, environment: str, *clients: str) -> str:
        pool = self.client.create_user_pool(PoolName=f"evergreen-{environment}-users")
        pool_id = pool["UserPool"]["Id"]
        self.client.create_group(UserPoolId=pool_id, GroupName="operator")
        for name in clients or ("api", "operator"):
            self.client.create_user_pool_client(
                UserPoolId=pool_id,
                ClientName=name,
                ExplicitAuthFlows=["ALLOW_ADMIN_USER_PASSWORD_AUTH"],
                CallbackURLs=[PAGE],
            )
        return pool_id

    @property
    def users(self) -> list[str]:
        return [user["Username"] for user in self.client.list_users(UserPoolId=self.pool)["Users"]]

    @property
    def operators(self) -> list[str]:
        answer = self.client.list_users_in_group(UserPoolId=self.pool, GroupName="operator")
        return [user["Username"] for user in answer["Users"]]


@pytest.fixture
def cognito(monkeypatch: pytest.MonkeyPatch) -> Iterator[Cognito]:
    with mock_aws():
        client = boto3.client("cognito-idp")
        monkeypatch.setattr(boto3, "client", lambda _: client)
        yield Cognito(client)


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Run:
    def go(*words: str, codes: tuple[str, ...] = ("123456",)) -> str:
        typed = iter(codes)

        def answer(_: str) -> str:
            try:
                return next(typed)
            except StopIteration:
                raise KeyboardInterrupt from None

        monkeypatch.setattr("builtins.input", answer)
        monkeypatch.setattr(sys, "argv", ["create_operator.py", *words])
        create_operator.main()
        return capsys.readouterr().out

    return go


def test_an_operator_gets_the_role_after_the_second_factor(cognito: Cognito, run: Run) -> None:
    said = run("staging", "ada", codes=("123 456",))

    assert cognito.operators == ["ada"]
    names = [name for name, _ in cognito.calls]
    order = ["VerifySoftwareToken", "AdminSetUserMFAPreference", "AdminAddUserToGroup"]
    assert [name for name in names if name in order] == order
    preference = dict(cognito.calls)["AdminSetUserMFAPreference"]
    assert preference["SoftwareTokenMfaSettings"] == {"Enabled": True, "PreferredMfa": True}
    assert "ada is an operator of staging now." in said
    assert PAGE in said


def test_the_password_on_the_screen_only_works_once(cognito: Cognito, run: Run) -> None:
    said = run("staging", "ada")

    passwords = [params for name, params in cognito.calls if name == "AdminSetUserPassword"]
    assert [each["Permanent"] for each in passwords] == [True, False]
    first, second = (each["Password"] for each in passwords)
    assert first not in said
    assert second in said
    user = cognito.client.admin_get_user(UserPoolId=cognito.pool, Username="ada")
    assert user["UserStatus"] == "FORCE_CHANGE_PASSWORD"
    names = [name for name, _ in cognito.calls]
    assert names.index("AdminUserGlobalSignOut") > names.index("AdminInitiateAuth")


def test_a_wrong_code_can_be_corrected(
    cognito: Cognito, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    right = cognito.client.verify_software_token
    errors = cognito.client.exceptions
    wrong = iter([errors.CodeMismatchException, errors.EnableSoftwareTokenMFAException])

    def verify(**sent: str) -> Any:  # noqa: ANN401
        if sent["UserCode"] == "000000":
            raise next(wrong)({"Error": {}}, "VerifySoftwareToken")
        if sent["UserCode"] == "111111":
            return {"Status": "ERROR"}
        return right(**sent)

    monkeypatch.setattr(cognito.client, "verify_software_token", verify)

    said = run("staging", "ada", codes=("000000", "000000", "111111", "none", "123456"))

    assert said.count("That isn't the right code.") == 4
    assert cognito.operators == ["ada"]


@pytest.mark.parametrize(
    ("codes", "stop"), [((), KeyboardInterrupt), (("no",) * 5, SystemExit)], ids=["left", "wrong"]
)
def test_nobody_is_left_behind_without_a_second_factor(
    cognito: Cognito, run: Run, codes: tuple[str, ...], stop: type[BaseException]
) -> None:
    with pytest.raises(stop):
        run("staging", "ada", codes=codes)

    assert (cognito.users, cognito.operators) == ([], [])


def test_a_second_login_with_the_same_name_has_to_be_wanted(cognito: Cognito, run: Run) -> None:
    run("staging", "ada")

    with pytest.raises(SystemExit, match="ada already exists"):
        run("staging", "ada")
    assert cognito.operators == ["ada"]

    assert "ada is an operator" in run("staging", "ada", "--replace")
    assert cognito.operators == ["ada"]
    assert "bob is an operator" in run("staging", "bob", "--replace")


@pytest.mark.parametrize("name", ["demo-ada", "ada@example.com", "Ada", "a", "-ada", ""])
def test_some_names_are_refused(cognito: Cognito, run: Run, name: str) -> None:
    with pytest.raises(SystemExit):
        run("staging", name)

    assert cognito.calls == []


def test_the_environment_needs_a_login_page(cognito: Cognito, run: Run) -> None:
    cognito.make_pool("pr-12", "api")

    for environment in ("pr-12", "pr-13"):
        with pytest.raises(SystemExit, match=f"{environment} has no login page"):
            run(environment, "ada")


def test_a_login_never_goes_into_a_lookalike(cognito: Cognito, run: Run) -> None:
    cognito.make_pool("staging")

    with pytest.raises(SystemExit, match="2 user pools are called evergreen-staging-users"):
        run("staging", "ada")

    assert cognito.users == []


def test_the_app_knows_which_environment_a_code_is_for(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    addresses = []
    draw = segno.make_qr

    def make_qr(text: str) -> segno.QRCode:
        addresses.append(text)
        return draw(text)

    monkeypatch.setattr(segno, "make_qr", make_qr)

    create_operator.show_key("JBSWY3DP", "staging", "ada")

    *picture, explanation = capsys.readouterr().out.splitlines()
    issuer = "Evergreen%20staging"
    assert addresses == [f"otpauth://totp/{issuer}:ada?secret=JBSWY3DP&issuer={issuer}"]
    assert all(line.startswith("\x1b[97;40m") and line.endswith("\x1b[0m") for line in picture)
    assert explanation.endswith("JBSWY3DP")
