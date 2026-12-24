import importlib
import os
import sys
import json
from unittest.mock import MagicMock
sys.path.append(os.getcwd()+'/boatregister_api')

members_query = json.loads(
"""
{
    "version": "2.0",
    "routeKey": "GET /{scope}/{table+}",
    "rawPath": "/default/member/members",
    "rawQueryString": "fields=id%2Cmembership%2Cfirstname%2Clastname%2CGDPR&member=5004",
    "headers": {
    },
    "queryStringParameters": {
        "fields": "id,membership,firstname,lastname,GDPR",
        "member": "5004"
    },
    "requestContext": {
        "accountId": "651845762820",
        "apiId": "3q9wa2j7s1",
        "authorizer": {
            "jwt": {
                "claims": {
                    "aud": "[https://oga.org.uk/boatregister https://dev-uf87e942.eu.auth0.com/userinfo]",
                    "azp": "Mlm45jI7zvoQXbLSYSNV8F1qI1iTEnce",
                    "exp": "1798117317",
                    "https://oga.org.uk/roles": "[editor member officer]",
                    "iat": "1798030917",
                    "iss": "https://dev-uf87e942.eu.auth0.com/",
                    "oga.org.uk/id": "559",
                    "oga.org.uk/member": "5004",
                    "permissions": "[member]",
                    "scope": "openid profile email",
                    "sub": "google-oauth2|101941253271851738046"
                },
                "scopes": null
            }
        },
        "domainName": "3q9wa2j7s1.execute-api.eu-west-1.amazonaws.com",
        "domainPrefix": "3q9wa2j7s1",
        "http": {
            "method": "GET",
            "path": "/default/member/members",
            "protocol": "HTTP/1.1",
            "sourceIp": "146.200.179.242",
            "userAgent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36 Edg/159.0.0.0"
        },
        "requestId": "I4fuzgVKjoEEMig=",
        "routeKey": "GET /{scope}/{table+}",
        "stage": "default",
        "time": "24/Dec/2026:09:03:51 +0000",
        "timeEpoch": 1798103031880
    },
    "pathParameters": {
        "scope": "member",
        "table": "members"
    },
    "isBase64Encoded": false
}
"""
)
def test_get_owners(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")
    handler = importlib.import_module("lambda_function")

    member = 5004

    table = MagicMock()
    aws_resources["dynamodb"].Table.return_value = table
    table.scan = MagicMock(return_value = {'Items': [], 'ScannedCount': 0})
    table.key_schema = [{ 'AttributeName': 'ID', 'KeyType': 'HASH'}]
    table.global_secondary_indexes=[{'IndexName': 'member-id-index', 'KeySchema': [{ 'AttributeName': 'membership', 'KeyType': 'HASH'}, { 'AttributeName': 'ID', 'KeyType': 'RANGE'}]}]
    table.scan = MagicMock(return_value = {'Items': [], 'ScannedCount': 0})
    table.query = MagicMock(return_value = {'Items':   [
      {
        'ID': 1, 'membership': member, 'firstname': 'J', 'lastname': '', 'GDPR': True,
      },
      {
        'ID': 2, 'membership': member, 'firstname': 'A', 'lastname': '', 'GDPR': True,
      },
    ], 'ScannedCount': 200})
    filter = {
        'fields': 'id,membership,firstname,lastname,GDPR',
        'member': f'{member}',
    }

    result = tables.gets('member', 'members', filter)
    assert result['statusCode'] == 200
    j = json.loads(result["body"])
    assert j['Count'] == 2
    table.query.return_value = {'Items':   [
      {
        'ID': 1, 'membership': member, 'firstname': 'J', 'lastname': '', 'GDPR': True,
      },
      {
        'ID': 2, 'membership': member, 'firstname': 'A', 'lastname': '', 'GDPR': True,
      },
    ], 'ScannedCount': 200}
    assert handler.lambda_handler(members_query, None)["statusCode"] == 200
def test_fleets(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")

    assert tables.paramMap("false") is False

    table = MagicMock()
    aws_resources["dynamodb"].Table.return_value = table
    table.scan = MagicMock(return_value = {'Items': [], 'ScannedCount': 0})
    table.key_schema = [{ 'AttributeName': 'name', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]
    table.global_secondary_indexes = []
    assert tables.gets("public", "fleets", None)["statusCode"] == 200
    table.scan.assert_called_with()
    assert tables.gets("member", "fleets", {"public": "true"})["statusCode"] == 200
    assert tables.gets("member", "fleets", {"owner_gold_id": "559"})["statusCode"] == 200
