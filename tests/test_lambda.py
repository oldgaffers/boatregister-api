import importlib
import os
import sys
from unittest.mock import MagicMock
sys.path.append(os.getcwd()+'/boatregister_api')
from boatregister_api.lambda_function import lambda_handler

def test_exists(monkeypatch):
    assert lambda_handler is not None
    monkeypatch.setattr(
        "boatregister_api.lambda_function.gets",
        MagicMock(return_value={"statusCode": 200, "body": "get"}),
    )
    monkeypatch.setattr(
        "boatregister_api.lambda_function.getCredentials",
        MagicMock(return_value={"statusCode": 200, "body": "credentials"}),
    )
    module = importlib.import_module("boatregister_api.lambda_function")
    event = {
        "requestContext": {
            "http": {"method": "GET", "path": "/boats"},
        }
    }
    assert module.lambda_handler(event, None)["body"] == "get"

    event = {
        "requestContext": {
            "http": {"method": "GET", "path": "/boats"},
            "authorizer": {
                "jwt": {
                    "claims": {
                        "https://oga.org.uk/roles": "[member]",
                        "oga.org.uk/id": "42",
                    }
                }
            },
        },
        "pathParameters": {"scope": "member", "table": "credentials"},
    }
    assert module.lambda_handler(event, None)["body"] == "credentials"


def test_lambda_all_handler_routes(monkeypatch):
    module = importlib.import_module("lambda_function")
    monkeypatch.setattr(module, "gets", MagicMock(return_value={"statusCode": 200, "body": "get"}))
    monkeypatch.setattr(module, "puts", MagicMock(return_value={"statusCode": 200, "body": "put"}))
    monkeypatch.setattr(module, "posts", MagicMock(return_value={"statusCode": 200, "body": "post"}))

    monkeypatch.setattr(module, "getCredentials", MagicMock(return_value={"statusCode": 200, "body": "guest"}))
    context = {"http": {"method": "GET", "path": "/upload_credentials"}}
    event = {"requestContext": {"authorizer": {"jwt": {"claims": {"https://oga.org.uk/roles": "[public]", "oga.org.uk/id": "42"}}}, **context}}
    assert module.lambda_handler(event, None)["body"] == "guest"

    monkeypatch.setattr(module, "getCredentials", MagicMock(return_value={"statusCode": 200, "body": "member"}))
    context["http"]["path"] = "/credentials"
    event = {"requestContext": {"authorizer": {"jwt": {"claims": {"https://oga.org.uk/roles": "[member]", "oga.org.uk/id": "42"}}}, **context}}
    assert module.lambda_handler(event, None)["body"] == "member"

    monkeypatch.setattr(module, "getCredentials", MagicMock(return_value={"statusCode": 200, "body": "member"}))
    context["http"]["path"] = "/member/credentials"
    event = {"requestContext": {"authorizer": {"jwt": {"claims": {"https://oga.org.uk/roles": "[member]", "oga.org.uk/id": "42"}}}, **context}}
    assert module.lambda_handler(event, None)["body"] == "member"

    event = {
        "requestContext": {
            "http": {"method": "GET", "path": "/credentials"},
            "authorizer": {
                "jwt": {
                    "claims": {
                        "https://oga.org.uk/roles": "[member]",
                        "oga.org.uk/id": "42",
                    }
                }
            },
        },
        "pathParameters": {"scope": "member", "table": "credentials"},
    }
    assert module.lambda_handler(event, None)["body"] == "member"

    event = {"requestContext": {"http": {"method": "GET", "path": "/boats"}, "timeEpoch": 1}, "httpMethod": "PUT", "body": '{"name":"Boat"}'}
    assert module.lambda_handler(event, None)["body"] == "put"

    event = {"requestContext": {"http": {"method": "GET", "path": "/boats"}, "timeEpoch": 1}, "httpMethod": "POST", "body": '{"name":"Boat"}'}
    assert module.lambda_handler(event, None)["body"] == "post"

    event = {"requestContext": {"http": {"method": "GET", "path": "/boats", "authorizer": {"claims": {"https://oga.org.uk/roles": "[member]"}}}}}
    assert module.lambda_handler(event, None)["body"] == "get"

