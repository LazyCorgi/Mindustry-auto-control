from game_bridge.campaign import CampaignClient
from game_bridge.transport import LocalWorker as LocalWorker

CARGO = dict.fromkeys(
    "copper lead silicon graphite titanium thorium plastanium surge-alloy metaglass phase-fabric blast-compound pyratite coal".split(),
    6000,
)


def launch(worker, difficulty="eradication", sector="planetaryTerminal", refine=False, expand=False):
    client = CampaignClient(worker, all_tech=True)
    supplies = dict(CARGO)
    if refine:
        supplies["sand"] = 6500
    if expand:
        supplies["titanium"] = 6500
    frame = client.request(
        "exercise",
        sector=sector,
        difficulty=difficulty,
        supplies=supplies,
    )
    o = frame["observation"]
    if not o["attack"] or not o["rts"]:
        raise ValueError("RTS attack map required")
    expected = {"normal": (1, 1), "hard": (1.25, 1.5), "eradication": (1.5, 2)}
    if (o["enemy_health"], o["enemy_build"]) != expected[difficulty]:
        raise RuntimeError("campaign difficulty mismatch")
    return client, frame
