import asyncio
import os

import boto3

from app.services.ai.provider import AIProvider


class BedrockProvider(AIProvider):
    """Quiz-generation adapter calling a foundation model through Amazon Bedrock.

    Only `generate()` talks to Bedrock. `embed()` delegates to `embedding_delegate`
    (the app's normal AI_PROVIDER) because document chunks are already embedded and
    stored in pgvector with that model's vector space -- switching it here would
    break RAG similarity search against existing rows.
    """

    def __init__(
        self,
        model_id: str,
        region_name: str,
        embedding_delegate: AIProvider,
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
        aws_session_token: str | None = None,
        aws_bearer_token_bedrock: str | None = None,
    ) -> None:
        self._model_id = model_id
        self._embedding_delegate = embedding_delegate
        self.last_usage: dict | None = None
        session_kwargs: dict[str, str] = {"region_name": region_name}
        if aws_bearer_token_bedrock:
            # botocore reads this bearer token exclusively from the process
            # environment (there is no client-constructor equivalent), and it
            # supersedes SigV4 access-key auth for Bedrock invoke calls.
            os.environ["AWS_BEARER_TOKEN_BEDROCK"] = aws_bearer_token_bedrock
        elif aws_access_key_id and aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = aws_access_key_id
            session_kwargs["aws_secret_access_key"] = aws_secret_access_key
            if aws_session_token:
                session_kwargs["aws_session_token"] = aws_session_token
        # Neither bearer token nor explicit keys -> boto3 falls back to its
        # default chain (CLI profile, instance/ECS role, etc.).
        self._client = boto3.client("bedrock-runtime", **session_kwargs)

    async def generate(
        self,
        prompt: str,
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
        response_schema: dict | None = None,
    ) -> str:
        # response_schema is ignored: Bedrock's Converse API has no cross-model JSON
        # Schema constraint, so the caller's own parse/validate/retry loop covers it
        # (see AIProvider.generate's contract for providers that can't enforce it).
        return await asyncio.to_thread(self._converse, prompt, max_tokens, temperature)

    def _converse(self, prompt: str, max_tokens: int, temperature: float) -> str:
        response = self._client.converse(
            modelId=self._model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": max_tokens, "temperature": temperature},
        )
        usage = response.get("usage") or {}
        self.last_usage = {
            "model": self._model_id,
            "prompt_tokens": usage.get("inputTokens"),
            "completion_tokens": usage.get("outputTokens"),
            "total_tokens": usage.get("totalTokens"),
        }
        return response["output"]["message"]["content"][0]["text"]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self._embedding_delegate.embed(texts)
