import hmac
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from ipaddress import IPv4Address, ip_address, ip_network

DEMO_LASTS = timedelta(hours=24)
DEMOS_A_DAY = 50
DEMOS_A_DAY_FOR_ONE_VISITOR = 10
DEMO_PREFIX = "demo-"
IPV6_NETWORK = 48


class DemoLimitError(Exception):
    pass


class VisitorLimitError(Exception):
    pass


def network(address: str) -> str:
    ip = ip_address(address)
    if isinstance(ip, IPv4Address):
        return str(ip)
    return str(ip_network((ip, IPV6_NETWORK), strict=False))


def visitor(address: str, secret: str, day: date) -> str:
    return hmac.digest(secret.encode(), f"{day} {network(address)}".encode(), sha256).hex()


def day_of(now: datetime) -> date:
    return now.astimezone(UTC).date()
