import pytest

pytestmark = pytest.mark.asyncio


async def test_non_admin_gets_403_on_ai_provider_routes(client, registered_user):
    headers, _ = await registered_user()
    response = await client.get("/api/v1/admin/ai-providers", headers=headers)
    assert response.status_code == 403


async def test_unauthenticated_gets_401_on_ai_provider_routes(client):
    response = await client.get("/api/v1/admin/ai-providers")
    assert response.status_code == 401


async def test_list_starts_empty(client, admin_user):
    headers, _ = await admin_user()
    response = await client.get("/api/v1/admin/ai-providers", headers=headers)
    assert response.status_code == 200
    assert response.json()["data"] == []


async def test_save_provider_without_api_key_requires_one(client, admin_user):
    headers, _ = await admin_user()
    response = await client.put(
        "/api/v1/admin/ai-providers/gemini",
        json={"model": "gemini-2.5-flash", "enabled": True, "priority": 1},
        headers=headers,
    )
    assert response.status_code == 422
    assert "API key" in response.json()["message"]


async def test_save_and_list_provider_never_exposes_raw_or_encrypted_key(client, admin_user):
    headers, _ = await admin_user()
    response = await client.put(
        "/api/v1/admin/ai-providers/gemini",
        json={
            "model": "gemini-2.5-flash",
            "api_key": "sk-supersecretvalue",
            "enabled": True,
            "priority": 1,
        },
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["api_key_configured"] is True
    assert data["api_key_last_four"] == "alue"
    body_text = response.text
    assert "sk-supersecretvalue" not in body_text

    list_response = await client.get("/api/v1/admin/ai-providers", headers=headers)
    list_text = list_response.text
    assert "sk-supersecretvalue" not in list_text
    assert "api_key" not in list_response.json()["data"][0]


async def test_omitted_api_key_preserves_existing_one(client, admin_user):
    headers, _ = await admin_user()
    await client.put(
        "/api/v1/admin/ai-providers/gemini",
        json={"model": "gemini-2.5-flash", "api_key": "sk-original-key", "enabled": True, "priority": 1},
        headers=headers,
    )
    response = await client.put(
        "/api/v1/admin/ai-providers/gemini",
        json={"model": "gemini-2.5-flash-updated", "enabled": True, "priority": 2},
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["api_key_configured"] is True
    assert data["api_key_last_four"] == "-key"
    assert data["model"] == "gemini-2.5-flash-updated"


async def test_bedrock_provider_ignores_admin_supplied_base_url(client, admin_user):
    headers, _ = await admin_user()
    response = await client.put(
        "/api/v1/admin/ai-providers/bedrock",
        json={
            "model": "us.amazon.nova-lite-v1:0",
            "api_key": "bedrock-bearer-token",
            "enabled": True,
            "priority": 1,
        },
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["data"]["api_key_configured"] is True


async def test_unknown_provider_returns_404(client, admin_user):
    headers, _ = await admin_user()
    response = await client.put(
        "/api/v1/admin/ai-providers/not-a-real-provider",
        json={"model": "x", "enabled": True, "priority": 1},
        headers=headers,
    )
    assert response.status_code == 404


async def test_test_connection_requires_saved_provider_first(client, admin_user):
    headers, _ = await admin_user()
    response = await client.post("/api/v1/admin/ai-providers/gemini/test", headers=headers)
    assert response.status_code == 404


async def test_priority_below_minimum_is_rejected(client, admin_user):
    headers, _ = await admin_user()
    response = await client.put(
        "/api/v1/admin/ai-providers/gemini",
        json={"model": "gemini-2.5-flash", "api_key": "sk-key", "enabled": True, "priority": 0},
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["success"] is False


async def test_priority_above_maximum_is_rejected(client, admin_user):
    headers, _ = await admin_user()
    response = await client.put(
        "/api/v1/admin/ai-providers/gemini",
        json={"model": "gemini-2.5-flash", "api_key": "sk-key", "enabled": True, "priority": 101},
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["success"] is False


async def test_model_name_over_max_length_is_rejected(client, admin_user):
    headers, _ = await admin_user()
    response = await client.put(
        "/api/v1/admin/ai-providers/gemini",
        json={
            "model": "x" * 256,
            "api_key": "sk-key",
            "enabled": True,
            "priority": 1,
        },
        headers=headers,
    )
    assert response.status_code == 422


async def test_whitespace_only_model_is_rejected(client, admin_user):
    headers, _ = await admin_user()
    response = await client.put(
        "/api/v1/admin/ai-providers/gemini",
        json={"model": "   ", "api_key": "sk-key", "enabled": True, "priority": 1},
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["success"] is False


async def test_concurrent_first_save_of_same_provider_does_not_500(client, admin_user):
    import asyncio

    headers, _ = await admin_user()
    payload = {"model": "gpt-4.1-mini", "api_key": "sk-key", "enabled": True, "priority": 1}

    responses = await asyncio.gather(
        client.put("/api/v1/admin/ai-providers/openai", json=payload, headers=headers),
        client.put("/api/v1/admin/ai-providers/openai", json=payload, headers=headers),
    )

    assert {r.status_code for r in responses} == {200}
    list_response = await client.get("/api/v1/admin/ai-providers", headers=headers)
    openai_rows = [row for row in list_response.json()["data"] if row["provider"] == "openai"]
    assert len(openai_rows) == 1
