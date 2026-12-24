import os

from aws_lambda_powertools import Logger

logger = Logger(release=os.environ.get("RELEASE"))
