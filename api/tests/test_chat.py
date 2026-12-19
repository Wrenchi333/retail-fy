"""Assistant: shop-scoped tools, the Gemini function-calling loop (mocked client) and the SSE endpoint."""

import json
from datetime import date
from types import SimpleNamespace

import pytest
from google.genai import errors, types

from app.chat import tools
from app.chat.prompt import system_prompt
from app.db import new_session
from app.llm.base import ChatEvent, ChatTurn, LLMError
from app.llm.gemini import GeminiProvider
from app.models import Shop
from app.seed.gst_rates import load_csv, upsert_rates
from tests.conftest import signup
from tests.test_analytics import TODAY, books  # noqa: F401  (fixture)


# ---- tools ---------------------------------------------------------------------------------------------------------

def run(shop_id, name, **args):
    with new_session(shop_id) as s:
        return tools.execute(s, shop_id, name, args, TODAY)


def test_get_pl_tool(books):  # noqa: F811
    a, _ = books
    r = run(a.id, "get_pl", period="monthly")
    april = r["buckets"][-1]
    assert april["label"] == "Apr 2026" and april["sales"] == 2500.0 and april["net_profit"] == -680.0
    assert april["input_tax_credit"] == 204.0 and r["totals"]["sales"] == 3500.0
    assert run(a.id, "get_pl", period="hourly") == {"error": "period must be one of daily, weekly, monthly, annual"}


def test_top_products_and_margins(books):  # noqa: F811
    a, _ = books
    top = run(a.id, "top_products", month="2026-04", sort_by="profit")
    assert top["month"] == "April 2026" and [p["product"] for p in top["products"]] == ["Atta", "Cola"]
    assert top["products"][0]["margin_pct"] == 40.0
    assert "error" in run(a.id, "top_products", month="April")
    assert "error" in run(a.id, "top_products", month="2027-01")
    m = run(a.id, "product_margins", from_date="2026-04-01", to_date="2026-04-10")
    assert m["lowest_margin"][0]["product"] == "Atta" and m["highest_margin"][0]["product"] == "Cola"


def test_find_invoices_stays_inside_the_shop(books):  # noqa: F811
    a, b = books
    r = run(a.id, "find_invoices", kind="sale")
    assert r["matching_invoices"] == 3
    r = run(a.id, "find_invoices", from_date="2026-04-05", to_date="2026-04-06")
    assert {i["kind"] for i in r["invoices"]} == {"expense"}
    # Shop B's 99,999 sale never appears for shop A.
    assert all(i["total_incl_gst"] < 99999 for i in run(a.id, "find_invoices", limit=30)["invoices"])
    assert run(b.id, "find_invoices", kind="sale")["matching_invoices"] == 1
    assert "error" in run(a.id, "find_invoices", payment="maybe")


def test_gst_due_summary(books):  # noqa: F811
    a, _ = books
    r = run(a.id, "gst_due_summary", month="2026-04")
    assert (r["output_gst"], r["input_tax_credit"], r["net_gst_payable"]) == (300.0, 204.0, 96.0)
    assert r["usual_due_dates_monthly_filers"] == {"GSTR-1": "2026-05-11", "GSTR-3B": "2026-05-20"}
    assert r["b2c_sales_invoices"] == 2 and r["sales_tax_split"]["igst"] == 0.0


def test_gst_rate_lookup(db, books):  # noqa: F811
    a, _ = books
    upsert_rates(db, load_csv())
    db.commit()
    r = run(a.id, "gst_rate_lookup", query="chini")
    assert r["matches"][0]["item"] == "Sugar" and r["matches"][0]["rate_pct"] == 5.0
    r = run(a.id, "gst_rate_lookup", query="what is gst on cigarettes")  # falls back to single words
    assert r["matches"][0]["item"] == "Cigarettes" and r["matches"][0]["rate_pct"] == 40.0
    assert "error" in run(a.id, "gst_rate_lookup", query=" ")


def test_execute_rejects_unknown_tools_and_drops_extra_args(books):  # noqa: F811
    a, b = books
    assert run(a.id, "drop_tables") == {"error": "Unknown tool drop_tables"}
    # An injected shop_id argument is ignored: results are still shop A's.
    with new_session(a.id) as s:
        r = tools.execute(s, a.id, "get_pl", {"period": "monthly", "shop_id": str(b.id)}, TODAY)
    assert r["totals"]["sales"] == 3500.0


def test_tool_declarations_are_valid_for_gemini():
    for t in tools.TOOLS:
        types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
        assert t.name in tools.LABELS
    assert {t.name for t in tools.TOOLS} == {
        "get_pl", "top_products", "product_margins", "find_invoices", "gst_rate_lookup", "gst_due_summary", "search_gst_documents",
        "stock_levels",
    }


def test_system_prompt_has_date_rules_and_disclaimer():
    shop = Shop(name="Test Kirana", state_code="27", gstin=None)
    p = system_prompt(shop, "Retail-FY", date(2026, 11, 27))
    assert "Friday, 27 November 2026" in p and "FY 2026-27" in p and "Maharashtra" in p
    assert "0%, 5%, 18% and 40%" in p and "22 September 2025" in p and "1 February 2026" in p and "3% on gold" in p
    assert "Hinglish" in p and "NEVER invent notification" in p and "not\n  a CA" in p


# ---- Gemini loop with a mocked streaming client ------------------------------------------------------------------

def chunk(*parts):
    return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=list(parts)))])


class StreamModels:
    def __init__(self, scripted):
        self.scripted = list(scripted)
        self.calls = []

    def generate_content_stream(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": list(contents), "config": config})
        item = self.scripted.pop(0)
        if isinstance(item, Exception):
            raise item
        def gen():
            for c in item:
                if isinstance(c, Exception):
                    raise c
                yield c
        return gen()


def provider(scripted, **kw):
    models = StreamModels(scripted)
    return GeminiProvider(api_key="t", model="main", client=SimpleNamespace(models=models), **kw), models


def fc_part(name, args, call_id="c1"):
    return types.Part(function_call=types.FunctionCall(name=name, args=args, id=call_id), thought_signature=b"sig-123")


def test_chat_stream_runs_tools_through_executor_and_feeds_results_back():
    call = fc_part("get_pl", {"period": "monthly"})
    p, models = provider([
        [chunk(call)],
        [chunk(types.Part(text="Is mahine ")), chunk(types.Part(text="ka profit ₹34k hai.")), chunk(types.Part(text="(thinking)", thought=True))],
    ])
    executed = []

    def execute(name, args):
        executed.append((name, args))
        return {"net_profit": 34067}

    events = list(p.chat_stream([ChatTurn("user", "profit?")], "SYS", tools.TOOLS, execute))
    assert [(e.type, e.name) for e in events] == [("tool_call", "get_pl"), ("tool_result", "get_pl"), ("text", None), ("text", None)]
    assert "".join(e.text for e in events if e.type == "text") == "Is mahine ka profit ₹34k hai."  # thought text hidden
    assert executed == [("get_pl", {"period": "monthly"})]

    first, second = models.calls
    assert first["config"].automatic_function_calling.disable is True
    assert first["config"].system_instruction == "SYS"
    assert {d.name for d in first["config"].tools[0].function_declarations} >= {"get_pl", "find_invoices"}
    model_turn, tool_turn = second["contents"][-2:]
    assert model_turn.role == "model" and model_turn.parts[0] is call  # signature kept by passing the part back
    fr = tool_turn.parts[0].function_response
    assert fr.name == "get_pl" and fr.id == "c1" and fr.response == {"result": {"net_profit": 34067}}


def test_chat_stream_forces_text_after_max_rounds_and_survives_tool_errors():
    p, models = provider([[chunk(fc_part("get_pl", {"period": "x"}))], [chunk(fc_part("get_pl", {"period": "y"}, "c2"))], [chunk(types.Part(text="done"))]])

    def boom(name, args):
        raise RuntimeError("db down")

    events = list(p.chat_stream([ChatTurn("user", "q")], "S", tools.TOOLS, boom, max_rounds=2))
    results = [e.result for e in events if e.type == "tool_result"]
    assert all("error" in r for r in results)  # crash became a polite error for the model
    assert models.calls[-1]["config"].tools is None  # last round: no tools, must answer
    assert events[-1] == ChatEvent("text", text="done")


def test_chat_stream_falls_back_before_output_but_not_after(monkeypatch):
    monkeypatch.setattr("app.llm.gemini.time.sleep", lambda s: None)
    overloaded = errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
    p, models = provider([overloaded, [chunk(types.Part(text="hi"))]], fallbacks=["backup"])
    assert [e.text for e in p.chat_stream([ChatTurn("user", "q")], "S", [], lambda n, a: {})] == ["hi"]
    assert [c["model"] for c in models.calls] == ["main", "backup"] and p.last_model == "backup"

    p, _ = provider([[chunk(types.Part(text="partial")), overloaded]], fallbacks=["backup"])
    with pytest.raises(LLMError) as e:
        list(p.chat_stream([ChatTurn("user", "q")], "S", [], lambda n, a: {}))
    assert "cut off" in str(e.value)

    quota = errors.ClientError(429, {"error": {"code": 429, "message": "You exceeded your current quota", "status": "RESOURCE_EXHAUSTED"}})
    p, _ = provider([quota])
    with pytest.raises(LLMError) as e:
        list(p.chat_stream([ChatTurn("user", "q")], "S", [], lambda n, a: {}))
    assert "quota" in str(e.value)


# ---- SSE endpoint ------------------------------------------------------------------------------------------------

class FakeChat:
    """Calls one real tool through the executor, then answers using its result."""

    name = "fake"
    last_model = "fake-model"

    def __init__(self):
        self.histories = []
        self.fail: Exception | None = None

    def chat_stream(self, history, system, tool_specs, execute, max_rounds=4):
        self.histories.append([(t.role, t.text) for t in history])
        if self.fail:
            raise self.fail
        args = {"kind": "sale"}
        yield ChatEvent("tool_call", name="find_invoices", args=args)
        result = execute("find_invoices", args)
        yield ChatEvent("tool_result", name="find_invoices", args=args, result=result)
        yield ChatEvent("text", text=f"You have {result['matching_invoices']} sale")
        yield ChatEvent("text", text=" invoices.")


@pytest.fixture
def fake_chat(monkeypatch):
    p = FakeChat()
    monkeypatch.setattr("app.chat.service.get_provider", lambda: p)
    monkeypatch.setattr("app.api.routes.chat.get_provider", lambda: p)
    return p


def events_of(res) -> list[tuple[str, dict]]:
    out = []
    for block in res.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def ask(client, message, session_id=None):
    body = {"message": message} | ({"session_id": session_id} if session_id else {})
    res = client.post("/api/chat", json=body)
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("text/event-stream")
    return events_of(res)


def test_chat_endpoint_streams_and_saves(client, fake_chat):
    from tests.test_invoices import sale

    signup(client)
    client.post("/api/invoices", json=sale())
    ev = ask(client, "How many sales do I have?")
    kinds = [k for k, _ in ev]
    assert kinds == ["session", "tool", "tool", "delta", "delta", "done"]
    session_id = ev[0][1]["id"]
    assert ev[0][1]["title"] == "How many sales do I have?"
    assert ev[1][1] == {"name": "find_invoices", "label": "Searching your invoices", "status": "running"}
    assert ev[2][1]["status"] == "done"
    assert "".join(d["text"] for k, d in ev if k == "delta") == "You have 1 sale invoices."

    # Follow-up in the same chat sends the earlier turns as history.
    ask(client, "And purchases?", session_id)
    assert fake_chat.histories[1] == [("user", "How many sales do I have?"), ("assistant", "You have 1 sale invoices."), ("user", "And purchases?")]

    sessions = client.get("/api/chat/sessions").json()
    assert [s["id"] for s in sessions] == [session_id]
    detail = client.get(f"/api/chat/sessions/{session_id}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "tool", "assistant", "user", "tool", "assistant"]
    assert detail["messages"][1]["tool_name"] == "find_invoices"

    assert client.delete(f"/api/chat/sessions/{session_id}").status_code == 204
    assert client.get("/api/chat/sessions").json() == []


def test_chat_sessions_are_private(client, fake_chat):
    signup(client, email="a@example.com")
    session_id = ask(client, "hello")[0][1]["id"]
    client.cookies.clear()
    signup(client, email="b@example.com")
    assert client.get(f"/api/chat/sessions/{session_id}").status_code == 404
    assert client.post("/api/chat", json={"message": "hi", "session_id": session_id}).status_code == 404
    assert client.delete(f"/api/chat/sessions/{session_id}").status_code == 404
    assert client.get("/api/chat/sessions").json() == []


def test_chat_validation_rate_limit_and_errors(client, fake_chat):
    signup(client)
    assert client.post("/api/chat", json={"message": "  "}).status_code == 422
    assert client.post("/api/chat", json={"message": "x" * 2001}).status_code == 422

    fake_chat.fail = LLMError("The Gemini API key has used up its quota for now.")
    ev = ask(client, "profit?")
    assert [k for k, _ in ev] == ["session", "error"] and "quota" in ev[1][1]["message"]
    detail = client.get(f"/api/chat/sessions/{ev[0][1]['id']}").json()
    assert [m["role"] for m in detail["messages"]] == ["user"]  # question kept, no fake answer

    fake_chat.fail = None
    for _ in range(19):
        client.post("/api/chat", json={"message": "q"})
    res = client.post("/api/chat", json={"message": "one too many"})
    assert res.status_code == 429


def test_chat_without_ai(client, monkeypatch):
    monkeypatch.setattr("app.chat.service.get_provider", lambda: None)
    monkeypatch.setattr("app.api.routes.chat.get_provider", lambda: None)
    signup(client)
    assert client.get("/api/chat/status").json() == {"ai_enabled": False}
    ev = ask(client, "hi")
    assert ev[-1][0] == "error" and "isn't set up" in ev[-1][1]["message"]
