import importlib
import os
import sys
from unittest.mock import MagicMock
sys.path.append(os.getcwd()+'/boatregister_api')
from boatregister_api.lambda_function import lambda_handler

def test_exists():
    assert lambda_handler is not None


def test_lambda_all_handler_routes(monkeypatch):
    module = importlib.import_module("lambda_function")
    monkeypatch.setenv("UPLOAD_BUCKET", "bucket")
    monkeypatch.setenv("ID_POOL", "pool")
    monkeypatch.setattr(module.credentials, "guest", MagicMock(return_value={"statusCode": 200, "body": "guest"}))
    monkeypatch.setattr(module.credentials, "member", MagicMock(return_value={"statusCode": 200, "body": "member"}))
    monkeypatch.setattr(module, "gets", MagicMock(return_value={"statusCode": 200, "body": "get"}))
    monkeypatch.setattr(module, "puts", MagicMock(return_value={"statusCode": 200, "body": "put"}))
    monkeypatch.setattr(module, "posts", MagicMock(return_value={"statusCode": 200, "body": "post"}))

    context = {"http": {"method": "GET", "path": "/upload_credentials"}, "timeEpoch": 1}
    event = {"requestContext": {"authorizer": {"jwt": {"claims": {"https://oga.org.uk/roles": "[public]", "oga.org.uk/id": "42"}}}, **context}}
    assert module.lambda_handler(event, None)["body"] == "guest"

    context["http"]["path"] = "/credentials"
    event = {"requestContext": {"authorizer": {"jwt": {"claims": {"https://oga.org.uk/roles": "[member]", "oga.org.uk/id": "42"}}}, **context}}
    assert module.lambda_handler(event, None)["body"] == "member"

    event = {"requestContext": {"http": {"method": "GET", "path": "/boats"}, "timeEpoch": 1}, "httpMethod": "PUT", "body": '{"name":"Boat"}'}
    assert module.lambda_handler(event, None)["body"] == "put"

    event = {"requestContext": {"http": {"method": "GET", "path": "/boats"}, "timeEpoch": 1}, "httpMethod": "POST", "body": '{"name":"Boat"}'}
    assert module.lambda_handler(event, None)["body"] == "post"

    event = {"requestContext": {"http": {"method": "GET", "path": "/boats"}, "timeEpoch": 1}}
    assert module.lambda_handler(event, None)["body"] == "get"

