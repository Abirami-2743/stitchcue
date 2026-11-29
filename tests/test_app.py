import io
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.assistant import detect
from app.config import get_config
from app.names import mentions
from app.main import app
from app.numbers import words_to_digits
from app.parser import is_yes, parse_date, parse_order

CONFIG = get_config()
TODAY = date(2026, 11, 28)  # a Saturday
FULL = CONFIG["examples"][0]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    return TestClient(app)


@pytest.mark.parametrize("spoken,digits", [
    ("thirty six", "36"), ("thirty-six and a half", "36.5"), ("six hundred", "600"),
    ("one thousand two hundred and fifty", "1250"), ("nine eight seven", "9 8 7"),
    ("fourteen point five", "14.5"),
])
def test_numbers(spoken, digits):
    assert words_to_digits(spoken) == digits


def test_full_sentence():
    fields, warnings = parse_order(FULL, CONFIG, TODAY)
    assert warnings == []
    assert fields["customer_name"] == "Priya"
    assert fields["garment"] == "blouse"
    assert fields["measurements"] == {"chest": 34, "waist": 28, "shoulder": 14, "length": 15,
                                      "sleeve": 10, "front_neck": 7, "back_neck": 8}
    assert fields["options"] == {"neck_style": "Boat neck"}
    assert (fields["due_date"], fields["price"], fields["advance"]) == ("2026-12-04", 600, 200)


def test_sleeve_length_is_not_garment_length():
    fields, _ = parse_order("sleeve length 10", CONFIG, TODAY)
    assert fields["measurements"] == {"sleeve": 10}


def test_phone_spoken_digit_by_digit():
    fields, _ = parse_order("phone nine eight seven six five four three two one zero", CONFIG, TODAY)
    assert fields["phone"] == "9876543210"


def test_impossible_measurement_is_rejected():
    fields, warnings = parse_order("chest 360", CONFIG, TODAY)
    assert "measurements" not in fields and warnings


def test_note_words_do_not_change_the_order():
    fields, _ = parse_order("shirt, note keep the old blouse as sample", CONFIG, TODAY)
    assert fields["garment"] == "shirt" and "blouse" in fields["notes"]


@pytest.mark.parametrize("phrase,expected", [
    ("tomorrow", date(2026, 11, 29)), ("day after tomorrow", date(2026, 11, 30)),
    ("in 2 weeks", date(2026, 12, 12)), ("saturday", date(2026, 12, 5)),
    ("5 january", date(2027, 1, 5)), ("december 3rd", date(2026, 12, 3)), ("31 february", None),
])
def test_dates(phrase, expected):
    assert parse_date(phrase, TODAY) == expected


@pytest.mark.parametrize("reply,ok", [
    ("yes, correct", True), ("okay", True), ("no", False), ("not correct", False),
    ("yes but change the waist", False), ("hmm", False),
])
def test_confirmation_words(reply, ok):
    assert is_yes(reply, CONFIG) is ok


def both_yes(client, order):
    url = f"/api/orders/{order['id']}"
    heard = client.post(f"{url}/confirm", json={"version": order["version"], "reply": "yes"}).json()
    return client.post(f"{url}/tailor-confirm", json={"version": heard["version"]}).json()


def test_cannot_cut_before_confirmation(client):
    order = client.post("/api/orders", json={"text": FULL}).json()
    response = client.post(f"/api/orders/{order['id']}/advance", json={"version": order["version"]})
    assert response.status_code == 409


def test_incomplete_order_cannot_be_confirmed(client):
    order = client.post("/api/orders", json={"text": "customer Meena, blouse"}).json()
    body = {"version": order["version"], "reply": "yes"}
    assert client.post(f"/api/orders/{order['id']}/confirm", json=body).status_code == 422


def test_change_after_confirmation_needs_a_new_yes(client):
    order = client.post("/api/orders", json={"text": FULL}).json()
    url = f"/api/orders/{order['id']}"
    confirmed = both_yes(client, order)
    assert confirmed["status"] == "confirmed"
    changed = client.post(f"{url}/speech", json={"text": "change waist to thirty two"}).json()
    assert changed["status"] == "draft" and changed["data"]["measurements"]["waist"] == 32
    stale = client.post(f"{url}/confirm", json={"version": order["version"], "reply": "yes"})
    assert stale.status_code == 409


def test_locked_once_cutting_starts(client):
    order = client.post("/api/orders", json={"text": FULL}).json()
    url = f"/api/orders/{order['id']}"
    order = both_yes(client, order)
    client.post(f"{url}/advance", json={"version": order["version"]})
    assert client.post(f"{url}/speech", json={"text": "waist 33"}).status_code == 409
    assert client.delete(url).status_code == 409


def test_nonsense_creates_nothing(client):
    assert client.post("/api/orders", json={"text": "hello there"}).status_code == 422
    assert client.get("/api/orders").json() == []


def test_review_only_after_delivery_and_only_once(client):
    order = client.post("/api/orders", json={"text": FULL}).json()
    url = f"/api/orders/{order['id']}"
    body = {"rating": 5, "comment": "Fits well"}
    assert client.post(f"{url}/review", json=body).status_code == 409
    order = both_yes(client, order)
    while order["next_status"]:
        order = client.post(f"{url}/advance", json={"version": order["version"]}).json()
    assert client.post(f"{url}/review", json=body).status_code == 201
    assert client.post(f"{url}/review", json=body).status_code == 409
    assert client.get("/api/reviews").json()[0]["name"] == "Priya"


@pytest.mark.parametrize("path", ["/", "/desk", "/slip?id=1", "/ask"])
def test_pages_load(client, path):
    assert client.get(path).status_code == 200


@pytest.mark.parametrize("lang", ["ta", "hi"])
def test_example_in_each_language(lang):
    fields, warnings = parse_order(CONFIG["languages"][lang]["example"], CONFIG, TODAY, lang)
    assert warnings == []
    assert fields["customer_name"] in ("பிரியா", "प्रिया")
    assert fields["garment"] == "blouse"
    assert fields["measurements"] == {"chest": 34, "waist": 28, "shoulder": 14, "length": 15, "sleeve": 10,
                                      "front_neck": 7, "back_neck": 8}
    assert (fields["due_date"], fields["price"], fields["advance"]) == ("2026-12-04", 600, 200)


@pytest.mark.parametrize("lang,text", [
    ("ta", "மார்பு முப்பத்தாறு இடுப்பு முப்பது விலை அறுநூறு"),
    ("ta", "மார்பு முப்பத்தி ஆறு இடுப்பு முப்பது விலை ஆறு நூறு"),
    ("hi", "छाती छत्तीस कमर तीस कीमत छह सौ"),
])
def test_spoken_number_words(lang, text):
    fields, _ = parse_order(text, CONFIG, TODAY, lang)
    assert fields["measurements"] == {"chest": 36, "waist": 30}
    assert fields["price"] == 600


@pytest.mark.parametrize("lang,reply,ok", [
    ("ta", "ஆமா சரி", True), ("ta", "சரி ஆனால் இடுப்பு", False), ("ta", "இல்லை", False),
    ("hi", "हाँ सही है", True), ("hi", "सही नहीं है", False), ("hi", "हाँ लेकिन कमर बदलो", False),
])
def test_confirmation_in_each_language(lang, reply, ok):
    assert is_yes(reply, CONFIG, lang) is ok


def test_read_back_follows_language(client):
    order = client.post("/api/orders", json={"text": CONFIG["languages"]["ta"]["example"], "lang": "ta"}).json()
    assert "இது சரியா" in order["read_backs"]["ta"] and "Is this correct" in order["read_backs"]["en"]
    assert client.post("/api/orders", json={"text": "blouse", "lang": "xx"}).status_code == 422


@pytest.mark.parametrize("lang,text", [
    ("en", "customer Priya blouse chest 36 waist 30 length 15 Friday delivery 600 rupees advance 200 rupees"),
    ("ta", "customer பிரியா blouse chest 36 இடுப்பு 30 length 15 Friday delivery price 600 advance 200"),
    ("ta", "கஸ்டமர் பிரியா பிளவுஸ் செஸ்ட் தர்ட்டி சிக்ஸ் வெயிஸ்ட் தர்ட்டி லெங்த் பிப்டீன் ப்ரைடே டெலிவரி பிரைஸ் 600 அட்வான்ஸ் 200"),
    ("hi", "कस्टमर नेम प्रिया ब्लाउज चेस्ट थर्टी सिक्स वेस्ट थर्टी लेंथ फिफ्टीन फ्राइडे डिलीवरी प्राइस 600 एडवांस 200"),
])
def test_mixed_language_speech(lang, text):
    fields, warnings = parse_order(text, CONFIG, TODAY, lang)
    assert warnings == []
    assert fields["measurements"] == {"chest": 36, "waist": 30, "length": 15}
    assert (fields["due_date"], fields["price"], fields["advance"]) == ("2026-12-04", 600, 200)


def test_real_transcript_from_a_voice_test():
    heard = ("Customer paid This is Priya blouse vanthu 36 blouse chest 36 waist 30 upper sleeve "
             "lining irukanu advanced 200 karvaunga delivery vanthu Friday app ko kudukanu.")
    fields, _ = parse_order(heard, CONFIG, TODAY)
    assert fields["customer_name"] == "Priya"
    assert fields["measurements"] == {"chest": 36, "waist": 30}
    assert fields["options"] == {"lining": "With lining"}
    assert (fields["advance"], fields["due_date"]) == (200, "2026-12-04")
    assert "price" not in fields  # never guess a number


def test_real_tamil_english_transcript_from_chrome():
    heard = ("கஸ்டமர் பேர் வந்துட்டு அக்ஷரா பிளவுஸ் ஸ்டிச் பண்ண கொடுத்துருக்காங்க. செஸ்ட்டு வந்துட்டு தேர்ட்டி "
             "வெய்ஸ்ட் வந்துட்டு ட்வெண்ட்டி எயிட் ஸ்லீவ் நெக் இருக்கணும் லைனிங் போட்டிருக்கணும். டோட்டல் ப்ரைஸ் "
             "வந்துட்டு சிக்ஸ் ஹண்ட்ரெட் 200 ஏற்கனவே பே பண்ணிட்டாங்க. அவ்வளோ தான்.")
    fields, warnings = parse_order(heard, CONFIG, TODAY, "ta")
    assert warnings == []
    assert fields["customer_name"] == "அக்ஷரா"
    assert fields["measurements"] == {"chest": 30, "waist": 28}
    assert fields["options"] == {"lining": "With lining"}
    assert (fields["price"], fields["advance"]) == (600, 200)
    assert "due_date" not in fields


def test_cloud_voice_is_off_without_a_key(client, monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    assert client.get("/api/config").json()["cloud_voice"]["enabled"] is False
    response = client.post("/api/transcribe", content=b"x", headers={"Content-Type": "audio/webm"})
    assert response.status_code == 503


def test_cloud_voice_sends_codemix_request_and_hides_the_key(client, monkeypatch):
    sent = {}

    def fake(request, timeout):
        sent["body"], sent["key"] = request.data, request.get_header("Api-subscription-key")
        return io.BytesIO(json.dumps({"transcript": "chest 36"}).encode())

    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr("urllib.request.urlopen", fake)
    response = client.post("/api/transcribe?lang=ta", content=b"audio", headers={"Content-Type": "audio/webm"})
    assert response.json() == {"text": "chest 36"}
    assert b"codemix" in sent["body"] and b"ta-IN" in sent["body"] and sent["key"] == "test-key"
    assert "test-key" not in client.get("/api/config").text


def test_one_yes_is_not_enough(client):
    order = client.post("/api/orders", json={"text": FULL}).json()
    url = f"/api/orders/{order['id']}"
    assert client.post(f"{url}/tailor-confirm", json={"version": 1}).status_code == 409
    heard = client.post(f"{url}/confirm", json={"version": 1, "reply": "yes"}).json()
    assert heard["status"] == "draft"
    changed = client.post(f"{url}/speech", json={"text": "waist 30"}).json()
    assert changed["customer_reply"] is None  # a change needs both yeses again


def test_self_correction_keeps_the_last_number():
    fields, warnings = parse_order("waist 32, no, 34", CONFIG, TODAY)
    assert fields["measurements"] == {"waist": 34} and "using 34, not 32" in warnings[0]


def test_vague_neck_depth_is_asked_not_guessed():
    fields, warnings = parse_order("blouse deep back neck", CONFIG, TODAY)
    assert "measurements" not in fields and "how many inches" in warnings[0]


def test_limits_depend_on_garment():
    assert parse_order("pant length 40", CONFIG, TODAY)[1] == []
    assert parse_order("blouse length 40", CONFIG, TODAY)[1]


def test_read_back_audio(client, monkeypatch):
    order = client.post("/api/orders", json={"text": FULL}).json()
    url = f"/api/orders/{order['id']}/speech-audio"
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    assert client.get(url).status_code == 503
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr("urllib.request.urlopen",
                        lambda request, timeout: io.BytesIO(json.dumps({"audios": ["aGk="]}).encode()))
    assert client.get(url + "?lang=hi").content == b"hi"


def test_real_sarvam_tamil_transcript():
    heard = ("Customer பெயர் Meena, blouse, chest 36, இடுப்பு 30, தோல் 14, நீளம் 15, கை 10, முன்கழுத்து 7, "
             "பின்கழுத்து 8, வெள்ளிக்கிழமை அன்னைக்கு delivery, விலை 700, advance 250.")
    fields, warnings = parse_order(heard, CONFIG, TODAY, "ta")
    assert warnings == []
    assert fields["measurements"] == {"chest": 36, "waist": 30, "shoulder": 14, "length": 15,
                                      "sleeve": 10, "front_neck": 7, "back_neck": 8}
    assert (fields["due_date"], fields["price"], fields["advance"]) == ("2026-12-04", 700, 250)


def test_asks_one_question_and_accepts_a_bare_number(client):
    order = client.post("/api/orders", json={"text": "customer Meena blouse chest 34 waist 28"}).json()
    assert order["asks"]["en"] == "What is the shoulder measurement?"
    after = client.post(f"/api/orders/{order['id']}/speech", json={"text": "fourteen"}).json()
    assert after["data"]["measurements"]["shoulder"] == 14


def test_change_is_announced(client):
    order = client.post("/api/orders", json={"text": FULL}).json()
    after = client.post(f"/api/orders/{order['id']}/speech", json={"text": "back neck 7"}).json()
    assert after["changed"] == ["back_neck"] and "from 8 to 7" in after["announcement"]
    assert after["data"]["corrections"] == 1


@pytest.mark.parametrize("lang,text,intent", [
    ("en", "What is due this week?", "due_week"), ("en", "Read Priya's order", "read"),
    ("en", "repeat", "repeat"), ("ta", "இந்த வாரம் என்ன due", "due_week"), ("ta", "Priya ஆர்டர் படிங்க", "read"),
    ("hi", "इस हफ्ते क्या देना है", "due_week"), ("hi", "Priya का ऑर्डर पढ़ो", "read"),
    ("en", FULL, None), ("en", "change waist to 30", None),
])
def test_command_detection(lang, text, intent):
    assert detect(text, CONFIG, lang) == intent


def test_commands_read_due_and_complete(client):
    assert client.post("/api/samples").status_code == 201
    assert client.post("/api/samples").status_code == 409
    due = client.post("/api/command", json={"text": "what is due this week"}).json()["say"]
    assert due.index("Lakshmi") < due.index("Divya") and "not confirmed" in due
    read = client.post("/api/command", json={"text": "read Lakshmi's order"}).json()
    assert read["say"].startswith("Not confirmed")
    order = client.get(f"/api/orders/{read['order_id']}").json()
    both_yes(client, order)
    ask = client.post("/api/command", json={"text": "Lakshmi order completed"}).json()
    assert ask["intent"] == "completed"
    done = client.post(f"/api/orders/{ask['order_id']}/complete", json={"version": ask["version"]}).json()
    assert done["status"] == "delivered"


@pytest.mark.parametrize("lang,text", [
    ("hi", "प्रिया का order बताओ।"), ("ta", "பிரியா ஆர்டர் சொல்லுங்க"), ("en", "read Priya's order"),
])
def test_name_is_found_across_scripts(client, lang, text):
    client.post("/api/orders", json={"text": FULL})
    result = client.post("/api/command", json={"text": text, "lang": lang}).json()
    assert result["intent"] == "read" and "Priya" in result["say"]


def test_two_priyas_are_listed_then_chosen_by_number(client):
    first = client.post("/api/orders", json={"text": FULL}).json()
    second = client.post("/api/orders", json={"text": FULL}).json()
    result = client.post("/api/command", json={"text": "read Priya's order"}).json()
    assert result["intent"] == "none"
    assert f"order {first['id']}" in result["say"] and f"order {second['id']}" in result["say"]
    chosen = client.post("/api/command", json={"text": f"read order {second['id']}"}).json()
    assert chosen["order_id"] == second["id"]


def test_different_names_do_not_match():
    assert not mentions("read Priyanka order", "Priya")
    assert not mentions("मीना का order", "Priya")


def test_sound_alike_numbers_are_questioned_not_swapped():
    fields, warnings = parse_order("blouse length 50", CONFIG, TODAY)
    assert "measurements" not in fields and "15 or 50" in warnings[0]
    assert parse_order("blouse length one five", CONFIG, TODAY)[0]["measurements"] == {"length": 15}


def test_same_names_are_flagged_and_told_apart(client):
    first = client.post("/api/orders", json={"text": "customer Priya, blouse, chest 36, due Friday"}).json()
    second = client.post("/api/orders", json={"text": "customer Priya Kumar, blouse, chest 40, phone 9876543210, due Friday"}).json()
    assert second["data"]["customer_name"] == "Priya Kumar"
    assert any(f"#{first['id']}" in w for w in second["warnings"])

    both = client.post("/api/command", json={"text": "read Priya's order"}).json()["say"]
    assert "Priya Kumar" in both and "3 2 1 0" in both
    one = client.post("/api/command", json={"text": "read Priya Kumar's order"}).json()
    assert one["order_id"] == second["id"] and "Chest 40" in one["say"]
    hindi = client.post("/api/command", json={"text": "प्रिया का order बताओ", "lang": "hi"}).json()["say"]
    assert "Priya Kumar" in hindi

    client.post(f"/api/orders/{second['id']}/speech", json={"text": "chest 42", "version": second["version"]})
    assert client.get(f"/api/orders/{first['id']}").json()["data"]["measurements"]["chest"] == 36


def test_names_match_between_tamil_and_hindi():
    from app.names import mentions
    assert mentions("பிரியா ஆர்டர்", "प्रिया") and mentions("प्रिया का", "பிரியா")
    assert not mentions("priyanka order", "Priya")


def test_app_can_be_installed_on_a_phone(client):
    for page in ("/", "/desk", "/ask", "/slip"):
        assert "/static/manifest.json" in client.get(page).text
    manifest = client.get("/static/manifest.json").json()
    assert manifest["display"] == "standalone"
    for icon in manifest["icons"]:
        assert client.get(icon["src"]).headers["content-type"] == "image/png"


def test_paid_voice_has_a_daily_limit(client, monkeypatch):
    from app import stt
    from app.config import get_config
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setitem(get_config(), "cloud_daily_limit", 2)
    monkeypatch.setattr(stt, "_used", {"day": None, "calls": 0})
    monkeypatch.setattr(stt, "transcribe", lambda *args: "chest 36")
    send = lambda: client.post("/api/transcribe", content=b"audio", headers={"Content-Type": "audio/webm"})
    assert [send().status_code for _ in range(3)] == [200, 200, 429]


def test_everyday_tamil_due_questions():
    from app import assistant
    from app.config import get_config
    for text in ("இந்த வாரம் என்ன தரணும்?", "இந்த வாரம் தர வேண்டிய ஆர்டர் என்ன?", "இந்த வாரம் என்ன குடுக்கணும்?"):
        assert assistant.detect(text, get_config(), "ta") == "due_week"


def test_reading_an_order_speaks_to_the_tailor(client):
    order = client.post("/api/orders", json={"text": "customer Meena, blouse, chest 34, due Friday"}).json()
    told = client.post("/api/command", json={"text": "read Meena's order"}).json()["say"]
    assert "Meena's blouse order." in told and "please check" not in told and "Is this correct" not in told
    assert "please check" in order["read_backs"]["en"]  # the customer's read-back is unchanged


@pytest.mark.parametrize("lang,said,weekday", [
    ("ta", "செவ்வாய்க்கிழமை", 1), ("ta", "செவ்வாய் கிழமை வேணும்", 1), ("ta", "வெள்ளிக்கிழமைக்குள்ள", 4),
    ("ta", "திங்கட்கிழமை டெலிவரி", 0), ("ta", "ஞாயித்துக்கிழமை", 6), ("ta", "வியாழக்கிழமை தரணும்", 3),
    ("hi", "मंगलवार तक", 1), ("hi", "शुक्र वार को चाहिए", 4), ("hi", "इतवार", 6), ("en", "Tuesday", 1),
])
def test_weekdays_in_each_language(lang, said, weekday):
    from app.config import get_config
    from app.parser import parse_order
    fields, _ = parse_order(said, get_config(), date(2026, 11, 29), lang)
    assert date.fromisoformat(fields["due_date"]).weekday() == weekday


def test_names_that_look_like_days_are_not_dates():
    from app.config import get_config
    from app.parser import parse_order
    fields, _ = parse_order("customer रवि blouse", get_config(), date(2026, 11, 29), "hi")
    assert fields["customer_name"] == "रवि" and "due_date" not in fields