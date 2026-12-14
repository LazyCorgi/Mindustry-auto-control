package autocontrol;

import arc.ApplicationListener;
import arc.Core;
import arc.backend.headless.HeadlessApplication;
import arc.mock.MockGraphics;
import arc.util.Time;
import arc.util.serialization.Jval;
import mindustry.Vars;
import mindustry.core.Logic;
import mindustry.core.NetServer;
import mindustry.core.Platform;
import mindustry.net.Net;
import mindustry.ui.Fonts;
import mindustry.core.UI;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;

import static mindustry.Vars.*;

public final class Worker implements ApplicationListener {
    private final PrintStream output;
    private final BufferedInputStream input = new BufferedInputStream(System.in);
    private final Protocol protocol = new Protocol(false);
    private final boolean campaignMode;
    private CampaignProtocol campaign;

    private Worker(PrintStream output, boolean campaignMode) {
        this.output = output;
        this.campaignMode = campaignMode;
    }

    public static void main(String[] args) {
        PrintStream frames = System.out;
        System.setOut(System.err);
        Vars.platform = new Platform() {};
        Vars.net = new Net(platform.getNet());
        new SteppingApplication(new Worker(frames, args.length > 0 && args[0].equals("--campaign")));
    }

    @Override
    public void init() {
        Core.settings.setDataDirectory(Core.files.local("config"));
        loadLocales = false;
        headless = true;
        Vars.loadSettings();
        Vars.init();
        if (campaignMode) {
            logicVars = new mindustry.logic.GlobalVars() {
                @Override public void update() {
                    var localPilot = Vars.player;
                    // The headless local pilot has no client audio state.
                    Vars.player = null;
                    try {
                        super.update();
                    } finally {
                        Vars.player = localPilot;
                    }
                }
            };
        }

        UI.loadColors();
        Fonts.loadContentIconsHeadless();
        content.createBaseContent();
        content.createModContent();
        content.init();
        bases.load();
        logic = new Logic();
        (netServer = new NetServer()).init();
        Core.graphics = new MockGraphics() {
            @Override public float getDeltaTime() { return 1f / 60f; }
        };
        Time.setDeltaProvider(() -> 1f);
        if (campaignMode) campaign = new CampaignProtocol(false);
    }

    @Override
    public void update() {
        try {
            String line = readFrame();
            if (line == null) {
                Core.app.exit();
                return;
            }
            Jval request;
            try {
                request = Jval.read(line);
            } catch (RuntimeException exception) {
                output.println(campaignMode ? campaign.error(Jval.NULL, "malformed-json") : protocol.error(Jval.NULL, "malformed-json"));
                return;
            }
            Jval response = campaignMode ? campaign.accept(request) : protocol.accept(request);
            while (response == null) {
                ((SteppingApplication) Core.app).drainPosts();
                if (campaignMode) campaign.campaign.beforeTick();
                asyncCore.begin();
                logic.update();
                asyncCore.end();
                if (campaignMode) {
                    campaign.campaign.afterTick(Time.delta);
                    response = campaign.updated(Time.delta);
                } else {
                    protocol.scenario.afterUpdate(Time.delta);
                    response = protocol.updated();
                }
            }
            output.println(response);
            if (response.getBool("closed", false)) Core.app.exit();
        } catch (IOException exception) {
            throw new IllegalStateException(exception);
        }
    }

    private String readFrame() throws IOException {
        ByteArrayOutputStream frame = new ByteArrayOutputStream();
        for (int next; (next = input.read()) != -1;) {
            if (next == '\n') return frame.toString(StandardCharsets.UTF_8);
            if (frame.size() >= Protocol.maxBytes) throw new IOException("Request frame exceeds limit");
            frame.write(next);
        }
        if (frame.size() != 0) throw new IOException("Unterminated request frame");
        return null;
    }

    private static final class SteppingApplication extends HeadlessApplication {
        SteppingApplication(Worker worker) {
            super(worker, 0f, error -> {
                error.printStackTrace();
                System.exit(1);
            });
        }

        void drainPosts() { runnables.run(); }
    }
}
