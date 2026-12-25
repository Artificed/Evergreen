import logging
import os
from contextlib import suppress

import boto3
from aws_lambda_powertools.logging import correlation_paths
from aws_lambda_powertools.utilities.parameters import SSMProvider
from mangum import Mangum
from mangum.types import LambdaContext, LambdaEvent

from evergreen.adapters.aws import FAIL_FAST, read_secret
from evergreen.adapters.cognito_users import CognitoUsers
from evergreen.adapters.demo_table import DemoLimits, DemoTable
from evergreen.adapters.health_table import HealthTable
from evergreen.adapters.lists import Lists
from evergreen.adapters.login_page import LoginPage
from evergreen.adapters.model_budget import ModelBudget
from evergreen.adapters.plan_change_table import PlanChangeTable
from evergreen.adapters.question_table import QuestionTable
from evergreen.adapters.sqs import DeadLetterQueue, QuestionQueue, SqsEventQueue
from evergreen.adapters.step_functions import LatePayments
from evergreen.adapters.stripe_client import MissingStripeKeyError, client_from_parameter
from evergreen.adapters.stripe_demo import StripeCards, StripeClocks, StripeDemoCustomers
from evergreen.adapters.stripe_subscriptions import StripePages, StripeSubscriptions
from evergreen.adapters.wait_table import WaitTable
from evergreen.api.app import app
from evergreen.api.demo import DemoAccounts
from evergreen.api.demo_controls import DemoControls
from evergreen.api.experiments import Experiments
from evergreen.api.idempotency import SavedAnswers
from evergreen.api.origin_check import OriginCheckMiddleware
from evergreen.api.questions import Questions
from evergreen.api.refunds import Refunds
from evergreen.api.services import Services
from evergreen.api.subscriptions import Subscriptions
from evergreen.clock import now
from evergreen.entry import entry
from evergreen.time_left import TimeLeft

STRIPE_READ_SECONDS = 10

logging.getLogger().setLevel(logging.ERROR)

parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))
time_left = TimeLeft()
stripe_client = client_from_parameter(
    parameters, os.environ["STRIPE_KEY_PARAMETER"], STRIPE_READ_SECONDS, time_left
)
with suppress(MissingStripeKeyError):
    stripe_client()


def connect_services() -> Services:
    dynamodb = boto3.client("dynamodb", config=FAIL_FAST)
    sqs = boto3.client("sqs", config=FAIL_FAST)
    table = os.environ["TABLE_NAME"]
    store, demo = QuestionTable(dynamodb, table), DemoTable(dynamodb, table)
    billing, changes = StripeSubscriptions(stripe_client), PlanChangeTable(dynamodb, table)
    customers = StripeDemoCustomers(stripe_client, os.environ["ENVIRONMENT"])
    users = CognitoUsers(
        boto3.client("cognito-idp", config=FAIL_FAST),
        os.environ["USER_POOL_ID"],
        os.environ["USER_POOL_CLIENT_ID"],
    )
    return Services(
        accounts=DemoAccounts(
            limits=DemoLimits(dynamodb, table),
            stripe=customers,
            store=store,
            users=users,
            clock=now,
        ),
        controls=DemoControls(
            clocks=StripeClocks(stripe_client),
            cards=StripeCards(stripe_client),
            billing=billing,
            changes=changes,
            store=demo,
            clock=now,
        ),
        experiments=Experiments(
            timeline=store,
            store=demo,
            queue=SqsEventQueue(sqs, os.environ["QUEUE_URL"]),
            marks=customers,
            clock=now,
        ),
        subscriptions=Subscriptions(
            pages=StripePages(stripe_client, os.environ["PAGE_URL"]),
            billing=billing,
            changes=changes,
            store=store,
            clock=now,
        ),
        questions=Questions(
            store=store,
            budget=ModelBudget(dynamodb, table),
            queue=QuestionQueue(sqs, os.environ["QUESTIONS_URL"]),
            clock=now,
        ),
        refunds=Refunds(store=store, billing=billing, changes=changes, clock=now),
        store=store,
        lists=Lists(dynamodb, table),
        waits=WaitTable(dynamodb, table),
        late_payments=LatePayments(
            boto3.client("stepfunctions", config=FAIL_FAST), os.environ["LATE_PAYMENTS_ARN"]
        ),
        dead_letters=DeadLetterQueue(
            sqs,
            os.environ["DEAD_LETTERS_URL"],
            os.environ["DEAD_LETTERS_ARN"],
            os.environ["QUEUE_ARN"],
        ),
        reports=HealthTable(dynamodb, table),
        users=users,
        login_page=LoginPage(
            os.environ["LOGIN_URL"],
            os.environ["OPERATOR_CLIENT_ID"],
            os.environ["OPERATOR_PAGE_URL"],
        ),
        saved_answers=SavedAnswers(dynamodb, os.environ["IDEMPOTENCY_TABLE_NAME"]),
        visitor_secret=lambda: read_secret(parameters, os.environ["VISITOR_SECRET_PARAMETER"]),
        clock=now,
    )


app.state.services = connect_services()
respond = Mangum(
    OriginCheckMiddleware(app, os.environ["ORIGIN_SECRET_HASHES"].split(",")),
    lifespan="off",
    text_mime_types=["application/json", "application/problem+json"],
)


@entry(correlation_paths.API_GATEWAY_HTTP)
def handler(event: LambdaEvent, context: LambdaContext) -> dict[str, object]:
    time_left.follow(context)
    return respond(event, context)
