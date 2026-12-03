import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

import boto3
import pytest


MODULE_PATH = str(Path(__file__).resolve().parents[1] / "boatregister_api")
if MODULE_PATH not in sys.path:
    sys.path.append(MODULE_PATH)

openai_module = ModuleType("openai")
openai_module.ChatCompletion = MagicMock()
openai_module.OpenAI = MagicMock()
sys.modules.setdefault("openai", openai_module)

genai_module = ModuleType("google.genai")
genai_module.Client = MagicMock()
google_module = sys.modules.get("google")
if google_module is None:
    google_module = ModuleType("google")
    google_module.__path__ = []
    sys.modules["google"] = google_module
google_module.genai = genai_module
sys.modules.setdefault("google.genai", genai_module)

AWS_CLIENTS = {}
AWS_RESOURCES = {}


def _mock_client(service_name, *args, **kwargs):
    client = AWS_CLIENTS.setdefault(service_name, MagicMock(name=service_name))
    client.get_parameter.return_value = {"Parameter": {"Value": "test-api-key"}}
    return client


def _mock_resource(service_name, *args, **kwargs):
    return AWS_RESOURCES.setdefault(service_name, MagicMock(name=service_name))


_client_patch = patch.object(boto3, "client", side_effect=_mock_client)
_resource_patch = patch.object(boto3, "resource", side_effect=_mock_resource)
_client_patch.start()
_resource_patch.start()


@pytest.fixture
def aws_clients():
    return AWS_CLIENTS


@pytest.fixture
def aws_resources():
    return AWS_RESOURCES


@pytest.fixture(autouse=True)
def reset_aws_mocks():
    for client in AWS_CLIENTS.values():
        client.reset_mock()
        client.get_parameter.side_effect = None
        client.get_parameter.return_value = {"Parameter": {"Value": "test-api-key"}}
    for resource in AWS_RESOURCES.values():
        resource.reset_mock()
