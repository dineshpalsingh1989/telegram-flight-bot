from common import *
from unittest import mock
sg = dict(S, gemini_key="k")
AUD = mock.MagicMock(); AUD.__enter__.return_value.read.return_value = b"OggS"
def run(label, msgs, s, gem=None, voice=False, cid=[1000]):
    cid[0] += 1; c = cid[0]
    app.homes[str(c)] = "KUL"
    calls.clear(); sent.clear()
    with patches(gem=gem), mock.patch.object(app.urllib.request, "urlopen", return_value=AUD):
        for m in msgs:
            msg = {"chat": {"id": c}, "from": {"first_name": "A"}}
            msg.update(m if isinstance(m, dict) else {"text": m})
            app.handle("t", msg, s)
    serp = {k[5:]: v for k, v in calls.items() if k.startswith("serp")}
    print(f"{label:<55} SerpApi={sum(serp.values())} {serp or ''} Gemini={calls['gemini']} TG sends={calls['tg:sendMessage']} chatActions={calls['tg:sendChatAction']}")
q = "kl to perth 15 jan 2099 one way"
run("normal search, nearby_days OFF", [q], S)
run("normal search, nearby_days ON (default)", [q], dict(S, nearby_days=True))
run("normal search with Gemini key, ON", [q], dict(sg, nearby_days=True))
run("3-step chat 'perth' / '15 jan 2099' / 'one way' (ON)", ["perth", "15 jan 2099", "one way"], dict(S, nearby_days=True))
run("cheapest days 'cheapest day to perth in march'", ["cheapest day to perth in march"], dict(sg, nearby_days=True))
run("promo 'promo to bangkok' (Gemini key)", ["promo to bangkok"], sg, gem=gem_client(app.Promos(items=[app.Promo(index=0, line="x")])))
run("promo 'any deals?' (no dest)", ["any deals?"], sg, gem=gem_client(app.Promos()))
run("unreadable message 'zzqq blorp' (Gemini reply)", ["zzqq blorp"], sg, gem=gem_client(app.TripAI(reply="hi")))
run("foreign script '我想去珀斯' (nothing learned)", ["我想去珀斯 15 jan 2099 one way"], dict(sg, nearby_days=True), gem=gem_client(app.TripAI(destination="PER")))
run("same foreign msg sent 3x (nothing learned)", ["我想去珀斯 15 jan 2099 one way"] * 3, dict(sg, nearby_days=True), gem=gem_client(app.TripAI(destination="PER")))
vc = mock.MagicMock()
def vgen(**kw):
    calls["gemini"] += 1
    return mock.Mock(parsed=None, text="kl to perth 15 jan 2099 one way") if isinstance(kw["contents"], list) else mock.Mock(parsed=app.TripAI(), text=None)
vc.models.generate_content.side_effect = vgen
run("voice note (clear trip)", [{"voice": {"file_id": "f", "duration": 5}}], dict(sg, nearby_days=True), gem=vc)
# Gemini 503: auto mode tries each model once
busy = mock.MagicMock(); busy.models.generate_content.side_effect = lambda **kw: (calls.update(["gemini"]), (_ for _ in ()).throw(app.genai_errors.ServerError(503, {"error": {"message": "busy"}})))[1]
run("unreadable msg while Gemini busy (503)", ["zzqq blorp"], sg, gem=busy)
print("voice reply was:", [kw.get("text", "")[:120] for _, m, kw in sent if m == "sendMessage"])
