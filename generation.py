"""Take the query + context and submits it to the LLM model."""

import os
import random
import time

import requests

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

    def __init__(self, logger):
        self.logger = logger
        if os.environ.get("GENERATION_BACKEND") == "nvidia":
            self.model = os.environ.get("NVIDIA_MODEL")
            self.base_url = os.environ.get("NVIDIA_URL")
            self.key = os.environ.get("NVIDIA_API_KEY")
        elif os.environ.get("GENERATION_BACKEND") == "groq":
            self.model = os.environ.get("GROQ_MODEL")
            self.base_url = os.environ.get("GROQ_URL")
            self.key = os.environ.get("GROQ_API_KEY")
        else:
            raise ValueError(
                "Invalid GENERATION_BACKEND provided. Please set the GENERATION_BACKEND environment variable to either 'nvidia' or 'groq'."  # noqa: E501
            )

        if self.base_url is None:
            raise ValueError("Invalid base_url provided.")

        if self.model is None:
            raise ValueError("Invalid model provided.")

        if self.key is None:
            raise ValueError(
                "API key not found. Please set the GROQ_API_KEY or NVIDIA_API_KEY environment variable."  # noqa: E501
            )

    def generate(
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
                result = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.key}"  # noqa: E501
                    },
                    json={
                        "model": self.model,
                        "messages": [{"role": "user", "content": prompt}],
                    },
                    timeout=min(PER_ATTEMPT_TIMEOUT, remaining),
                )
                result.raise_for_status()
            except requests.exceptions.ConnectionError as e:
                last_error = e
                if attempt < MAX_ATTEMPTS - 1:
                    time.sleep(backoff + random.uniform(0, backoff))
                backoff *= 2
                attempt += 1
                continue
            except requests.exceptions.Timeout as e:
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
                    time.sleep(backoff + random.uniform(0, backoff))
                backoff *= 2
                attempt += 1
                continue
            except requests.exceptions.HTTPError as e:
                last_error = e
                if e.response.status_code == 429 or e.response.status_code >= 500:
                    if attempt < MAX_ATTEMPTS - 1:
                        time.sleep(backoff + random.uniform(0, backoff))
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
            except requests.exceptions.RequestException as e:
                last_error = e
                self.logger.error(
                    f"Error occurred while sending request: {e}",
                    extra={
                        "context": {
                            "request_id": str(request_id),
                            "type": type(e).__name__,
                            "response_message": str(e),
                            "status_code": last_error.response.status_code
                            if last_error.response is not None
                            else None,
                        }
                    },
                )
                raise GenerationError(500, "Server error", str(request_id))

            try:
                json_result = result.json()
            except requests.exceptions.JSONDecodeError as e:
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
                context["message"] = str(last_error)
                context["status_code"] = (
                    last_error.response.status_code
                    if last_error.response is not None
                    else None
                )
            self.logger.error(
                log_msg,
                extra={"context": context},
            )
            if isinstance(last_error, requests.exceptions.Timeout):
                raise GenerationError(504, "Timeout", str(request_id))
            else:
                raise GenerationError(503, "Retries exhausted", str(request_id))
        else:
            log_msg = f"Call failed after {MAX_ATTEMPTS} attempts"
            context["type"] = type(last_error).__name__
            context["reason"] = "attempts_exhausted"
            context["message"] = str(last_error)
            context["status_code"] = (
                last_error.response.status_code
                if last_error.response is not None
                else None
            )
            self.logger.error(
                log_msg,
                extra={"context": context},
            )
            if isinstance(last_error, requests.exceptions.Timeout):
                raise GenerationError(504, "Timeout", str(request_id))
            else:
                raise GenerationError(503, "Retries exhausted", str(request_id))
