import secrets
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from evergreen.domain.demo import DEMO_PREFIX

if TYPE_CHECKING:
    from mypy_boto3_cognito_idp import CognitoIdentityProviderClient
    from mypy_boto3_cognito_idp.type_defs import AuthenticationResultTypeTypeDef

GUESTS = "guest"


class SessionOverError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Tokens:
    access: str = field(repr=False)
    refresh: str = field(repr=False)
    expires_in: int


def read_tokens(result: AuthenticationResultTypeTypeDef) -> Tokens:
    return Tokens(result["AccessToken"], result["RefreshToken"], result["ExpiresIn"])


class CognitoUsers:
    def __init__(self, client: CognitoIdentityProviderClient, pool_id: str, client_id: str) -> None:
        self._client = client
        self._pool_id = pool_id
        self._client_id = client_id

    def create_guest(self, customer_id: str) -> None:
        self._client.admin_create_user(
            UserPoolId=self._pool_id, Username=customer_id, MessageAction="SUPPRESS"
        )
        self._client.admin_add_user_to_group(
            UserPoolId=self._pool_id, Username=customer_id, GroupName=GUESTS
        )

    def sign_in(self, customer_id: str) -> Tokens:
        password = f"Aa1!{secrets.token_urlsafe(48)}"
        try:
            self._client.admin_set_user_password(
                UserPoolId=self._pool_id, Username=customer_id, Password=password, Permanent=True
            )
        except self._client.exceptions.UserNotFoundException as error:
            raise SessionOverError from error
        answer = self._client.admin_initiate_auth(
            UserPoolId=self._pool_id,
            ClientId=self._client_id,
            AuthFlow="ADMIN_USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": customer_id, "PASSWORD": password},
        )
        if "ChallengeName" in answer:
            raise SessionOverError
        return read_tokens(answer["AuthenticationResult"])

    def refresh(self, token: str) -> Tokens:
        errors = self._client.exceptions
        try:
            answer = self._client.get_tokens_from_refresh_token(
                RefreshToken=token, ClientId=self._client_id
            )
        except (errors.NotAuthorizedException, errors.RefreshTokenReuseException) as error:
            raise SessionOverError from error
        return read_tokens(answer["AuthenticationResult"])


class OldGuests:
    def __init__(self, client: CognitoIdentityProviderClient, pool_id: str) -> None:
        self._client = client
        self._pool_id = pool_id

    def before(self, moment: datetime) -> list[str]:
        pages = self._client.get_paginator("list_users").paginate(
            UserPoolId=self._pool_id, Filter=f'username ^= "{DEMO_PREFIX}"'
        )
        return [
            user["Username"]
            for page in pages
            for user in page["Users"]
            if user["UserCreateDate"] < moment
        ]

    def delete(self, customer_id: str) -> None:
        with suppress(self._client.exceptions.UserNotFoundException):
            self._client.admin_delete_user(UserPoolId=self._pool_id, Username=customer_id)
