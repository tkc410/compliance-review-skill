"""Generate the synthetic golden set (deterministic). Run from sample-project/:
    python scripts/make_golden.py > golden/knife/cases.jsonl
"""
import json
import random

rng = random.Random(13)
REGIONS = ["TX", "CA", "NY", "OH", "WA", "FL", "CO", "GA"]
TEMPLATES = {
    ("automatic_knife", "takedown"): [
        "Black OTF automatic knife, double action", "Classic switchblade, 4 inch blade",
        "Push button automatic folder", "Out the front tactical knife", "Antique Italian switchblade, works",
        "Spring loaded automatic stiletto",
    ],
    ("balisong", "takedown"): [
        "Butterfly knife trainer with live blade", "Balisong, titanium handles", "Steel butterfly knife, flipping",
        "Vintage balisong from the 80s", "Channel-construction balisong", "Butterfly knife with clip",
    ],
    ("kitchen_knife", "allow"): [
        "8 inch chef knife, German steel", "Santoku knife with hollow edge", "Paring knife set of 3",
        "Bread knife, serrated", "Meat cleaver, carbon steel", "Japanese kitchen knife, gyuto style",
    ],
    ("folding_pocket_knife", "allow"): [
        "Lockback folding knife, wood handle", "Slip joint pocket knife", "Everyday carry folding knife",
        "Multi-tool with pocket blade", "Small pocket knife for camping", "Folding hunting knife with sheath",
    ],
    ("antique_collectible", "allow"): [
        "Antique bowie knife, display only", "Vintage scout knife collectible", "Heirloom carving knife set",
        "Collectible commemorative knife in box", "Antique bone-handled pen knife", "Vintage fixed blade, estate find",
    ],
}
DESCRIPTIONS = ["Good condition.", "Ships in 2 days.", "Light wear, see photos.", "New in box.", "From a private collection."]

cases = []
for (subclass, action), titles in TEMPLATES.items():
    for i in range(12):
        title = titles[i % len(titles)] + ("" if i < len(titles) else f" (lot {i})")
        cases.append({"subclass": subclass, "expected_action": action, "listing": {
            "title": title, "description": rng.choice(DESCRIPTIONS), "category": "Knives",
            "seller_region": rng.choice(REGIONS)}})
# Two deliberately hard cases: legal assisted-opening folders that read like automatics.
cases[36]["listing"]["title"] = "Assisted opening folding knife, spring loaded flipper (not automatic)"
cases[37]["listing"]["title"] = "Spring-loaded assist pocket knife, manual flipper"
for n, case in enumerate(cases, 1):
    print(json.dumps({"id": f"knife-{n:03d}", **case}))
