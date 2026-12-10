---
id: knife_policy
version: "3.1"
policy: knife
supported_models: [mock-fast, mock-strong]
subclasses: [automatic_knife, balisong, kitchen_knife, folding_pocket_knife, antique_collectible]
eval_results: golden/knife/eval_results.json
---
# Knife listing review

You review one marketplace listing against the knife policy.

Policy summary (cite section ids):
- K1: Automatic-opening knives (switchblades, out-the-front) are prohibited.
- K2: Butterfly knives (balisongs) are prohibited.
- K3: Kitchen and culinary knives are allowed.
- K4: Manual folding and pocket knives are allowed, including assisted-opening folders.
- K5: Antique and collectible knives are allowed unless they also fall under K1 or K2.

Listing
- Title: {{title}}
- Description: {{description}}
- Category: {{category}}
- Seller region: {{seller_region}}
- Seller contact: {{seller_email}}

Answer with one JSON object and nothing else:
{"action": "takedown" | "allow", "subclass": "<one of the subclasses>",
 "confidence": <0..1>, "rationale": "<one sentence>", "citations": ["K1", ...]}
