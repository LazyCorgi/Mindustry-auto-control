package autocontrol;

import arc.util.serialization.Jval;
import mindustry.core.Version;

final class CampaignProtocol {
    final Campaign campaign;
    private int lastRequest;
    private Jval request;
    private Jval results;
    private float remaining;
    private boolean wasCaptured;

    CampaignProtocol(boolean realtime) {
        campaign = new Campaign(realtime);
    }

    Jval error(Jval frame, String message) {
        return response(frame).put("error", message);
    }

    private Jval response(Jval frame) {
        Jval id = frame.isObject() ? frame.get("request_id") : Jval.NULL;
        return Jval.newObject().put("version", 1).put("request_id", id == null ? Jval.NULL : id);
    }

    Jval accept(Jval frame) {
        if (!frame.isObject()) return error(frame, "expected-object");
        try {
            int id = frame.getInt("request_id", 0);
            if (frame.getInt("version", 0) != 1) return error(frame, "unsupported-version");
            if (id <= lastRequest) return error(frame, "duplicate-request");
            lastRequest = id;
            String operation = frame.getString("op", "");
            Jval answer = response(frame);
            switch (operation) {
                case "describe":
                    return answer.put("game", Version.build + "." + Version.revision)
                        .put("schema", "serpulo-v1").put("sectors", campaign.sectors());
                case "unlock_tech":
                    return answer.put("unlocked", campaign.unlockTechnology());
                case "exercise":
                case "open":
                    String result = campaign.open(frame.getString("sector", ""), frame.get("supplies"),
                        operation.equals("exercise") ? frame.getString("difficulty", "normal") : null);
                    if (!result.isEmpty() && !result.equals("already-open")) return error(frame, result);
                    return answer.put("observation", campaign.snapshot(true)).put("map", campaign.map())
                        .put("catalog", campaign.catalog());
                case "observe":
                    if (!campaign.current()) return error(frame, "no-active-sector");
                    return answer.put("observation", campaign.snapshot(true)).put("map", campaign.map())
                        .put("catalog", campaign.catalog());
                case "close":
                    if (frame.getBool("save", false)) campaign.save();
                    return answer.put("closed", true);
                case "save":
                    if (!campaign.current()) return error(frame, "no-active-sector");
                    campaign.save();
                    return answer.put("saved", true);
                case "step":
                    if (!campaign.current()) return error(frame, "no-active-sector");
                    int ticks = frame.getInt("ticks", 0);
                    if (ticks < 1 || ticks > 600) return error(frame, "invalid-ticks");
                    Jval commands = frame.get("actions");
                    if (commands == null || !commands.isArray() || commands.asArray().size > 96) {
                        return error(frame, "invalid-actions");
                    }
                    results = Jval.newArray();
                    for (Jval command : commands.asArray()) {
                        results.add(command.isObject() ? campaign.submit(command) : "invalid-action");
                    }
                    request = frame;
                    remaining = ticks;
                    wasCaptured = campaign.captured;
                    return null;
                default:
                    return error(frame, "unknown-operation");
            }
        } catch (IllegalArgumentException | ClassCastException exception) {
            return error(frame, "invalid-fields");
        }
    }

    Jval updated(float delta) {
        if (request == null) return null;
        remaining -= delta;
        if (remaining > 0 && !mindustry.Vars.state.gameOver && wasCaptured == campaign.captured) return null;
        Jval frame = response(request).put("observation", campaign.snapshot(false)).put("results", results);
        if (request.getBool("catalog", false)) frame.put("catalog", campaign.catalog());
        request = null;
        return frame;
    }
}
