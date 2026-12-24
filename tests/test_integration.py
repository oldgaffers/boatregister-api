import importlib
import os
import sys
import json
from unittest.mock import MagicMock
sys.path.append(os.getcwd()+'/boatregister_api')

def test_get_owners(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")

    member = 1000

    table = MagicMock()
    aws_resources["dynamodb"].Table.return_value = table
    table.scan = MagicMock(return_value = {'Items': [], 'ScannedCount': 0})
    table.key_schema = [{ 'AttributeName': 'ID', 'KeyType': 'HASH'}]
    table.local_secondary_indexes=[{'IndexName': 'member-id-index', 'KeySchema': [{ 'AttributeName': 'membership', 'KeyType': 'HASH'}, { 'AttributeName': 'ID', 'KeyType': 'RANGE'}]}]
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

def test_fleets(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")

    assert tables.paramMap("false") is False

    table = MagicMock()
    aws_resources["dynamodb"].Table.return_value = table
    table.scan = MagicMock(return_value = {'Items': [], 'ScannedCount': 0})
    table.key_schema = [{ 'AttributeName': 'name', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]
    table.local_secondary_indexes = []
    assert tables.gets("public", "fleets", None)["statusCode"] == 200
    table.scan.assert_called_with()
    assert tables.gets("member", "fleets", {"public": "true"})["statusCode"] == 200
    assert tables.gets("member", "fleets", {"owner_gold_id": "559"})["statusCode"] == 200
