"""Answers for design_things.py --fixed, as a good AI would give them. In "case" the first plan has mistakes on purpose:
the room is cut before the shell is there, and the socket opening misses the wall."""
def part(name, does, shape, size, at, **more): return {"name": name, "does": does, "shape": shape, "size": size.split("; "), "at": at.split("; "), **more}
def value(name, size, what=""): return {"name": name, "size": size, "what": what}
def size(name, what, number, page, unit="mm"): return {"name": name, "what": what, "number": number, "unit": unit, "page": page}
def brief(name, wishes, holds="", measures=(), search=""): return {"object": "yes", "name": name, "holds": holds, "wishes": list(wishes), "measures": list(measures), "search": search, "ask": ""}
SHELL = part("shell", "add", "box", "out_w; out_h; back + phone_t + gap + lip", "0; 0; 0", round="corner + wall", soft="1.2", colour="#1d4ed8", material="rubber")
ROOM = part("room for the phone", "cut", "box", "phone_w + 2*gap; phone_h + 2*gap; phone_t + gap", "0; 0; back", round="corner")
FIXED = {
    "case": [
        brief("Maple Phone 8 Pro back cover", ["opening for the camera", "opening for the charging socket", "openings for the buttons"], "Maple Phone 8 Pro", ["height", "width", "thickness", "size of the camera bump"], "Maple Phone 8 Pro dimensions mm"),
        {"sizes": [size("phone_h", "height of the phone", "149.7", 1), size("phone_w", "width of the phone", "71.9", 1), size("phone_t", "thickness of the phone", "8.7", 1), size("cam_w", "width of the camera bump", "64.5", 2), size("cam_h", "height of the camera bump", "34.2", 2),
                   size("cam_top", "distance of the camera bump from the top", "4.5", 2), size("corner", "radius of the corners", "13.5", 2), size("phone_h2", "made up", "151.2", 1)], "kinds": []},
        {"values": [value("gap", "0.3", "air on each side"), value("wall", "1.8", "thickness of the walls"), value("back", "1.6", "thickness of the back"), value("lip", "1", "height of the edge over the screen"), value("phone_h", "160", "overwritten"),
                    value("out_w", "phone_w + 2*gap + 2*wall", "outer width"), value("out_h", "phone_h + 2*gap + 2*wall", "outer height")],
         "parts": [ROOM, SHELL,
                   part("opening for the screen", "cut", "box", "phone_w - 2; phone_h - 2; 10", "0; 0; back + phone_t", round="corner - 1"),
                   part("camera opening", "cut", "box", "cam_w + 2; cam_h + 2; back + 4", "0; phone_h/2 - cam_top - cam_h/2; -2", round="9", wish=1),
                   part("socket opening", "cut", "box", "13; 12; 6.5", "0; 0; back + 1", faces="front", round="3.2", wish=2),
                   part("button openings", "cut", "box", "10; 24; 5", "-out_w/2; 28; back + 2", faces="left", round="2", copies="2", step=["out_w", "0", "0"], wish=3),
                   part("phone", "holds", "box", "phone_w; phone_h; phone_t", "0; 0; back + 0.1", round="corner", body="phone")]},
        {"why": "the room has to come after the shell, and the socket is in the lower wall", "values": [], "remove": ["room for the phone"], "parts": [{**ROOM, "name": "room", "before": "opening for the screen"}, {**part("socket opening", "cut", "box", "13; 12; 6.5", "0; -out_h/2; back + 1", faces="front", round="3.2", wish=2), "before": ""}]},
    ],
    "ask": [],
    "holder": [
        brief("Pen holder", ["4 compartments"]),
        {"values": [value("w", "80", "width"), value("h", "100", "height"), value("wall", "2", "thickness of the walls"), value("room", "(w - 3*wall)/2", "width of one compartment")],
         "parts": [part("block", "add", "box", "w; w; h", "0; 0; 0", round="6", colour="#16a34a"), part("compartments", "cut", "box", "room; room; h", "(room + wall)/2; (room + wall)/2; wall", round="4", copies="4", around="yes", wish=1)]},
        {"why": "the walls are 3 mm now", "values": [value("wall", "3")], "parts": [], "remove": []},
    ],
    "hook": [
        brief("Wall hook", ["two screw holes", "hook for a bag"]),
        {"values": [value("w", "40", "width"), value("t", "5", "thickness"), value("hole", "5", "width of the screw holes")],
         "parts": [part("plate", "add", "box", "w; t; 70", "0; 0; 0", faces="front", round="4", colour="#71717a"), part("arm", "add", "box", "w; 35; 6", "0; -17; 6", wish=2), part("tip", "add", "box", "w; 6; 18", "0; -31.5; 6", wish=2),
                   part("screw holes", "cut", "cylinder", "hole; 30; hole", "0; 0; 32", faces="front", copies="2", step=["0", "0", "25"], wish=1)]},
    ],
    "mug": [
        brief("Mug", ["handle", "name Maple on it"]),
        {"values": [value("d", "80", "width"), value("h", "90", "height"), value("wall", "3.5", "thickness of the wall")],
         "parts": [part("cup", "add", "cylinder", "d; d; h", "0; 0; 0", soft="1.5", colour="#f8fafc"), part("handle", "add", "ring", "50; 9; 60", "d/2 + 8; 0; 15", faces="front", wish=1), part("inside", "cut", "cylinder", "d - 2*wall; d - 2*wall; h", "0; 0; wall + 1", soft="3"),
                   part("name", "add", "text", "45; 8; 16", "0; -d/2 + 2.6; 38", faces="front", words="Maple", body="letters", colour="#dc2626", wish=2)]},
    ],
    "stand": [
        brief("Phone stand", ["holds the phone upright, slanted"], "", []),
        {"values": [value("pw", "75", "width of the phone"), value("pt", "12", "thickness of the phone"), value("t", "5", "thickness of the plates")],
         "parts": [part("foot", "add", "box", "pw + 10; 90; t", "0; 0; 0", round="8", colour="#1d4ed8"), part("back", "add", "box", "pw + 10; t; 100", "0; 22; 1", turn=["-15", "0", "0"]), part("edge in front", "add", "box", "pw + 10; t; 16", "0; -13; 1", wish=1)]},
    ],
}
FIXED["ask"] = [{**brief("Phone case", ["opening for the camera"]), "ask": "Which phone is it for?"}, *FIXED["case"]]
