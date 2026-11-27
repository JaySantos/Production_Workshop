"""Take the query + context and submits it to the LLM model."""

import asyncio
import json
import random
import time

import httpx

MAX_ATTEMPTS = 4
MAX_TIME = 60
PER_ATTEMPT_TIMEOUT = 20
BASE_DELAY = 1


class GenerationError(Exception):
    def __init__(self, http_status: int, message: str, request_id: str):
        super().__init__(message)
        self.http_status = http_status
        self.error_message = message
        self.request_id = request_id


class Generation:
    """Take the query + context and submits it to the LLM model."""

    def __init__(self, logger, settings):
        self.logger = logger
        if settings.generation_backend == "nvidia":
            self.model = settings.nvidia_model
            self.base_url = settings.nvidia_url
            self.key = settings.nvidia_api_key.get_secret_value()
        elif settings.generation_backend == "groq":
            self.model = settings.groq_model
            self.base_url = settings.groq_url
            self.key = settings.groq_api_key.get_secret_value()

        self.client = httpx.AsyncClient()
        self.client.headers = {
            "Authorization": f"Bearer {self.key}"  # noqa: E501
        }
        self.client.base_url = self.base_url

    async def aclose(self):
        await self.client.aclose()

    async def generate(
        self,
        prompt: str,
        request_id: str = None,
    ) -> str:
        """Send the prompt + context to the model and return the result."""
        if not prompt:
            raise ValueError("No prompt provided to generate.")

        backoff = BASE_DELAY
        attempt = 0
        last_error = None

        self.logger.info(
            "QUERY SENT TO MODEL",
            extra={"context": {"request_id": str(request_id), "prompt": prompt}},
        )
        start_time = time.perf_counter()
        # the budget can be exceeded by up to one backoff wait.
        while attempt < MAX_ATTEMPTS:
            remaining = MAX_TIME - (time.perf_counter() - start_time)
            if remaining <= 0:
                break
            try:
                result = await self.client.post(
                    "/chat/completions",
                    json={
                        "model": self.model,
                        "messages": [{"role": "user", "content": prompt}],
                    },
                    timeout=min(PER_ATTEMPT_TIMEOUT, remaining),
                )
                result.raise_for_status()
            except httpx.ConnectError as e:
                last_error = e
                if attempt < MAX_ATTEMPTS - 1:
                    await asyncio.sleep(backoff + random.uniform(0, backoff))
                backoff *= 2
                attempt += 1
                continue
            except httpx.TimeoutException as e:
                last_error = e
                self.logger.error(
                    "Request to LLM model timed out.",
                    extra={
                        "context": {
                            "request_id": str(request_id),
                            "type": type(e).__name__,
                            "response_message": str(e),
                        }
                    },
                )
                if attempt < MAX_ATTEMPTS - 1:
                    await asyncio.sleep(backoff + random.uniform(0, backoff))
                backoff *= 2
                attempt += 1
                continue
            except httpx.HTTPStatusError as e:
                last_error = e
                if e.response.status_code == 429 or e.response.status_code >= 500:
                    if attempt < MAX_ATTEMPTS - 1:
                        await asyncio.sleep(backoff + random.uniform(0, backoff))
                    backoff *= 2
                    attempt += 1
                    continue
                else:
                    self.logger.error(
                        f"Error occurred while sending request: {e}",
                        extra={
                            "context": {
                                "request_id": str(request_id),
                                "type": type(e).__name__,
                                "response_message": str(e),
                                "status_code": e.response.status_code,
                            }
                        },
                    )
                    raise GenerationError(500, "Server error", str(request_id))
            except httpx.RequestError as e:
                last_error = e
                self.logger.error(
                    f"Error occurred while sending request: {e}",
                    extra={
                        "context": {
                            "request_id": str(request_id),
                            "type": type(e).__name__,
                            "response_message": str(e),
                            "status_code": last_error.response.status_code
                            if isinstance(last_error, httpx.HTTPStatusError)
                            else None,
                        }
                    },
                )
                raise GenerationError(500, "Server error", str(request_id))

            try:
                json_result = result.json()
            except json.JSONDecodeError as e:
                self.logger.error(
                    f"Error decoding JSON response: {e}",
                    extra={
                        "context": {
                            "request_id": str(request_id),
                            "type": type(e).__name__,
                            "response_message": str(e),
                            "status_code": result.status_code,
                        }
                    },
                )
                raise GenerationError(
                    502, "Error decoding JSON response", str(request_id)
                )
            try:
                self.logger.info(
                    f"QUERY COMPLETED --- STATUS CODE {result.status_code}",
                    extra={"context": {"request_id": str(request_id)}},
                )
                response_message = json_result["choices"][0]["message"]["content"]
                self.logger.info(
                    "RESPONSE",
                    extra={
                        "context": {
                            "request_id": str(request_id),
                            "response": response_message,
                        }
                    },
                )
                self.logger.info(
                    "TOKEN USAGE:",
                    extra={
                        "context": {
                            "request_id": str(request_id),
                            "prompt_tokens": json_result["usage"]["prompt_tokens"],
                            "completion_tokens": json_result["usage"][
                                "completion_tokens"
                            ],
                            "total_tokens": json_result["usage"]["total_tokens"],
                        }
                    },
                )
            except KeyError as e:
                self.logger.error(
                    f"Error accessing expected keys in JSON response: {e}",
                    extra={"context": {"request_id": str(request_id)}},
                )
                raise GenerationError(
                    502, "KeyError / malformed reply", str(request_id)
                )

            return response_message

        log_msg = ""
        context = {}
        context["request_id"] = str(request_id)
        if attempt < MAX_ATTEMPTS:
            log_msg = "Time budget exhausted"
            context["reason"] = "time_budget_exhausted"
            context["attempts"] = attempt
            if last_error is not None:
                context["type"] = type(last_error).__name__
                context["response_message"] = str(last_error)
                context["status_code"] = (
                    last_error.response.status_code
                    if isinstance(last_error, httpx.HTTPStatusError)
                    else None
                )
            self.logger.error(
                log_msg,
                extra={"context": context},
            )
            if isinstance(last_error, httpx.TimeoutException):
                raise GenerationError(504, "Timeout", str(request_id))
            else:
                raise GenerationError(503, "Retries exhausted", str(request_id))
        else:
            log_msg = f"Call failed after {MAX_ATTEMPTS} attempts"
            context["type"] = type(last_error).__name__
            context["reason"] = "attempts_exhausted"
            context["response_message"] = str(last_error)
            context["status_code"] = (
                last_error.response.status_code
                if isinstance(last_error, httpx.HTTPStatusError)
                else None
            )
            self.logger.error(
                log_msg,
                extra={"context": context},
            )
            if isinstance(last_error, httpx.TimeoutException):
                raise GenerationError(504, "Timeout", str(request_id))
            else:
                raise GenerationError(503, "Retries exhausted", str(request_id))
