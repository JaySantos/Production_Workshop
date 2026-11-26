from unittest.mock import Mock, patch

import pytest
import requests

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


def test_generate_gives_up_after_max_attempts_on_429():
    fake_response = Mock()
    logger = Mock()
    fake_response.status_code = 429
    fake_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=fake_response
    )
    fake_response.json.return_value = {
        # "choices": [{"message": {"content": "the answer"}}]
        "error": {
            "message": "String - description of the specific error",
            "type": "invalid_request_error",
        }
    }
    with (
        patch("generation.requests.post", return_value=fake_response) as mock_post,
        patch("generation.time.sleep") as mock_sleep,
        pytest.raises(GenerationError) as err,
    ):
        result = Generation(logger).generate("some prompt")

    assert err.value.http_status == 503
    assert mock_sleep.call_count == MAX_ATTEMPTS - 1
    assert mock_post.call_count == MAX_ATTEMPTS


def test_generate_raises_on_empty_prompt():
    logger = Mock()
    with pytest.raises(ValueError):
        Generation(logger).generate("")


def test_generate_success(success_json):
    fake_response = Mock()
    logger = Mock()
    fake_response.status_code = 200
    fake_response.json.return_value = success_json

    with (
        patch("generation.requests.post", return_value=fake_response) as mock_post,
        patch("generation.time.sleep") as mock_sleep,
    ):
        result = Generation(logger).generate("some prompt")

    assert result == "the answer"
    assert mock_post.call_count == 1
    assert mock_sleep.call_count == 0


def test_timeout_then_success(success_json):
    fake_response = Mock()
    logger = Mock()
    fake_response.status_code = 200
    fake_response.json.return_value = success_json

    with (
        patch(
            "generation.requests.post",
            side_effect=[requests.exceptions.Timeout, fake_response],
        ) as mock_post,
        patch("generation.time.sleep") as mock_sleep,
    ):
        result = Generation(logger).generate("some prompt")

    assert result == "the answer"
    assert mock_sleep.call_count == 1
    assert mock_post.call_count == 2


def test_generate_400_do_not_retry():
    fake_response = Mock()
    logger = Mock()
    fake_response.status_code = 400
    fake_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=fake_response
    )
    fake_response.json.return_value = {
        # "choices": [{"message": {"content": "the answer"}}]
        "error": {
            "message": "String - description of the specific error",
            "type": "invalid_request_error",
        }
    }
    with (
        patch("generation.requests.post", return_value=fake_response) as mock_post,
        patch("generation.time.sleep") as mock_sleep,
        pytest.raises(GenerationError) as err,
    ):
        result = Generation(logger).generate("some prompt")

    assert err.value.http_status == 500
    assert mock_sleep.call_count == 0
    assert mock_post.call_count == 1
