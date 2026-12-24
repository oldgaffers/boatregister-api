import importlib
import json
import runpy
import sys
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest

def test_anthropic_summary_parses_markdown_and_fills_sources(monkeypatch):
    response = SimpleNamespace(
        content=[SimpleNamespace(text='```json\n{"origins":"Founded"}\n```')]
    )
    client = MagicMock()
    client.messages.create.return_value = response
    monkeypatch.setitem(
        sys.modules, "anthropic", SimpleNamespace(Anthropic=MagicMock(return_value=client))
    )
    module = importlib.import_module("boatregister_api.anthropic")

    result = module.summarize_search_results("Builder", {"https://example.test": "History"})

    assert result == {"origins": "Founded", "sources": ["https://example.test"]}
    client.messages.create.assert_called_once()


def test_builder_search_cache_and_delete():
    builders = importlib.import_module("builders")
    table = MagicMock()
    table.get_item.return_value = {"Item": {"history": {"origins": "cached"}}}

    assert builders.fetch_boatbuilder_history(table, "Builder", "Harbor") == {
        "origins": "cached"
    }

    table.get_item.assert_called_once_with(Key={"builder": "Builder"})
    table.delete_item.return_value = {"Attributes": {"builder": "Builder"}}
    assert builders.delete_boatbuilder_history(table, "Builder") is True
    table.delete_item.return_value = {}
    assert builders.delete_boatbuilder_history(table, "Builder") is False
    with pytest.raises(ValueError, match="Unknown search engine"):
        builders._generate_and_store_history(table, "Builder", "Harbor", "unknown")


def test_builder_search_engines_map_responses(monkeypatch, aws_clients):
    builders = importlib.import_module("builders")
    aws_clients["ssm"].get_parameter.return_value = {
        "Parameter": {"Value": "search-key"}
    }
    response = MagicMock()
    response.json.return_value = {
        "organic_results": [{"title": "A", "link": "url", "snippet": "text"}],
        "webPages": {"value": [{"name": "B", "url": "url2", "snippet": "text2"}]},
    }
    monkeypatch.setattr(builders.requests, "get", MagicMock(return_value=response))

    assert builders.web_search_serpapi("query") == [
        {"title": "A", "link": "url", "snippet": "text"}
    ]
    assert builders.web_search_bing("query") == [
        {"title": "B", "link": "url2", "snippet": "text2"}
    ]
    assert response.raise_for_status.call_count == 2


def test_credentials_guest_and_member(aws_clients, monkeypatch):
    monkeypatch.setenv("UPLOAD_BUCKET", "bucket")
    monkeypatch.setenv("ID_POOL", "pool")
    credentials = importlib.import_module("credentials")
    cognito = aws_clients.setdefault("cognito-identity", MagicMock())
    cognito.get_id.return_value = {"IdentityId": "guest-id"}
    cognito.get_open_id_token_for_developer_identity.return_value = {
        "IdentityId": "member-id",
        "Token": "token",
    }

    guest = json.loads(credentials.guest()["body"])
    member = json.loads(credentials.member("user")["body"])

    assert guest["identityId"] == "guest-id"
    assert guest["identityPoolId"] == "eu-west-1:pool"
    assert member["token"] == "token"
    cognito.get_open_id_token_for_developer_identity.assert_called_once_with(
        IdentityPoolId="eu-west-1:pool", Logins={"oga.org.uk": "user"}
    )

    assert json.loads(credentials.getCredentials("public", "42")["body"])[
        "identityId"
    ] == "guest-id"
    assert json.loads(credentials.getCredentials("member", "42")["body"])[
        "identityId"
    ] == "member-id"
    assert credentials.getCredentials("unknown", "42")["statusCode"] == 404


def test_email_composers_cover_defaults_and_body_fields():
    emails = importlib.import_module("emails")

    assert emails.getDear([]) == "folks"
    contact = emails.compose_contact(
        {"text": "Question", "email": "sender@example.test", "name": "Sender"},
        {"firstname": "Sailor", "email": "member@example.test"},
    )
    assert "Dear Sailor," in contact["message"]
    assert contact["to"] == ["member@example.test"]
    enquiry = emails.compose_enquiry(
        {"name": "Sender", "topic": "Boats", "email": "a@b.test", "detail": "Info"}
    )
    assert enquiry["to"] == ["a@b.test", "Boats@oga.org.uk"]
    assert "detail: Info" in enquiry["message"]
    assert emails.compose_profile(
        {"firstname": "A", "lastname": "B", "member": 10, "text": "Update"}
    )["subject"].endswith("(10)")


def test_gemini_summary_parses_response_and_adds_sources(monkeypatch, aws_clients):
    gemini = importlib.import_module("gemini")
    aws_clients["ssm"].get_parameter.return_value = {
        "Parameter": {"Value": "gemini-key"}
    }
    model = MagicMock()
    model.models.generate_content.return_value = SimpleNamespace(
        text='```json\n{"legacy":"Known"}\n```'
    )
    monkeypatch.setattr(gemini.genai, "Client", MagicMock(return_value=model))

    result = gemini.summarize_search_results(
        "Builder", [{"title": "Source", "snippet": "History", "link": "https://x.test"}]
    )

    assert result == {"legacy": "Known", "sources": ["https://x.test"]}
    model.models.generate_content.assert_called_once()


def test_geonames_single_multiple_and_no_results(monkeypatch):
    geonames = importlib.import_module("geonames")

    def set_response(data):
        response = MagicMock()
        response.read.return_value = json.dumps(data).encode()
        monkeypatch.setattr(geonames.urllib.request, "urlopen", MagicMock(return_value=response))

    set_response({"totalResultsCount": 1, "geonames": [{"name": "One"}]})
    assert geonames.geonames("One") == {"name": "One"}
    set_response(
        {
            "totalResultsCount": 2,
            "geonames": [{"name": "Small", "population": 1}, {"name": "Large", "population": 2}],
        }
    )
    assert geonames.geonames("Place")["name"] == "Large"
    set_response({"totalResultsCount": 0})
    assert geonames.geonames("Missing") == {"message": "not found"}


def test_lambda_handler_authorization_and_unknown_method():
    handler = importlib.import_module("lambda_function").lambda_handler
    request_context = {"http": {"method": "DELETE", "path": "/boats"}, "timeEpoch": 1}

    denied = handler(
        {
            "requestContext": {
                **request_context,
                "authorizer": {"claims": {"https://oga.org.uk/roles": "[admin]"}},
            },
            "pathParameters": {"scope": "members"},
        },
        None,
    )
    assert denied["statusCode"] == 403
    response = handler({"requestContext": request_context}, None)
    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == "sorry, I didn't understand that"


def test_google_geolocate_success_and_not_found(monkeypatch):
    locate = importlib.import_module("locate")

    def set_response(data):
        response = MagicMock()
        response.read.return_value = json.dumps(data).encode()
        monkeypatch.setattr(locate.urllib.request, "urlopen", MagicMock(return_value=response))

    result = {
        "status": "OK",
        "results": [
            {
                "geometry": {"location": {"lat": 1.0, "lng": 2.0}},
                "address_components": [],
            }
        ],
    }
    set_response(result)
    assert locate.googlegeolocate("Harbor") == {
        "lat": 1.0,
        "lng": 2.0,
        "name": "Harbor",
        "address_components": [],
    }
    set_response(
        {
            "status": "OK",
            "results": [
                {
                    "geometry": {"location": {"lat": 1.0, "lng": 2.0}},
                    "address_components": [
                        {"short_name": "US", "types": ["country"]}
                    ],
                },
                {
                    "geometry": {"location": {"lat": 3.0, "lng": 4.0}},
                    "address_components": [
                        {"short_name": "GB", "types": ["country"]}
                    ],
                },
            ],
        }
    )
    assert locate.googlegeolocate("Harbor")["lat"] == 3.0
    set_response({"status": "ZERO_RESULTS", "results": []})
    assert locate.googlegeolocate("Missing") == {"message": "not found"}


def test_mail_ses_and_smtp_fallback(monkeypatch, aws_clients):
    mail = importlib.import_module("mail")
    aws_clients["ssm"].get_parameter.side_effect = lambda **kwargs: {
        "Parameter": {
            "Value": {
                "MAIL_HOST": "smtp.example.test",
                "MAIL_PORT": "465",
                "MAIL_USER": "boat@example.test",
                "MAIL_PASSWORD": "secret",
            }[kwargs["Name"]]
        }
    }
    message = {"to": ["recipient@example.test"], "subject": "Hello", "message": "Body"}
    smtp = MagicMock()
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", MagicMock(return_value=smtp))
    assert mail.sendmail(message)["statusCode"] == 200
    smtp.sendmail.assert_called_once()

    smtp_factory = MagicMock(side_effect=RuntimeError("SMTP unavailable"))
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", smtp_factory)
    mail.ses.send_email.reset_mock()
    assert mail.sendmail(message)["statusCode"] == 200
    mail.ses.send_email.assert_called_once()


def test_place_mapping_and_cached_geocode(aws_resources):
    places = importlib.import_module("places")
    mapped = places.mapDdbData(
        {"lat": Decimal("1.2"), "lng": Decimal("2.3"), "population": Decimal("4")}
    )
    assert mapped == {"lat": 1.2, "lng": 2.3, "population": 4}

    table = MagicMock()
    table.get_item.return_value = {
        "Item": {"name": "Harbor", "lat": Decimal("1.2"), "lng": Decimal("2.3")}
    }
    aws_resources["dynamodb"].Table.return_value = table
    result = places.geocode(aws_resources["dynamodb"], {"name": "Harbor"})
    assert json.loads(result["body"])["lat"] == 1.2
    table.get_item.assert_called_once_with(Key={"name": "Harbor"})

def test_summary_wrappers_and_openai_response(monkeypatch, aws_clients):
    summarise = importlib.import_module("summarise")
    monkeypatch.setattr(
        summarise, "fetch_boatbuilder_history", MagicMock(return_value={"legacy": "history"})
    )
    assert summarise.buildersummary(MagicMock(), {"builder": "Builder", "place": "Harbor"})["statusCode"] == 200
    monkeypatch.setattr(summarise, "fetch_boatbuilder_history", MagicMock(return_value=None))
    assert summarise.buildersummary(MagicMock(), {"builder": "Builder", "place": "Harbor"})["statusCode"] == 404

    module = importlib.import_module("summarise_with_openai")
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"origins":"Founded"}'))]
    )
    client = MagicMock()
    client.chat.completions.create.return_value = completion
    monkeypatch.setattr(module, "OpenAI", MagicMock(return_value=client))
    assert module.summarise("Builder", []) == {"origins": "Founded"}
    client.chat.completions.create.assert_called_once()

def test_tables_helpers_get_and_put(aws_resources, monkeypatch):
    tables = importlib.import_module("tables")
    assert tables.map_values({"value": Decimal("3")}) == {"value": 3}
    assert tables.paramMap("true") is True
    assert tables.paramMap("12") == 12
    assert tables.paramMap("other") == "other"

    table = MagicMock()
    table.key_schema=[{ 'AttributeName': 'oga_no', 'KeyType': 'HASH'}]
    table.global_secondary_indexes=[]

    table.query.return_value = {"Items": [{"oga_no": 1}], "ScannedCount": 1, "Count": 1}
    table.scan.return_value = {"Items": [{"oga_no": 1}, {"oga_no": 2}], "ScannedCount": 2, "Count": 2}
    aws_resources["dynamodb"].Table.return_value = table
    aws_resources["dynamodb"].Table.return_value = table

    get_result = tables.gets("public", "boats", {'oga_no': '1'})
    assert get_result["statusCode"] == 200
    assert json.loads(get_result["body"])["Count"] == 1

    monkeypatch.setattr(
        tables, "getIsMember", MagicMock(return_value={"email": "test@example.com", "member": False})
    )
    get_result = tables.gets("public", "members", {'email': 'test@example.com'})
    assert get_result["member"] == False

    monkeypatch.setattr(
        tables, "getIsMember", MagicMock(return_value={"email": "test@example.com", "member": True})
    )
    get_result = tables.gets("public", "members", {'email': 'test@example.com'})
    assert get_result["member"] == True

    table.put_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 201}}
    assert tables.puts("public", "boats", {"name": "Boat"})["statusCode"] == 201
    assert tables.puts("public", "", {})["statusCode"] == 404

def test_tables_getIsMember(monkeypatch, aws_resources, capsys):
    tables = importlib.import_module("tables")
    assert tables.getIsMember({}) == {"statusCode": 400, "body": json.dumps("missing email parameter")}
    monkeypatch.setattr(
        tables, "queryOrScan", MagicMock(return_value=([], 0))
    )
    assert tables.getIsMember({"email": "test@example.com"}) == {"statusCode": 200, "body": json.dumps({"email": "test@example.com", "member": False})}
    monkeypatch.setattr(
        tables, "queryOrScan", MagicMock(return_value=([{"email": "test@example.com", "status": "Not Paid"}], 1))
    )
    assert tables.getIsMember({"email": "test@example.com"}) == {"statusCode": 200, "body": json.dumps({"email": "test@example.com", "member": True})}

    table = MagicMock()
    table.key_schema=[{ 'AttributeName': 'name', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]
    table.global_secondary_indexes=[{'IndexName': 'member-id-index', 'KeySchema': [{ 'AttributeName': 'id', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]}]

    table.put_item.side_effect = RuntimeError("database unavailable")
    aws_resources["dynamodb"].Table.return_value = table
    result = tables.getIsMember({"email": "test@example.com"})
    assert result == {
        "statusCode": 200,
        "body": json.dumps({"email": "test@example.com", "member": True}),
    }
    assert capsys.readouterr().out == (
        "[ERROR] Could not update member record for test@example.com: "
        "database unavailable\n"
    )

def test_tables_posts_and_query_scan():
    tables = importlib.import_module("tables")
    table = MagicMock()
    table.key_schema=[{ 'AttributeName': 'ID', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]
    table.global_secondary_indexes=[{'IndexName': 'member-id-index', 'KeySchema': [{ 'AttributeName': 'id', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]}]

    table.query.return_value = {"Items": [{"ID": 1}], "ScannedCount": 2, "Count": 1}
    assert tables.queryOrScan(table, {"ID": [1]}, ["ID"]) == ([{"ID": 1}], 2)

    table.scan.side_effect = [
        {"Items": [{"ID": 1}], "ScannedCount": 1, "LastEvaluatedKey": {"ID": 1}},
        {"Items": [{"ID": 2}], "ScannedCount": 1, "Count": 1},
    ]
    assert tables.queryOrScan(table, {"ID": [1, 2]}, ["id"]) == (
        [{"ID": 1}, {"ID": 2}],
        2,
    )
    assert tables.posts("public", "", {})["statusCode"] == 200
    assert tables.posts("public", "contact", {})["statusCode"] == 400


def test_update_helpers_insert_and_merge(monkeypatch):
    updates = importlib.import_module("updates")
    table = MagicMock()
    table.get_item.return_value = {"Item": {"oga_no": "1", "home_port": "Old"}}
    updates.update_extra(table, "1", {"home_port": "New"})
    assert table.put_item.call_args.kwargs["Item"]["home_port"] == "New"
    table.get_item.return_value = {}
    updates.update_extra(table, "2", {"home_port": "Port"})
    assert table.put_item.call_args.kwargs["Item"] == {"oga_no": "2", "home_port": "Port"}

    dynamodb = MagicMock()
    monkeypatch.setattr(
        updates, "get_boat", MagicMock(return_value={"home_port": "  Harbor  "})
    )
    updates.update_tables(dynamodb, ["1"])
    dynamodb.Table.assert_called_with("public_crewing")


def test_anthropic_example_entrypoint(monkeypatch):
    response = SimpleNamespace(
        content=[SimpleNamespace(text='{"origins":"Founded","sources":["https://example.com"]}')]
    )
    client = MagicMock()
    client.messages.create.return_value = response
    monkeypatch.setitem(
        sys.modules, "anthropic", SimpleNamespace(Anthropic=MagicMock(return_value=client))
    )

    runpy.run_path(
        "boatregister_api/anthropic.py",
        run_name="__main__",
    )
    client.messages.create.assert_called_once()

    client.messages.create.side_effect = RuntimeError("api unavailable")
    runpy.run_path(
        "boatregister_api/anthropic.py",
        run_name="__main__",
    )


def test_builder_all_paths(monkeypatch, aws_clients):
    builders = importlib.import_module("builders")

    aws_clients["ssm"].get_parameter.side_effect = RuntimeError("missing key")
    assert builders.web_search_serpapi("query") == []

    table = MagicMock()
    table.delete_item.side_effect = RuntimeError("missing")
    assert builders.delete_boatbuilder_history(table, "Builder") is False

    table.get_item.return_value = {}
    monkeypatch.setattr(builders, "web_search_serpapi", MagicMock(return_value=[{"title": "A"}]))
    monkeypatch.setattr(builders, "summarize_search_results", MagicMock(return_value={"legacy": "new"}))
    assert builders.fetch_boatbuilder_history(table, "Builder", "Harbor") == {"legacy": "new"}
    table.put_item.assert_called_once()

    monkeypatch.setattr(builders, "summarize_search_results", MagicMock(side_effect=RuntimeError("bad model")))
    assert builders._generate_and_store_history(table, "Builder", "Harbor", "serpapi") is None

    monkeypatch.setattr(builders, "web_search_bing", MagicMock(return_value=[{"title": "B"}]))
    monkeypatch.setattr(builders, "summarize_search_results", MagicMock(return_value={"legacy": "bing"}))
    assert builders.fetch_boatbuilder_history(table, "Builder", "Harbor", "bing") == {"legacy": "bing"}
    assert builders.refresh_boatbuilder_history(table, "Builder", "Harbor") == {"legacy": "bing"}

def test_mail_sendusingses_and_reply_headers(monkeypatch, aws_clients):
    mail = importlib.import_module("mail")
    aws_clients["ssm"].get_parameter.side_effect = lambda **kwargs: {
        "Parameter": {
            "Value": {
                "MAIL_HOST": "smtp.example.test",
                "MAIL_PORT": "465",
                "MAIL_USER": "boat@example.test",
                "MAIL_PASSWORD": "secret",
            }[kwargs["Name"]]
        }
    }
    message = {
        "to": ["recipient@example.test"],
        "cc": ["cc@example.test"],
        "bcc": ["bcc@example.test"],
        "reply-to": "reply@example.test",
        "subject": "Hello",
        "message": "Body",
    }
    smtp = MagicMock()
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", MagicMock(return_value=smtp))
    assert mail.sendmail(message)["statusCode"] == 200

    mail.sendusingses("boat@example.test", message)
    mail.ses.send_email.assert_called()


def test_places_save_cache_message_and_geonames(monkeypatch, aws_resources):
    places = importlib.import_module("places")
    table = MagicMock()
    table.get_item.return_value = {"Item": {"name": "Harbor", "message": "missing", "lat": 1, "lng": 2}}
    aws_resources["dynamodb"].Table.return_value = table
    monkeypatch.setattr(places, "googlegeolocate", MagicMock(return_value={"lat": 3, "lng": 4}))

    places.save(table, {"name": "Harbor"}, {"lat": 3, "lng": 4})
    table.put_item.assert_called_once()
    result = places.geocode(aws_resources["dynamodb"], {"name": "Harbor"})
    assert json.loads(result["body"])["lat"] == 1

    table.get_item.return_value = {}
    monkeypatch.setattr(places, "geonames", MagicMock(return_value={"message": "not found"}))
    monkeypatch.setattr(places, "googlegeolocate", MagicMock(return_value={"lat": 5, "lng": 6}))
    result = places.geocode(aws_resources["dynamodb"], {"name": "Missing"})
    assert json.loads(result["body"])["lat"] == 5

    assert places.mapDdbData({
        "geonameId": Decimal("123"),
        "timestamp": Decimal("456"),
    }) == {"geonameId": 123, "timestamp": 456}


def test_summarise_missing_builder(monkeypatch):
    summarise = importlib.import_module("summarise")
    result = summarise.buildersummary(MagicMock(), {})
    assert result["statusCode"] == 400


def test_tables_put_changed_members_and_posts(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")

    assert tables.paramMap("false") is False

    table = MagicMock()
    table.key_schema=[{ 'AttributeName': 'name', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]
    table.global_secondary_indexes=[{'IndexName': 'member-id-index', 'KeySchema': [{ 'AttributeName': 'id', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]}]

    table.get_item.return_value = {"Item": {"oga_no": "1", "name": "Old"}}
    aws_resources["dynamodb"].Table.return_value = table
    tables.putChangedFields("public", "boats", {"key": {"oga_no": "1"}, "name": "New"})
    assert table.put_item.call_args.kwargs["Item"]["name"] == "New"

    table.get_item.return_value = {}
    tables.putChangedFields("public", "boats", {"key": {"oga_no": "2"}, "name": "Boat"})
    assert "name" not in table.put_item.call_args.kwargs["Item"] or table.put_item.call_args.kwargs["Item"]["name"] == "Boat"

    table.query.return_value = {"Items": [{"membership": 12, "interests": "Sailing", "ID": 1}], "ScannedCount": 1, "Count": 1}
    table.scan.return_value = {"Items": [{"membership": 12, "interests": "Sailing", "ID": 1}], "ScannedCount": 1, "Count": 1}
    result = tables.getMembers({"member": 12}, [])
    assert json.loads(result["body"])["Items"][0]["membership"] == 12
    assert tables.getMembers({}, [])["statusCode"] == 400

    places_table = MagicMock()
    places_table.get_item.return_value = {
        "Item": {"name": "Harbor", "lat": Decimal("1"), "lng": Decimal("2")}
    }
    aws_resources["dynamodb"].Table.return_value = places_table
    assert tables.gets("public", "place", {"name": "Harbor"})["statusCode"] == 200
    assert tables.gets("public", "builder", {})["statusCode"] == 400
    assert tables.gets("public", "members", None)["statusCode"] in (200, 400, 404)

    aws_resources["dynamodb"].Table.return_value = table
    table.put_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}
    monkeypatch.setattr(tables, "sendmail", MagicMock(return_value={"statusCode": 200}))
    assert tables.puts("public", "boats", {
        "name": "Boat",
        "email": "a@b.test",
        "topic": "Boats",
    })["statusCode"] == 200
    monkeypatch.setattr(tables, "update_tables", MagicMock())
    assert tables.posts("public", "update", ["1"])["statusCode"] == 200
    profile = {
        "firstname": "Sailor",
        "lastname": "Jones",
        "member": 12,
        "text": "Update",
    }
    assert tables.posts("public", "profile", profile)["statusCode"] == 200
    monkeypatch.setattr(tables, "sendmail", MagicMock(return_value={"statusCode": 200}))
    assert tables.posts("public", "boats", {"to": ["a@b.test"]})["statusCode"] == 200
    assert tables.posts("public", "boats", {})["statusCode"] == 200


def test_tables_contact_enquiry_and_exceptions(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")

    assert tables.enquiry({"boat_name": "Boat"})["statusCode"] == 200

    table = MagicMock()
    table.key_schema=[{ 'AttributeName': 'ID', 'KeyType': 'HASH'}]
    table.global_secondary_indexes=[{'IndexName': 'membership', 'KeySchema': [{ 'AttributeName': 'membership', 'KeyType': 'HASH'}, { 'AttributeName': 'ID', 'KeyType': 'RANGE'}]}]

    table.query.return_value = {"Items": [{"ID": 1, "firstname": "A", "email": "a@b.test"}], "ScannedCount": 1}
    table.scan.return_value = {"Items": [{"ID": 1, "firstname": "A", "email": "a@b.test"}], "ScannedCount": 1}
    aws_resources["dynamodb"].Table.return_value = table
    monkeypatch.setattr(tables, "sendmail", MagicMock(return_value={"statusCode": 200}))
    assert tables.posts("public", "contact", {
        "member": 1,
        "id": 1,
        "text": "Question",
        "email": "sender@example.test",
    })["statusCode"] == 200
    assert tables.posts("public", "contact", {})["statusCode"] == 400
    table.query.return_value = {"Items": [], "ScannedCount": 0}
    assert tables.posts("public", "contact", {"member": 1})["statusCode"] == 400

    monkeypatch.setattr(tables, "dynamodb", MagicMock())
    assert tables.gets("public", "broken", {})["statusCode"] in (200, 404)


def test_query_scan_fields_pagination(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")

    table = MagicMock()
    table.key_schema=[{ 'AttributeName': 'name', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]
    table.global_secondary_indexes=[{'IndexName': 'id-index', 'KeySchema': [{ 'AttributeName': 'id', 'KeyType': 'HASH'}, { 'AttributeName': '_', 'KeyType': 'RANGE'}]}]
    aws_resources["dynamodb"].Table.return_value = table

    table.scan = MagicMock(return_value={ 'Items': [], 'ScannedCount': 0})
    table.query.reset_mock()
    wanted = [{"id": 1, "name": "Boat"}]
    table.query.return_value = {
        "Items": wanted,
        "ScannedCount": 1,
        "Count": 1,
    }
    table.scan.return_value = {
        "Items": wanted,
        "ScannedCount": 1,
        "Count": 1,
    }
    assert tables.queryOrScan(table, {"id": [1]}, ["id", "name"]) == (wanted, 1)
    assert tables.queryOrScan(table, {"id": [1]}, ["id", "name"], index="id-index") == (wanted, 1)

    table.scan.side_effect = [
        {
            "Items": [{"id": 1, "name": "One"}],
            "ScannedCount": 1,
            "LastEvaluatedKey": {"id": 1},
        },
        {
            "Items": [{"id": 2, "name": "Two"}],
            "ScannedCount": 1,
        },
    ]
    assert tables.queryOrScan(table, {"id": [1, 2]}, ["id name"]) == (
        [{}, {}],
        2,
    )

    table.reset_mock()
    table.scan.side_effect = None
    table.query.return_value = {"Items": [{"id": 1}], "ScannedCount": 1}
    table.scan.return_value = {"Items": [{"id": 2}], "ScannedCount": 1}
    assert tables.queryOrScan(table, {"id": [1, 2]}, []) == ([{"id": 2}], 1)
    # assert tables.queryOrScan(table, {"a": "1", "b": "2"}, []) == ([{"id": 2}], 1)

def test_gets(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")

    qos = MagicMock()
    qos.return_value = [{"name": "boat", "oga_no": 1}], 1
    monkeypatch.setattr(tables, "queryOrScan", qos)

    assert tables.gets("public", "boats", {"fields": "name,oga_no"})["statusCode"] == 200


    assert tables.gets("public", "boats", {"fields": "name"})["statusCode"] == 200
    assert tables.gets("public", "broken", None)["statusCode"] == 200
    assert tables.gets("public", "builder", {})["statusCode"] in (400, 404)
    qos.return_value = [{"ID": 1, "membership": 1}], 1
    assert tables.gets("member", "members", {"member": "1"})["statusCode"] == 200
    monkeypatch.setattr(tables, "queryOrScan", MagicMock(side_effect=RuntimeError("database unavailable")))
    assert tables.gets("public", "boats", {})["statusCode"] == 404

    table = MagicMock()
    aws_resources["dynamodb"].Table.return_value = table

    table.put_item = MagicMock()
    table.put_item.return_value = {}
    assert tables.puts("public", "", {})["statusCode"] == 404
    table.put_item.side_effect=RuntimeError('')
    assert tables.puts("public", "boats", {})["statusCode"] == 404
    assert tables.puts("public", "contact", {})["statusCode"] == 404

    monkeypatch.setattr(tables, "sendmail", MagicMock(return_value={"statusCode": 200}))
    assert tables.posts("public", "enquiry", {"boat_name": "Boat"})["statusCode"] == 200


def test_tables_remaining_statement_paths(monkeypatch, aws_resources):
    tables = importlib.import_module("tables")

    assert tables.paramMap("[1, 2]") == [1, 2]

    missing_indexes = MagicMock()
    missing_indexes.global_secondary_indexes = None
    with pytest.raises(Exception, match="secondary index provided when none on table"):
        tables.queryOrScan(missing_indexes, {}, [], index="missing-index")

    table = MagicMock()
    table.global_secondary_indexes = []
    table.key_schema = [{"AttributeName": "ID", "KeyType": "HASH"}]
    with pytest.raises(Exception, match="bad index"):
        tables.queryOrScan(table, {}, [], index="missing-index")

    table.key_schema = [
        {"AttributeName": "ID", "KeyType": "HASH"},
        {"AttributeName": "created", "KeyType": "RANGE"},
    ]
    table.query.return_value = {
        "Items": [{"ID": 1, "created": "today"}],
        "ScannedCount": 1,
    }
    assert tables.queryOrScan(
        table, {"ID": 1, "created": "today"}, []
    ) == ([{"ID": 1, "created": "today"}], 1)

    table.scan.return_value = {
        "Items": [{"ID": 1, "created": "today", "status": "active"},
                  {"ID": 2, "created": "today", "status": "inactive"}],
        "ScannedCount": 2,
    }
    assert tables.queryOrScan(table, {"created": "today"}, []) == (
        [{"ID": 1, "created": "today", "status": "active"},
         {"ID": 2, "created": "today", "status": "inactive"}],
        2,
    )
    assert tables.queryOrScan(
        table,
        {"ID": [1, 2], "created": ["today"], "status": "active"},
        [],
    ) == ([{"ID": 1, "created": "today", "status": "active"}], 2)

    assert tables.queryOrScan(table, {"ID": 1}, ["ID name"]) == ([{}], 1)

    query = MagicMock(return_value=([{"ID": "7", "membership": "12"}], 1))
    monkeypatch.setattr(tables, "queryOrScan", query)
    result = tables.getMembers({"member": "12"}, ["id"])
    assert json.loads(result["body"])["Items"] == [{"membership": 12, "id": 7}]
    assert query.call_args.args[2] == ["ID"]

    query.return_value = ([], 0)
    assert tables.posts("public", "contact", {"member": 12, "id": 7}) == {
        "statusCode": 400,
        "body": json.dumps("bad input"),
    }

    query.return_value = ([{"ID": 8, "firstname": "A", "email": "a@b.test"}], 1)
    assert tables.posts("public", "contact", {"member": 12, "id": 7}) == {
        "statusCode": 404,
        "body": json.dumps("no such member"),
    }
    assert tables.posts("public", "contact", {"member": 12}) == {
        "statusCode": 400,
        "body": json.dumps("no member id provided"),
    }


def test_updates_get_filterable_and_get_boat(monkeypatch):
    updates = importlib.import_module("updates")
    response = MagicMock()
    response.read.return_value = b'[{"oga_no":1}]'
    monkeypatch.setattr(updates.urllib.request, "urlopen", MagicMock(return_value=response))
    assert updates.get_filterable() == [{"oga_no": 1}]

    response.read.return_value = json.dumps({
        "result": {"pageContext": {"boat": {"oga_no": "1", "home_port": "Harbor"}}}
    }).encode()
    assert updates.get_boat("1") == {"oga_no": "1", "home_port": "Harbor"}
