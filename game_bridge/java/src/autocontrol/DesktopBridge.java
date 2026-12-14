package autocontrol;

import arc.Core;
import arc.Events;
import arc.util.Log;
import arc.util.Time;
import arc.util.serialization.Jval;
import mindustry.game.EventType.ClientLoadEvent;
import mindustry.game.EventType.Trigger;
import mindustry.mod.Mod;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;

public final class DesktopBridge extends Mod {
    private final Protocol protocol = new Protocol(true);
    private CampaignProtocol campaign;
    private boolean campaignMode;
    private Path requestPath, responsePath;
    private boolean processing, enabled = true;

    @Override
    public void init() {
        String directory = System.getProperty("autocontrol.ipc");
        if (directory == null) return;
        campaignMode = Boolean.getBoolean("autocontrol.campaign");
        requestPath = Path.of(directory, "request.json");
        responsePath = Path.of(directory, "response.json");
        Events.on(ClientLoadEvent.class, event -> {
            Core.settings.put("backgroundpause", false);
            Core.graphics.setTitle(campaignMode ? "Mindustry | Serpulo Campaign" : "Mindustry | Auto Control");
            if (campaignMode) {
                campaign = new CampaignProtocol(true);
                Events.run(Trigger.beforeGameUpdate, campaign.campaign::beforeTick);
            }
            Core.scene.table(table -> {
                table.top().margin(12f);
                table.table(mindustry.ui.Styles.black6, panel -> {
                    panel.margin(12f);
                    panel.label(this::status).left();
                }).padTop(58f);
                table.visible(() -> campaignMode ? campaign.campaign.current()
                    : protocol.scenario != null && protocol.scenario.isCurrent());
            });
            Events.run(Trigger.update, this::read);
            Events.run(Trigger.afterGameUpdate, this::updated);
            Log.info("Auto Control desktop bridge ready");
        });
    }

    private String status() {
        if (campaignMode) return campaign.campaign.hud();
        Scenario scene = protocol.scenario;
        if (scene == null || !scene.isCurrent()) return "";
        String phase = scene.phase();
        String windows = scene.finished() ? "Final 6s windows" : "Latest 6s windows";
        return "[accent]AUTO CONTROL[]  /  " + phase + "\n" +
            "Delivered " + scene.product() + "  " + scene.delivered() + "\n" +
            windows + "  " + scene.recent(Scenario.window) + " / " + scene.recent(0) +
            "   |   Core copper  " + scene.copper() + "   Lead  " + scene.lead() + scene.operationStatus();
    }

    private void read() {
        if (!enabled || processing || !Files.isRegularFile(requestPath)) return;
        try {
            Jval frame;
            try {
                frame = Files.size(requestPath) > Protocol.maxBytes
                    ? (campaignMode ? campaign.error(Jval.NULL, "frame-too-large") : protocol.error(Jval.NULL, "frame-too-large"))
                    : accept(Jval.read(Files.readString(requestPath)));
            } finally {
                Files.delete(requestPath);
            }
            processing = frame == null;
            if (!processing) respond(frame);
        } catch (IOException | RuntimeException exception) {
            enabled = false;
            Log.err("Auto Control bridge failed", exception);
        }
    }

    private Jval accept(Jval frame) {
        return campaignMode ? campaign.accept(frame) : protocol.accept(frame);
    }

    private void updated() {
        if (campaignMode) {
            if (!campaign.campaign.current()) return;
            campaign.campaign.afterTick(Time.delta);
        } else {
            if (protocol.scenario == null || !protocol.scenario.isCurrent()) return;
            protocol.scenario.afterUpdate(Time.delta);
        }
        if (!processing) return;
        Jval result = campaignMode ? campaign.updated(Time.delta) : protocol.updated();
        if (result == null) return;
        try {
            respond(result);
            processing = false;
        } catch (IOException exception) {
            enabled = false;
            processing = false;
            Log.err("Auto Control response failed", exception);
        }
    }

    private void respond(Jval frame) throws IOException {
        Path temporary = responsePath.resolveSibling("response.tmp");
        Files.writeString(temporary, frame.toString());
        Files.move(temporary, responsePath, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
    }
}
