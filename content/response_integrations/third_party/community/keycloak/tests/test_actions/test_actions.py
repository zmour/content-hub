from __future__ import annotations

from typing import TYPE_CHECKING

from TIPCommon.base.action import ExecutionState

from keycloak.actions.ping import Ping
from keycloak.actions.search_admin_events import SearchAdminEvents
from keycloak.actions.search_user_events import SearchUserEvents

if TYPE_CHECKING:
    from collections.abc import Callable

    from keycloak.tests.conftest import ProductSession

PARAMETERS = {"Hours Back": "24", "Max Results To Return": "50"}


def _gets(session: ProductSession) -> list:
    return [r.request for r in session.request_history if r.request.method.value == "GET"]


def test_ping(run: Callable, answers: list) -> None:
    answers.append((
        200,
        [
            {
                "id": "e1",
                "time": 1796119200000,
                "type": "LOGIN_ERROR",
                "realmId": "r1",
                "clientId": "app",
                "userId": "u1",
                "ipAddress": "203.0.113.10",
                "error": "invalid_user_credentials",
                "details": {"username": "jane"},
            }
        ],
    ))
    assert run(Ping).execution_state == ExecutionState.COMPLETED


def test_ping_wrong_credentials(run: Callable, answers: list) -> None:
    answers.append((401, {"message": "Unauthorized"}))
    action = run(Ping)
    assert action.execution_state == ExecutionState.FAILED
    assert "test-value" not in action.error_output_message + action.output_message


def test_search_user_events_retries_and_reads_all_pages(run: Callable, session: ProductSession, answers: list) -> None:
    pages = [
        [
            {
                "id": "e1",
                "time": 1796119200000,
                "type": "LOGIN_ERROR",
                "realmId": "r1",
                "clientId": "app",
                "userId": "u1",
                "ipAddress": "203.0.113.10",
                "error": "invalid_user_credentials",
                "details": {"username": "jane"},
            }
        ]
    ]
    answers.extend([(429, {}), *((200, page) for page in pages)])
    action = run(SearchUserEvents, PARAMETERS)
    assert action.execution_state == ExecutionState.COMPLETED
    assert action.output_message.startswith("Found 1 user events")
    assert len(action.json_results) == 1
    requests = _gets(session)
    assert len(requests) == len(pages) + 1
    assert all(r.url.path == "/admin/realms/test-value/events" for r in requests)


def test_search_user_events_refuses_a_wrong_period(run: Callable) -> None:
    action = run(SearchUserEvents, {"Hours Back": "0", "Max Results To Return": "50"})
    assert action.execution_state == ExecutionState.FAILED


def test_search_admin_events_retries_and_reads_all_pages(run: Callable, session: ProductSession, answers: list) -> None:
    pages = [
        [
            {
                "id": "a1",
                "time": 1796119200000,
                "realmId": "r1",
                "authDetails": {"realmId": "r0", "clientId": "c1", "userId": "u2", "ipAddress": "203.0.113.20"},
                "operationType": "CREATE",
                "resourceType": "REALM_ROLE_MAPPING",
                "resourcePath": "users/u1/role-mappings/realm",
            }
        ]
    ]
    answers.extend([(429, {}), *((200, page) for page in pages)])
    action = run(SearchAdminEvents, PARAMETERS)
    assert action.execution_state == ExecutionState.COMPLETED
    assert action.output_message.startswith("Found 1 admin events")
    assert len(action.json_results) == 1
    requests = _gets(session)
    assert len(requests) == len(pages) + 1
    assert all(r.url.path == "/admin/realms/test-value/admin-events" for r in requests)


def test_search_admin_events_refuses_a_wrong_period(run: Callable) -> None:
    action = run(SearchAdminEvents, {"Hours Back": "0", "Max Results To Return": "50"})
    assert action.execution_state == ExecutionState.FAILED
