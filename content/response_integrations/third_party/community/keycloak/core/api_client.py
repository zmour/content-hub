from __future__ import annotations

import dataclasses
import time
from typing import TYPE_CHECKING
from urllib.parse import quote

import requests
from TIPCommon.base.utils import CreateSession

from .constants import (
    MAX_ATTEMPTS,
    MAX_RETRY_DELAY,
    PAGE_SIZE,
    REQUEST_TIMEOUT,
    RETRY_STATUS_CODES,
)
from .exceptions import KeycloakError

if TYPE_CHECKING:
    import datetime as dt

    from TIPCommon.types import SingleJson


@dataclasses.dataclass(slots=True)
class IntegrationParameters:
    api_root: str
    realm: str
    client_id: str
    client_secret: str
    verify_ssl: bool


def validate_response(response: requests.Response) -> None:
    """Raise a readable error when the server refuses the request."""
    try:
        response.raise_for_status()
    except requests.HTTPError as error:
        raise KeycloakError(f"{error} {response.text[:300]}") from error


def create_session(params: IntegrationParameters) -> requests.Session:
    session = CreateSession.create_session()
    session.verify = params.verify_ssl
    response = session.post(
        f"{params.api_root.rstrip('/')}/realms/{quote(params.realm, safe='')}/protocol/openid-connect/token",
        data={
            "grant_type": "client_credentials",
            "client_id": params.client_id,
            "client_secret": params.client_secret,
        },
        timeout=REQUEST_TIMEOUT,
    )
    validate_response(response)
    session.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return session


def _ms(moment: dt.datetime) -> int:
    return int(moment.timestamp() * 1000)


class KeycloakApiClient:
    def __init__(self, params: IntegrationParameters) -> None:
        self.api_root: str = params.api_root.rstrip("/")
        self.session: requests.Session = create_session(params)
        self.realm: str = quote(params.realm, safe="")

    def _get(self, path: str, params: SingleJson | None = None) -> SingleJson:
        """GET with retries on rate limits and server errors."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            response = self.session.get(f"{self.api_root}{path}", params=params, timeout=REQUEST_TIMEOUT)
            if response.status_code not in RETRY_STATUS_CODES or attempt == MAX_ATTEMPTS:
                break
            delay = str(response.headers.get("Retry-After", ""))
            time.sleep(min(int(delay) if delay.isdigit() else 2**attempt, MAX_RETRY_DELAY))
        validate_response(response)
        return response.json()

    def _search_rows(self, resource: str, start: dt.datetime, end: dt.datetime, limit: int) -> list[SingleJson]:
        # Newest first is the default order of the API.
        results: list[SingleJson] = []
        while len(results) < limit:
            params = {
                "dateFrom": _ms(start),
                "dateTo": _ms(end),
                "first": len(results),
                "max": PAGE_SIZE,
            }
            rows = self._get(f"/admin/realms/{self.realm}/{resource}", params)
            results.extend(rows)
            if len(rows) < PAGE_SIZE:
                break
        return results[:limit]

    def search_user_events(self, start: dt.datetime, end: dt.datetime, limit: int) -> list[SingleJson]:
        """Return the user events between two dates."""
        return self._search_rows("events", start, end, limit)

    def search_admin_events(self, start: dt.datetime, end: dt.datetime, limit: int) -> list[SingleJson]:
        """Return the admin events between two dates."""
        return self._search_rows("admin-events", start, end, limit)
