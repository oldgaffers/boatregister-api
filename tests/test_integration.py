import importlib
import os
import sys
from unittest.mock import MagicMock
sys.path.append(os.getcwd()+'/boatregister_api')

def test_get_owners(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")

    member = 1000

    table = MagicMock()
    aws_resources["dynamodb"].Table.return_value = table
    table.scan = MagicMock(return_value = {'Items': [], 'ScannedCount': 0})
    table.key_schema = [{ 'AttributeName': 'ID', 'KeyType': 'HASH'}]
    table.local_secondary_indexes = []

    filter = {
        'fields': 'id,membership,firstname,lastname,GDPR',
        'member': member,
    };

    assert tables.gets('member', 'members', filter) == 200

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
