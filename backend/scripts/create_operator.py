import argparse
import re
import sys
from contextlib import suppress
from dataclasses import dataclass
from getpass import getpass
from io import StringIO
from typing import TYPE_CHECKING, TypedDict
from urllib.parse import quote, urlencode

import boto3
import segno

from evergreen.domain.demo import DEMO_PREFIX

if TYPE_CHECKING:
    from mypy_boto3_cognito_idp import CognitoIdentityProviderClient

OPERATORS = "operator"
TRIES = 5
WHITE_ON_BLACK = "\x1b[97;40m"
PLAIN = "\x1b[0m"


class User(TypedDict):
    UserPoolId: str
    Username: str


@dataclass(frozen=True)
class Login:
    environment: str
    pool_id: str
    clients: dict[str, str]


def find_login(cognito: CognitoIdentityProviderClient, environment: str) -> Login:
    name = f"evergreen-{environment}-users"
    pages = cognito.get_paginator("list_user_pools").paginate(PaginationConfig={"PageSize": 60})
    pools = [pool["Id"] for page in pages for pool in page["UserPools"] if pool["Name"] == name]
    if len(pools) > 1:
        raise SystemExit(f"{len(pools)} user pools are called {name}. Delete the extra one first.")
    for pool_id in pools:
        answer = cognito.list_user_pool_clients(UserPoolId=pool_id, MaxResults=60)
        clients = {each["ClientName"]: each["ClientId"] for each in answer["UserPoolClients"]}
        if OPERATORS in clients:
            return Login(environment, pool_id, clients)
    raise SystemExit(f"{environment} has no login page for operators. Deploy it first.")


def show_key(key: str, environment: str, name: str) -> None:
    issuer = f"Evergreen {environment}"
    settings = urlencode({"secret": key, "issuer": issuer}, quote_via=quote)
    picture = StringIO()
    segno.make_qr(f"otpauth://totp/{quote(issuer)}:{name}?{settings}").terminal(
        picture, compact=True
    )
    for line in picture.getvalue().splitlines():
        print(f"{WHITE_ON_BLACK}{line}{PLAIN}")
    print("Scan this with an authenticator app.")


def choose_password(cognito: CognitoIdentityProviderClient, user: User) -> str:
    errors = cognito.exceptions
    print(
        "The password needs 20 characters or more, "
        "with small and capital letters, numbers and symbols."
    )
    for _ in range(TRIES):
        password = getpass("New password: ")
        if getpass("The same again: ") != password:
            print("These two aren't the same.")
            continue
        try:
            cognito.admin_set_user_password(**user, Password=password, Permanent=True)
        except errors.InvalidPasswordException as error:
            print(error.response["Error"]["Message"])
        except errors.InvalidParameterException:
            print("It can't be empty, and it can't start or end with a space.")
        else:
            return password
    raise SystemExit("Without a password there is no new operator.")


def is_right(cognito: CognitoIdentityProviderClient, token: str, code: str) -> bool:
    if not re.fullmatch(r"[0-9]{6}", code):
        return False
    errors = cognito.exceptions
    try:
        answer = cognito.verify_software_token(AccessToken=token, UserCode=code)
    except errors.CodeMismatchException, errors.EnableSoftwareTokenMFAException:
        return False
    return answer["Status"] == "SUCCESS"


def connect_app(
    cognito: CognitoIdentityProviderClient, token: str, environment: str, name: str
) -> None:
    key = cognito.associate_software_token(AccessToken=token)["SecretCode"]
    show_key(key, environment, name)
    for _ in range(TRIES):
        code = "".join(input("The 6 digits that the app shows now: ").split())
        if is_right(cognito, token, code):
            return
        print("That isn't the right code. Wait for the next one.")
    raise SystemExit("The app isn't connected, so there is no new operator.")


def create_operator(cognito: CognitoIdentityProviderClient, login: Login, name: str) -> None:
    user: User = {"UserPoolId": login.pool_id, "Username": name}
    try:
        cognito.admin_create_user(**user, MessageAction="SUPPRESS")
    except cognito.exceptions.UsernameExistsException:
        raise SystemExit(f"{name} already exists. --replace deletes that login first.") from None
    try:
        password = choose_password(cognito, user)
        answer = cognito.admin_initiate_auth(
            UserPoolId=login.pool_id,
            ClientId=login.clients["api"],
            AuthFlow="ADMIN_USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": name, "PASSWORD": password},
        )
        token = answer["AuthenticationResult"]["AccessToken"]
        connect_app(cognito, token, login.environment, name)
        cognito.admin_set_user_mfa_preference(
            **user, SoftwareTokenMfaSettings={"Enabled": True, "PreferredMfa": True}
        )
        cognito.admin_user_global_sign_out(**user)
        cognito.admin_add_user_to_group(**user, GroupName=OPERATORS)
    except BaseException:
        cognito.admin_delete_user(**user)
        raise


def name_of_operator(text: str) -> str:
    if text.startswith(DEMO_PREFIX) or not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", text):
        raise argparse.ArgumentTypeError(
            f"it has small letters, numbers and dashes, and doesn't start with {DEMO_PREFIX}"
        )
    return text


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Make a login for an operator, with an authenticator app as the second factor."
    )
    parser.add_argument("environment", help="staging, production or a preview like pr-12")
    parser.add_argument("name", type=name_of_operator, help="like ada, the logs show it")
    parser.add_argument(
        "--replace", action="store_true", help="delete the login with this name first"
    )
    chosen = parser.parse_args()
    if not sys.stdout.isatty():
        raise SystemExit("Run this in a terminal, because it shows a secret QR code.")

    cognito = boto3.client("cognito-idp")
    login = find_login(cognito, chosen.environment)
    if chosen.replace:
        with suppress(cognito.exceptions.UserNotFoundException):
            cognito.admin_delete_user(UserPoolId=login.pool_id, Username=chosen.name)
    create_operator(cognito, login, chosen.name)

    client = cognito.describe_user_pool_client(
        UserPoolId=login.pool_id, ClientId=login.clients[OPERATORS]
    )["UserPoolClient"]
    print(f"{chosen.name} is an operator of {chosen.environment} now.")
    print(f"They can log in at {client['CallbackURLs'][0]} with the password and the app.")


if __name__ == "__main__":
    main()
