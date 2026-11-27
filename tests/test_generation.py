from unittest.mock import Mock, patch

import httpx
import pytest

from generation import MAX_ATTEMPTS, Generation, GenerationError


@pytest.fixture
def success_json():
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1764000000,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "the answer"},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 12,
            "completion_tokens": 3,
            "total_tokens": 15,
        },
    }


# def test_generate_gives_up_after_max_attempts_on_429():
#     fake_response = Mock()
#     logger = Mock()
#     fake_response.status_code = 429
#     fake_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
#         response=fake_response
#     )
#     fake_response.json.return_value = {
#         # "choices": [{"message": {"content": "the answer"}}]
#         "error": {
#             "message": "String - description of the specific error",
#             "type": "invalid_request_error",
#         }
#     }
#     with (
#         patch("generation.requests.post", return_value=fake_response) as mock_post,
#         patch("generation.time.sleep") as mock_sleep,
#         pytest.raises(GenerationError) as err,
#     ):
#         result = Generation(logger).generate("some prompt")

#     assert err.value.http_status == 503
#     assert mock_sleep.call_count == MAX_ATTEMPTS - 1
#     assert mock_post.call_count == MAX_ATTEMPTS


# def test_generate_raises_on_empty_prompt():
#     logger = Mock()
#     with pytest.raises(ValueError):
#         Generation(logger).generate("")


# def test_generate_success(success_json):
#     fake_response = Mock()
#     logger = Mock()
#     fake_response.status_code = 200
#     fake_response.json.return_value = success_json

#     with (
#         patch("generation.requests.post", return_value=fake_response) as mock_post,
#         patch("generation.time.sleep") as mock_sleep,
#     ):
#         result = Generation(logger).generate("some prompt")

#     assert result == "the answer"
#     assert mock_post.call_count == 1
#     assert mock_sleep.call_count == 0


# def test_timeout_then_success(success_json):
#     fake_response = Mock()
#     logger = Mock()
#     fake_response.status_code = 200
#     fake_response.json.return_value = success_json

#     with (
#         patch(
#             "generation.requests.post",
#             side_effect=[requests.exceptions.Timeout, fake_response],
#         ) as mock_post,
#         patch("generation.time.sleep") as mock_sleep,
#     ):
#         result = Generation(logger).generate("some prompt")

#     assert result == "the answer"
#     assert mock_sleep.call_count == 1
#     assert mock_post.call_count == 2


# def test_generate_400_do_not_retry():
#     fake_response = Mock()
#     logger = Mock()
#     fake_response.status_code = 400
#     fake_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
#         response=fake_response
#     )
#     fake_response.json.return_value = {
#         # "choices": [{"message": {"content": "the answer"}}]
#         "error": {
#             "message": "String - description of the specific error",
#             "type": "invalid_request_error",
#         }
#     }
#     with (
#         patch("generation.requests.post", return_value=fake_response) as mock_post,
#         patch("generation.time.sleep") as mock_sleep,
#         pytest.raises(GenerationError) as err,
#     ):
#         result = Generation(logger).generate("some prompt")

#     assert err.value.http_status == 500
#     assert mock_sleep.call_count == 0
#     assert mock_post.call_count == 1


@pytest.mark.anyio
async def test_async_generate_success(success_json, settings):

    fake_response = Mock()
    logger = Mock()
    generation = Generation(logger, settings)
    fake_response.status_code = 200
    fake_response.json.return_value = success_json

    with (
        patch.object(
            generation.client, "post", return_value=fake_response
        ) as mock_post,
        patch("generation.asyncio.sleep") as mock_sleep,
    ):
        result = await generation.generate("some prompt")

    assert result == "the answer"
    assert mock_post.call_count == 1
    assert mock_sleep.call_count == 0


@pytest.mark.anyio
async def test_generate_gives_up_after_max_attempts_on_429(settings):
    fake_response = Mock()
    fake_request = Mock()
    logger = Mock()
    generation = Generation(logger, settings)
    fake_response.status_code = 429
    fake_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        message="429 Too Many Requests", response=fake_response, request=fake_request
    )

    with (
        patch.object(
            generation.client, "post", return_value=fake_response
        ) as mock_post,
        patch("generation.asyncio.sleep") as mock_sleep,
        pytest.raises(GenerationError) as err,
    ):
        result = await generation.generate("some prompt")

    assert err.value.http_status == 503
    assert mock_sleep.call_count == MAX_ATTEMPTS - 1
    assert mock_post.call_count == MAX_ATTEMPTS


@pytest.mark.anyio
async def test_async_timeout_then_success(success_json, settings):
    fake_response = Mock()
    logger = Mock()
    generation = Generation(logger, settings)
    fake_response.status_code = 200
    fake_response.json.return_value = success_json

    with (
        patch.object(
            generation.client,
            "post",
            side_effect=[httpx.ReadTimeout("timed out"), fake_response],
        ) as mock_post,
        patch("generation.asyncio.sleep") as mock_sleep,
    ):
        result = await generation.generate("some prompt")

    assert result == "the answer"
    assert mock_sleep.call_count == 1
    assert mock_post.call_count == 2


@pytest.mark.anyio
async def test_async_generate_400_do_not_retry(settings):
    fake_response = Mock()
    fake_request = Mock()
    logger = Mock()
    generation = Generation(logger, settings)
    fake_response.status_code = 400
    fake_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        message="400 Bad Request", response=fake_response, request=fake_request
    )
    fake_response.json.return_value = {
        # "choices": [{"message": {"content": "the answer"}}]
        "error": {
            "message": "String - description of the specific error",
            "type": "invalid_request_error",
        }
    }
    with (
        patch.object(
            generation.client, "post", return_value=fake_response
        ) as mock_post,
        patch("generation.asyncio.sleep") as mock_sleep,
        pytest.raises(GenerationError) as err,
    ):
        result = await generation.generate("some prompt")

    assert err.value.http_status == 500
    assert mock_sleep.call_count == 0
    assert mock_post.call_count == 1


@pytest.mark.anyio
async def test_async_generate_raises_on_empty_prompt(settings):
    logger = Mock()
    generation = Generation(logger, settings)

    with (
        patch.object(generation.client, "post") as mock_post,
        pytest.raises(ValueError) as err,
    ):
        result = await generation.generate("")

    assert mock_post.call_count == 0
