package autocontrol;

import arc.util.serialization.Jval;
import mindustry.core.Version;

final class Protocol {
    static final int maxBytes = 8192;
    private final boolean realtime;
    private int lastRequest, episode, start, requested, beforeDelivered, beforeSpent;
    private String result;
    private Jval active;
    Scenario scenario;

    Protocol(boolean realtime) {
        this.realtime = realtime;
    }

    /** Returns null when a step has been accepted and needs engine updates. */
    Jval accept(Jval request) {
        if (!request.isObject()) return error(request, "expected-object");
        try {
            int id = request.getInt("request_id", 0);
            if (request.getInt("version", 0) != 1) return error(request, "unsupported-version");
            if (id <= lastRequest) return error(request, "duplicate-or-out-of-order-request");
            lastRequest = id;
            switch (request.getString("op", "")) {
                case "describe":
                    return response(request)
                        .put("game", Version.build + "." + Version.revision)
                        .put("mode", realtime ? "realtime" : "fixed")
                        .put("observation_schema", "tiny-v2")
                        .put("action_schema", "tile-squad-v2")
                        .put("window", Scenario.window)
                        .put("goal", Scenario.goal)
                        .put("minimum_window", Scenario.minimumWindow);
                case "reset":
                    String name = request.getString("scenario", "");
                    if (!Scenario.supports(name)) {
                        return error(request, "unknown-scenario");
                    }
                    int seed = request.getInt("seed", 0);
                    scenario = new Scenario(name, seed);
                    scenario.load();
                    episode++;
                    return response(request).put("observation", scenario.snapshot());
                case "close":
                    return response(request).put("closed", true);
                case "step":
                    if (scenario == null || request.getInt("episode", -1) != episode) {
                        return error(request, "stale-episode");
                    }
                    if (scenario.finished()) return error(request, "finished-episode");
                    int ticks = request.getInt("ticks", 0);
                    if (ticks < 1 || ticks > 360) return error(request, "ticks-out-of-range");
                    result = scenario.submit(request.get("action"));
                    start = scenario.tick;
                    requested = ticks;
                    beforeDelivered = scenario.delivered();
                    beforeSpent = scenario.copper() + scenario.lead();
                    active = request;
                    return null;
                default:
                    return error(request, "unknown-operation");
            }
        } catch (IllegalArgumentException | ClassCastException exception) {
            return error(request, "invalid-fields");
        }
    }

    Jval updated() {
        if (active == null || (!scenario.finished() && scenario.tick - start < requested)) return null;
        int actual = scenario.tick - start;
        int spent = beforeSpent - scenario.copper() - scenario.lead();
        double reward = (scenario.delivered() - beforeDelivered) * 0.2
            + (scenario.success ? 5 : scenario.failed ? -5 : 0) - actual / 3600.0 - spent * 0.005
            - (result.equals("ACCEPTED") || result.equals("WAIT") ? 0 : 0.1);
        Jval frame = response(active)
            .put("start_tick", start)
            .put("end_tick", scenario.tick)
            .put("actual_ticks", actual)
            .put("action_result", result)
            .put("terminated", scenario.success || scenario.failed)
            .put("truncated", scenario.truncated)
            .put("reward", reward)
            .put("observation", scenario.snapshot());
        active = null;
        return frame;
    }

    private Jval response(Jval request) {
        return Jval.newObject()
            .put("version", 1)
            .put("request_id", request.isObject() ? request.get("request_id") : Jval.NULL)
            .put("episode", episode);
    }

    Jval error(Jval request, String message) {
        return response(request).put("error", message);
    }
}
