from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import web
from services import velia_guardian_admin_routes as routes


@pytest.mark.asyncio
async def test_denied_response_not_treated_as_false():
    denial = web.Response(status=401)
    with patch.object(routes.core, "_guard", AsyncMock(return_value=denial)), patch.object(routes.soc, "snapshot") as snapshot:
        assert await routes.status({}) is denial
        snapshot.assert_not_called()


@pytest.mark.asyncio
async def test_nonowner_cannot_read_status():
    with patch.object(routes.core, "_guard", AsyncMock(return_value=None)), patch.object(routes, "is_admin_user", return_value=False), patch.object(routes.soc, "snapshot") as snapshot:
        assert (await routes.status({"velia_admin_session": {"admin_user_id": 123}})).status == 403
        snapshot.assert_not_called()


@pytest.mark.asyncio
async def test_owner_only_no_cache():
    with patch.object(routes.core, "_guard", AsyncMock(return_value=None)), patch.object(routes, "is_admin_user", return_value=True):
        response = await routes.status({"velia_admin_session": {"admin_user_id": 123}})
        assert response.status == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert "current_process" in response.text
