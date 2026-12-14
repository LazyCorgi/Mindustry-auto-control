"""Request client for native Serpulo campaign control."""

from .transport import GAME_VERSION


class CampaignClient:
    def __init__(self, worker, all_tech=False):
        self.worker = worker
        self.request_id = 0
        version = self.request("describe")
        if version["game"] != GAME_VERSION or version["schema"] != "serpulo-v1":
            raise RuntimeError("Incompatible Mindustry campaign worker")
        self.unlocked_tech = self.request("unlock_tech")["unlocked"] if all_tech else []

    def request(self, op, **fields):
        self.request_id += 1
        result = self.worker.exchange({
            "version": 1, "request_id": self.request_id, "op": op, **fields,
        })
        if result.get("request_id") != self.request_id or result.get("version") != 1:
            raise RuntimeError("Unexpected campaign response")
        if "error" in result:
            raise RuntimeError(f"{op}: {result['error']}")
        return result
