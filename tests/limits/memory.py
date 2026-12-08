import tracemalloc, json, copy
from common import *
# a realistic SerpApi google_flights option (2 legs, extensions, emissions, booking token) ~ size of real responses
legx = {"departure_airport": {"name": "Kuala Lumpur International Airport", "id": "KUL", "time": "2099-01-15 09:00"},
        "arrival_airport": {"name": "Singapore Changi Airport", "id": "SIN", "time": "2099-01-15 10:00"}, "duration": 60,
        "airplane": "Airbus A320", "airline": "Scoot", "airline_logo": "https://www.gstatic.com/flights/airline_logos/70px/TR.png",
        "travel_class": "Economy", "flight_number": "TR 451", "legroom": "29 in",
        "extensions": ["Below average legroom (29 in)", "In-seat USB outlet", "Carbon emissions estimate: 52 kg"]}
opt = {"flights": [legx, copy.deepcopy(legx)], "layovers": [{"duration": 90, "name": "Singapore Changi Airport", "id": "SIN"}],
       "total_duration": 400, "carbon_emissions": {"this_flight": 200000, "typical_for_this_route": 210000, "difference_percent": -5},
       "price": 489, "type": "One way", "airline_logo": "https://www.gstatic.com/flights/airline_logos/70px/multi.png",
       "extensions": ["Checked baggage for a fee"], "departure_token": "W" * 400}
print("one option JSON bytes:", len(json.dumps(opt)))
tracemalloc.start()
for c in range(2000):
    app.last[c] = {sid: ([copy.deepcopy(opt) for _ in range(8)], "https://g.test/" + "x" * 300, None) for sid in range(5)}
    app.trips[c] = {"origin": "KUL", "dest": "PER", "out": "2099-01-15", "done": True}
cur, _ = tracemalloc.get_traced_memory()
print(f"last+trips for 2000 chats: {cur/1e6:.0f} MB -> ~{cur/2000/1e3:.0f} KB per chat, never freed; 10k chats ~{cur*5/1e9:.1f} GB")
