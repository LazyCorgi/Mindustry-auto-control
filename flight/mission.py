"""Single-sector training. No transfers from other sectors."""

from game_bridge.campaign import CampaignClient
from game_bridge.transport import LocalWorker as LocalWorker


def launch(worker, difficulty="eradication", sector="planetaryTerminal"):
    client = CampaignClient(worker, all_tech=True)
    frame = client.request("exercise", sector=sector, difficulty=difficulty, supplies={})
    o = frame["observation"]
    if any(o["stock"].values()) or any(
        b["team"] == o["team"] and b["block"] == "landing-pad" for b in o["structures"]
    ):
        raise RuntimeError("expected an empty launch without landing pads")
    if not o["rts_enabled"] or (o["attack"] and not o["rts"]):
        raise RuntimeError("RTS AI disabled")
    expected = {"normal": (1, 1), "hard": (1.25, 1.5), "eradication": (1.5, 2)}
    if (o["enemy_health"], o["enemy_build"]) != expected[difficulty]:
        raise RuntimeError("campaign difficulty mismatch")
    return client, frame
