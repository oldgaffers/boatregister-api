import importlib
import json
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


def test_credentials_guest_and_member(aws_clients):
    credentials = importlib.import_module("credentials")
    cognito = aws_clients.setdefault("cognito-identity", MagicMock())
    cognito.get_id.return_value = {"IdentityId": "guest-id"}
    cognito.get_open_id_token_for_developer_identity.return_value = {
        "IdentityId": "member-id",
        "Token": "token",
    }

    guest = json.loads(credentials.guest("pool", "bucket")["body"])
    member = json.loads(credentials.member("pool", "user")["body"])

    assert guest["identityId"] == "guest-id"
    assert guest["identityPoolId"] == "eu-west-1:pool"
    assert member["token"] == "token"
    cognito.get_open_id_token_for_developer_identity.assert_called_once_with(
        IdentityPoolId="eu-west-1:pool", Logins={"oga.org.uk": "user"}
    )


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
    result = places.geocode(aws_resources["dynamodb"], {"name": "Harbor"}, 10)
    assert json.loads(result["body"])["lat"] == 1.2
    table.get_item.assert_called_once_with(Key={"name": "Harbor"})


def test_shuffle_success_and_failure(monkeypatch, aws_clients):
    shuffle = importlib.import_module("shuffle")
    aws_clients["ssm"].get_parameter.return_value = {
        "Parameter": {"Value": "github-token"}
    }
    response = MagicMock(ok=True)
    monkeypatch.setattr(shuffle.requests, "post", MagicMock(return_value=response))
    assert json.loads(shuffle.shuffle()["body"]) == "boats shuffled"
    response.ok = False
    response.status_code = 502
    response.json.return_value = {"error": "failed"}
    result = shuffle.shuffle()
    assert result["statusCode"] == 502
    assert json.loads(result["body"]) == {"error": "failed"}


def test_summary_wrappers_and_openai_response(monkeypatch, aws_clients):
    summarise = importlib.import_module("summarise")
    monkeypatch.setattr(
        summarise, "fetch_boatbuilder_history", MagicMock(return_value={"legacy": "history"})
    )
    assert summarise.buildersummary(MagicMock(), "Builder", "Harbor", 0)["statusCode"] == 200
    monkeypatch.setattr(summarise, "fetch_boatbuilder_history", MagicMock(return_value=None))
    assert summarise.buildersummary(MagicMock(), "Builder", "Harbor", 0)["statusCode"] == 404

    module = importlib.import_module("summarise_with_openai")
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"origins":"Founded"}'))]
    )
    client = MagicMock()
    client.chat.completions.create.return_value = completion
    monkeypatch.setattr(module, "OpenAI", MagicMock(return_value=client))
    assert module.summarise("Builder", []) == {"origins": "Founded"}
    client.chat.completions.create.assert_called_once()


def test_tables_helpers_get_and_put(aws_resources):
    tables = importlib.import_module("tables")
    assert tables.map_values({"value": Decimal("3")}) == {"value": 3}
    assert tables.paramMap("true") is True
    assert tables.paramMap("12") == 12
    assert tables.paramMap("other") == "other"

    table = MagicMock()
    table.scan.return_value = {"Items": [{"id": 1}], "ScannedCount": 1}
    aws_resources["dynamodb"].Table.return_value = table
    get_result = tables.gets("public", "boats", {}, 1)
    assert get_result["statusCode"] == 200
    assert json.loads(get_result["body"])["Count"] == 1
    table.put_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 201}}
    assert tables.puts("public", "boats", {"name": "Boat"})["statusCode"] == 201
    assert tables.puts("public", "", {})["statusCode"] == 404


def test_tables_posts_and_query_scan():
    tables = importlib.import_module("tables")
    table = MagicMock()
    table.query.return_value = {"Items": [{"id": 1}], "ScannedCount": 2}
    assert tables.queryOrScan(table, "id", [1], ["id"]) == ([{"id": 1}], 2)

    table.scan.side_effect = [
        {"Items": [{"id": 1}], "ScannedCount": 1, "LastEvaluatedKey": {"id": 1}},
        {"Items": [{"id": 2}], "ScannedCount": 1},
    ]
    assert tables.queryOrScan(table, "id", [1, 2], ["id"]) == (
        [{"id": 1}, {"id": 2}],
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
