package autocontrol;

import arc.Core;
import arc.Events;
import arc.assets.AssetManager;
import arc.files.Fi;
import arc.math.geom.Vec2;
import arc.util.Time;
import arc.util.serialization.Jval;
import mindustry.content.Blocks;
import mindustry.content.Planets;
import mindustry.content.SectorPresets;
import mindustry.content.TechTree;
import mindustry.content.TechTree.TechNode;
import mindustry.core.GameState.State;
import mindustry.ctype.ContentType;
import mindustry.entities.units.BuildPlan;
import mindustry.entities.Units;
import mindustry.game.EventType.*;
import mindustry.game.Saves;
import mindustry.game.Team;
import mindustry.gen.*;
import mindustry.io.SaveIO;
import mindustry.type.*;
import mindustry.world.*;
import mindustry.world.blocks.ConstructBlock.ConstructBuild;
import mindustry.world.blocks.defense.turrets.Turret.TurretBuild;
import mindustry.world.blocks.defense.turrets.ItemTurret;
import mindustry.world.blocks.defense.turrets.ItemTurret.ItemTurretBuild;
import mindustry.world.blocks.production.Drill;
import mindustry.world.blocks.production.Drill.DrillBuild;
import mindustry.world.blocks.production.GenericCrafter;
import mindustry.world.blocks.production.GenericCrafter.GenericCrafterBuild;
import mindustry.world.blocks.power.PowerGraph;
import mindustry.world.blocks.power.PowerGenerator;
import mindustry.world.blocks.storage.CoreBlock;
import mindustry.world.blocks.storage.CoreBlock.CoreBuild;

import java.util.ArrayDeque;
import java.util.HashSet;
import java.util.Set;

import static mindustry.Vars.*;

final class Campaign {
    private record Order(String kind, Tile tile, Tile source, Block block, Item ammo, int rotation, int total) {}
    private final Saves saves;
    private final Vec2 course = new Vec2();
    private final ArrayDeque<Order> queue = new ArrayDeque<>();
    private final Set<Integer> pendingTiles = new HashSet<>();
    private final Set<Integer> pendingCargo = new HashSet<>();
    private final boolean realtime;
    private Player pilot;
    private Sector sector;
    private Order active;
    private BuildPlan buildingPlan;
    private float started, elapsed;
    private int built, skipped;
    private int serviceCopper, readyGuns, itemGuns, stressedGrids;
    private float nextServiceCheck, shownCopperRate;
    private String lastResult = "";
    boolean captured, training;
    private final Jval casualties = Jval.newArray(), destroyed = Jval.newArray();

    Campaign(boolean realtime) {
        this.realtime = realtime;
        if (Core.assets == null) Core.assets = new AssetManager();
        saves = headless ? new Saves() : control.saves;
        if (headless) saves.load();
        Events.on(UnitDestroyEvent.class, e -> {
            Unit u = e.unit;
            if (training && u.team == state.rules.defaultTeam)
                casualties.add(Jval.newObject().put("id", u.id).put("x", u.x / tilesize)
                    .put("y", u.y / tilesize).put("tick", (int)state.tick));
        });
        Events.on(BlockDestroyEvent.class, e -> {
            if (training && e.tile.team() == state.rules.waveTeam)
                destroyed.add(point(e.tile).put("block", e.tile.block().name));
        });
        Events.on(SectorCaptureEvent.class, event -> {
            if (event.sector == sector) captured = true;
        });
    }

    private Fi file(Sector target) {
        return saves.getSectorFile(target);
    }

    void save() {
        if (!current() || state.gameOver) return;
        if (realtime) {
            saves.saveSector(sector);
        } else {
            Fi path = file(sector);
            SaveIO.save(path);
            if (sector.save == null) sector.save = saves.new SaveSlot(path);
            sector.save.meta = SaveIO.getMeta(path);
            Core.settings.put("last-sector-save", path.nameWithoutExtension());
            Core.settings.manualSave();
        }
    }

    private SectorPreset preset(String name) {
        return content.sectors().find(p -> p.planet == Planets.serpulo && p.name.equals(name));
    }

    String open(String name, Jval supplies) {
        return open(name, supplies, null);
    }

    String open(String name, Jval supplies, String difficulty) {
        boolean exercise = difficulty != null;
        if (exercise && sector != null)
            return headless ? "fresh-headless-worker-required" : "fresh-desktop-required";
        SectorPreset preset = preset(name);
        if (preset == null) return "unknown-serpulo-sector";
        Sector target = preset.sector;
        if (sector == target && current()) return "already-open";
        Sector origin = current() && captured && !state.gameOver ? sector : null;
        boolean existing = file(target).exists();
        if (exercise) {
            if (existing || !target.allowLaunchLoadout()) return "requires-fresh-launch";
            var rules = target.planet.campaignRules;
            rules.difficulty = mindustry.game.Difficulty.valueOf(difficulty);
            rules.rtsAI = true;
        }
        CoreBlock launchCore = (CoreBlock)(exercise ? Blocks.coreNucleus : target.planet.defaultCore);
        if (!exercise && !existing && !eligible(preset)) return "sector-locked";
        if (!exercise && !existing && target != SectorPresets.groundZero.sector && origin == null) return "captured-origin-required";

        CoreBuild source = origin == null ? null : state.rules.defaultTeam.core();
        var launch = new ItemSeq();
        if (target.allowLaunchLoadout() && !existing) {
            if (!exercise && source == null) return "launch-core-required";
            if (supplies != null && !supplies.isObject()) return "invalid-supplies";
            if (supplies != null) {
                for (var entry : supplies.asObject()) {
                    Item item = content.getByName(ContentType.item, entry.key);
                    if (item == null || !entry.value.isNumber()) return "invalid-supplies";
                    int amount = entry.value.asInt();
                    if (exercise && entry.value.asDouble() != 0) return "empty-launch-required";
                    if (amount < 0 || amount > target.planet.launchCapacityMultiplier *
                            launchCore.itemCapacity) return "launch-capacity";
                    launch.add(item, amount);
                }
            }
            if (!exercise) for (ItemStack cost : target.planet.defaultCore.requirements) launch.add(cost.item, cost.amount);
            if (!exercise && launch.toSeq().contains(req -> source.items.get(req.item) < req.amount)) return "launch-insufficient-stock";
        }

        if (source != null && !existing && target.allowLaunchLoadout()) {
            launch.each((item, count) -> source.items.remove(item, count));
            for (ItemStack cost : target.planet.defaultCore.requirements) launch.remove(cost.item, cost.amount);
        }
        if (current()) save();
        queue.clear();
        pendingTiles.clear();
        pendingCargo.clear();
        active = null;
        buildingPlan = null;
        elapsed = 0;
        built = skipped = 0;
        serviceCopper = readyGuns = itemGuns = stressedGrids = 0;
        nextServiceCheck = 0;
        shownCopperRate = 0;
        lastResult = "";

        logic.reset();
        if (headless) Time.setInternalTime(0);
        Long seed = Long.getLong("autocontrol.campaign.seed");
        if (seed != null) arc.math.Mathf.rand.setSeed(seed ^ target.id * 0x9E3779B97F4A7C15L);
        training = exercise;
        sector = target;
        if (existing) {
            SaveIO.load(file(target), world.makeSectorContext(target));
            state.rules.sector = target;
            state.set(State.playing);
        } else {
            universe.clearLoadoutInfo();
            universe.updateLoadout(launchCore);
            universe.updateLaunchResources(launch);
            preset.quietUnlock();
            world.loadSector(target);
            target.info.origin = origin == null ? target : origin;
            target.info.destination = target.info.origin;
            target.info.attempts++;
            Events.fire(new RulesLoadEvent(state.rules));
            logic.play();
            Events.fire(new SectorLaunchEvent(target));
            if (realtime && exercise) {
                // The desktop landing animation temporarily removes and restores the starter buildings.
                CoreBuild core = state.rules.defaultTeam.core();
                if (core != null) Core.camera.position.set(core);
            } else {
                Events.fire(Trigger.newGame);
            }
        }
        target.planet.setLastSector(target);
        captured = target.info.wasCaptured && !state.rules.waves && !state.rules.attackMode;
        pilot = headless ? Player.create() : player;
        if (headless) {
            player = pilot;
            pilot.name("Autopilot");
            pilot.team(state.rules.defaultTeam);
            pilot.add();
        }
        if (pilot.dead() && state.rules.defaultTeam.core() != null) {
            state.rules.defaultTeam.core().requestSpawn(pilot);
        }
        if (!existing) save();
        if (realtime) Core.graphics.setTitle("Mindustry | " + preset.localizedName);
        advanceResearch();
        return "";
    }

    private boolean eligible(SectorPreset preset) {
        return preset.alwaysUnlocked || preset.unlockedHost() || TechTree.all.contains(node ->
            node.content == preset && node.parent != null && node.parent.content.unlockedHost() &&
            !node.objectives.contains(objective -> !objective.complete()));
    }

    String hud() {
        if (!current()) return "";
        var core = state.rules.defaultTeam.core();
        String status = captured ? "CAPTURED" : state.gameOver ? "CORE LOST" :
            active == null ? "DEFENDING" : active.kind.toUpperCase();
        return "[accent]SERPULO AUTOPILOT[]  /  " + sector.preset.localizedName + "\n" +
            status + "   |   Wave  " + state.wave + "/" + state.rules.winWave +
            "   |   Next  " + Math.max(0, Math.round(state.wavetime / 60f)) + "s\n" +
            "Core  " + (core == null ? 0 : Math.round(core.health)) +
            "   |   Queued  " + (queue.size() + (active == null ? 0 : 1)) +
            "   |   Built  " + built + "\n" +
            "Copper/s  " + arc.util.Strings.fixed(shownCopperRate, 1) +
            "   |   Ammo ready  " + readyGuns + "/" + itemGuns + "   |   Low power grids  " + stressedGrids;
    }

    boolean current() { return sector != null && state.isCampaign() && state.getSector() == sector && state.isGame(); }

    private TechNode node(String name) {
        return TechTree.all.find(n -> (n.planet == null || n.planet == Planets.serpulo) && n.content.name.equals(name));
    }

    Jval unlockTechnology() {
        Jval unlocked = Jval.newArray();
        TechNode root = Planets.serpulo.techTree;
        for (TechNode n : TechTree.all) {
            if (n != root && n.rootNode != root) continue;
            var technology = n.content;
            if (!(technology instanceof Block || technology instanceof Item ||
                    technology instanceof Liquid || technology instanceof UnitType) || technology.unlockedHost()) continue;
            technology.quietUnlock();
            unlocked.add(technology.name);
        }
        Core.settings.manualSave();
        return unlocked;
    }

    private void advanceResearch() {
        boolean changed;
        do {
            changed = false;
            for (TechNode n : TechTree.all) {
                if ((n.planet == null || n.planet == Planets.serpulo) && !n.content.unlockedHost() &&
                        n.parent != null && n.parent.content.unlockedHost() && n.requirements.length == 0 &&
                        !n.objectives.contains(o -> !o.complete())) {
                    n.content.unlock();
                    Events.fire(new ResearchEvent(n.content));
                    changed = true;
                }
            }
        } while (changed);
    }

    private String research(String name) {
        advanceResearch();
        TechNode n = node(name);
        if (n == null) return "unknown-research";
        if (n.content.unlockedHost()) return "already-researched";
        if (n.parent == null || !n.parent.content.unlockedHost() ||
                n.objectives.contains(o -> !o.complete())) return "research-locked";
        CoreBuild core = state.rules.defaultTeam.core();
        if (core == null) return "core-lost";
        for (int i = 0; i < n.requirements.length; i++) {
            ItemStack req = n.requirements[i];
            if (core.items.get(req.item) < req.amount - n.finishedRequirements[i].amount) {
                return "research-insufficient-stock";
            }
        }
        for (int i = 0; i < n.requirements.length; i++) {
            ItemStack req = n.requirements[i];
            core.items.remove(req.item, Math.max(0, req.amount - n.finishedRequirements[i].amount));
            n.finishedRequirements[i].amount = req.amount;
        }
        n.content.unlock();
        n.save();
        Events.fire(new ResearchEvent(n.content));
        advanceResearch();
        return "researched";
    }

    String submit(Jval command) {
        String kind = command.getString("kind", "");
        if (!current() || state.gameOver) return "no-active-sector";
        if (kind.equals("WAIT")) return "wait";
        if (kind.equals("RESEARCH")) return research(command.getString("name", ""));
        if (kind.equals("CANCEL")) {
            queue.clear();
            pendingTiles.clear();
            pendingCargo.clear();
            active = null;
            buildingPlan = null;
            if (!pilot.dead()) {
                pilot.unit().clearBuilding();
                pilot.unit().mineTile(null);
            }
            return "cancelled";
        }
        if (queue.size() >= 96) return "queue-full";
        int x = command.getInt("x", -1), y = command.getInt("y", -1);
        Tile tile = world.tile(x, y);
        if (tile == null || !world.isInMapArea(x, y)) return "outside-area";
        if (training && kind.equals("LINK")) {
            Building from = tile.build;
            Building to = world.build(command.getInt("to_x", -1), command.getInt("to_y", -1));
            if (from == null || to == null || from == to || from.team != pilot.team() ||
                    to.team != pilot.team() || from.block != to.block) return "invalid-link";
            if (from.block instanceof mindustry.world.blocks.distribution.MassDriver driver) {
                if (!from.within(to, driver.range)) return "link-out-of-range";
            } else if (from.block instanceof mindustry.world.blocks.distribution.ItemBridge bridge) {
                if (!bridge.linkValid(from.tile, to.tile)) return "invalid-bridge";
            } else return "unsupported-link";
            from.configure(to.pos());
            return "linked";
        }
        if (kind.equals("CONFIG")) {
            Building b = tile.build;
            if (b == null || b.team != pilot.team()) return "invalid-building";
            String name = command.getString("value", "");
            if (b instanceof mindustry.world.blocks.units.UnitFactory.UnitFactoryBuild factory) {
                UnitType type = content.getByName(ContentType.unit, name);
                var plans = ((mindustry.world.blocks.units.UnitFactory)b.block).plans;
                if (type == null || !type.unlockedNowHost() || !plans.contains(plan -> plan.unit == type))
                    return "invalid-plan";
                factory.configure(type);
            } else if (b.block == Blocks.microProcessor && training) {
                if (name.length() > 2048) return "program-too-long";
                b.configure(mindustry.world.blocks.logic.LogicBlock.compress(name, new arc.struct.Seq<>()));
            } else if (b.block == Blocks.unloader) {
                Item item = content.getByName(ContentType.item, name);
                if (item == null) return "invalid-item";
                b.configure(item);
            } else return "unsupported-config";
            return "configured";
        }
        if (kind.equals("MOVE") || kind.equals("ATTACK")) {
            Jval ids = command.get("ids");
            if (ids == null || !ids.isArray() || ids.asArray().size > 100) return "invalid-squad";
            int[] squad = new int[ids.asArray().size];
            int i = 0;
            for (Jval id : ids.asArray()) squad[i++] = id.asInt();
            boolean attack = kind.equals("ATTACK");
            if (attack && (tile.build == null || tile.team() != state.rules.waveTeam)) return "invalid-target";
            Call.commandUnits(pilot, squad, attack ? tile.build : null, null,
                new Vec2(tile.worldx(), tile.worldy()), command.getBool("append", false), true);
            return "commanded";
        }
        switch (kind) {
            case "BREAK" -> {
                if (!training || tile.build == null || tile.team() != pilot.team() ||
                        tile.build instanceof CoreBuild || !Build.validBreak(pilot.team(), x, y))
                    return "invalid-break";
                tile = tile.build.tile;
                if (!pendingTiles.add(tile.pos())) return "already-queued";
                queue.add(new Order(kind, tile, null, tile.block(), null, 0, 0));
            }
            case "BUILD" -> {
                Block block = content.getByName(ContentType.block, command.getString("block", ""));
                int rotation = command.getInt("rotation", 0);
                if (block == null || !allowed(block) || rotation < 0 || rotation > 3) return "unsupported-block";
                if (!Build.validPlaceIgnoreUnits(block, state.rules.defaultTeam, x, y, rotation, true, true)) {
                    return "invalid-place";
                }
                if (!pendingTiles.add(tile.pos())) return "already-queued";
                Item filter = block == Blocks.unloader
                    ? content.getByName(ContentType.item, command.getString("filter", "")) : null;
                queue.add(new Order(kind, tile, null, block, filter, rotation, 0));
            }
            case "LOAD" -> {
                Item ammo = content.getByName(ContentType.item, command.getString("item", ""));
                if (ammo == null) return "invalid-ammo-target";
                Tile destination = tile;
                ItemTurret type = null;
                if (tile.build instanceof ItemTurretBuild turret && turret.team == state.rules.defaultTeam) {
                    destination = turret.tile;
                    type = (ItemTurret)turret.block;
                } else {
                    for (Order order : queue) {
                        if (order.tile == tile && order.block instanceof ItemTurret planned) {
                            type = planned;
                            break;
                        }
                    }
                }
                if (type == null || !type.ammoTypes.containsKey(ammo)) return "invalid-ammo-target";
                if (!pendingCargo.add(destination.pos())) return "already-queued";
                queue.add(new Order(kind, destination, null, null, ammo, 0, 0));
            }
            case "HAUL" -> {
                Item item = content.getByName(ContentType.item, command.getString("item", ""));
                Building destination = tile.build;
                Tile source = world.tile(command.getInt("from_x", -1), command.getInt("from_y", -1));
                if (item == null || destination == null || destination.team != state.rules.defaultTeam ||
                        source == null || source.build == null || source.build.team != destination.team ||
                        source.build.items == null || destination.items == null || source.build == destination) {
                    return "invalid-haul";
                }
                if (!pendingCargo.add(destination.pos())) return "already-queued";
                queue.add(new Order(kind, destination.tile, source.build.tile, null, item, 0, 0));
            }
            case "GATHER" -> {
                int count = command.getInt("count", 25);
                var core = state.rules.defaultTeam.core();
                if (count < 1 || count > 400 || core == null ||
                    ((CoreBlock)core.block).unitType.mineTier < (tile.drop() == null ? 99 : tile.drop().hardness) ||
                    tile.block() != Blocks.air) return "invalid-ore";
                queue.add(new Order(kind, tile, null, null, null, 0, core.items.get(tile.drop()) + count));
            }
            default -> { return "unknown-action"; }
        }
        return "queued";
    }

    private boolean allowed(Block block) {
        return !(training && block == Blocks.landingPad) && block.unlockedNowHost() && block.environmentBuildable() && block.isPlaceable() &&
            !block.privileged && !(block instanceof CoreBlock);
    }

    private void finish(String result, boolean successful) {
        lastResult = result;
        if (active.kind.equals("LOAD") || active.kind.equals("HAUL")) pendingCargo.remove(active.tile.pos());
        if (active.kind.equals("BREAK")) pendingTiles.remove(active.tile.pos());
        if (active.kind.equals("BUILD")) {
            pendingTiles.remove(active.tile.pos());
            if (successful) built++;
            else skipped++;
        }
        if (!pilot.dead()) {
            pilot.unit().mineTile(null);
            pilot.unit().clearBuilding();
        }
        buildingPlan = null;
        active = null;
    }

    void beforeTick() {
        if (!current() || state.gameOver || pilot.dead()) return;
        Unit unit = pilot.unit();
        CoreBuild core = state.rules.defaultTeam.core();
        if (core == null) return;
        if (active == null) {
            active = queue.poll();
            started = elapsed;
        }
        if (active == null) {
            defend(unit, core);
            return;
        }
        pilot.shooting(false);
        unit.controlWeapons(false);
        Tile tile = active.tile;
        if (active.kind.equals("LOAD") || active.kind.equals("HAUL")) {
            supply(unit, core, tile);
        } else if (active.kind.equals("BREAK")) {
            if (tile.block() == Blocks.air) finish("cleared", true);
            else if (elapsed - started > 3600 || tile.team() != unit.team || tile.build instanceof CoreBuild)
                finish("break-failed", false);
            else if (!unit.within(tile.worldx(), tile.worldy(), unit.type.buildRange - 16f))
                move(unit, tile.worldx(), tile.worldy());
            else if (unit.plans().isEmpty()) unit.addBuild(new BuildPlan(tile.x, tile.y));
        } else if (active.kind.equals("GATHER")) {
            Item item = tile.drop();
            if (elapsed - started > 9000 || item == null || !unit.validMine(tile, false)) {
                finish("ore-changed", false);
            } else if (core.items.get(item) >= active.total) {
                finish("gathered-" + item.name, true);
            } else if (unit.stack().amount >= unit.type.itemCapacity || (unit.hasItem() && unit.item() != item)) {
                unit.mineTile(null);
                if (unit.within(core, 28f)) {
                    int accepted = core.acceptStack(unit.item(), unit.stack().amount, unit);
                    if (accepted > 0) Call.transferItemTo(unit, unit.item(), accepted, unit.x, unit.y, core);
                    else finish("core-full", false);
                } else move(unit, core.x, core.y);
            } else if (unit.within(tile.worldx(), tile.worldy(), unit.type.mineRange - 4f)) {
                unit.mineTile(tile);
            } else move(unit, tile.worldx(), tile.worldy());
        } else {
            Block block = active.block;
            if (tile.block() == block && tile.build != null && tile.team() == unit.team &&
                    (!block.rotate || tile.build.rotation == active.rotation)) {
                finish("built-" + block.name, true);
            } else if (elapsed - started > (training ? 12000 : 800)) {
                finish("build-timeout-" + block.name, false);
            } else {
                float range = unit.type.buildRange;
                if (!unit.within(tile.worldx(), tile.worldy(), range - 16f)) {
                    move(unit, tile.worldx(), tile.worldy());
                    return;
                }
                if (buildingPlan == null || unit.plans().isEmpty()) {
                    if (!(tile.build instanceof ConstructBuild) &&
                            !Build.validPlaceIgnoreUnits(block, unit.team, tile.x, tile.y, active.rotation, true, true)) {
                        finish("placement-changed", false);
                        return;
                    }
                    for (ItemStack req : block.requirements) {
                        if (core.items.get(req.item) < Math.round(req.amount * state.rules.buildCostMultiplier)) {
                            if (buildingPlan == null) finish("insufficient-" + req.item.name, false);
                            return;
                        }
                    }
                    buildingPlan = new BuildPlan(tile.x, tile.y, active.rotation, block, active.ammo);
                    unit.addBuild(buildingPlan);
                }
            }
        }
    }

    private void supply(Unit unit, CoreBuild core, Tile tile) {
        Item ammo = active.ammo;
        Building target = tile.build, source = active.source == null ? core : active.source.build;
        if (target == null || source == null || target.team != unit.team || source.team != unit.team ||
                source.items == null || target.items == null || elapsed - started > 2600) {
            finish("supply-target-unavailable", false);
            return;
        }
        int wanted = target.acceptStack(ammo, unit.type.itemCapacity, unit);
        if (wanted <= 0) {
            finish("destination-stocked", true);
        } else if (unit.hasItem() && unit.item() == ammo) {
            if (unit.within(target, itemTransferRange - 8f)) {
                Call.transferInventory(pilot, target);
                finish("cargo-delivered-" + ammo.name, true);
            } else move(unit, target.x, target.y);
        } else if (unit.hasItem()) {
            if (unit.within(core, itemTransferRange - 8f)) Call.transferInventory(pilot, core);
            else move(unit, core.x, core.y);
        } else if (!unit.within(source, itemTransferRange - 8f)) {
            move(unit, source.x, source.y);
        } else if (source.items.get(ammo) <= 0) {
            finish("no-supply-stock", false);
        } else {
            Call.requestItem(pilot, source, ammo, wanted);
        }
    }

    private void defend(Unit unit, CoreBuild core) {
        Unit hostile = Units.closestEnemy(unit.team, core.x, core.y, 31f * tilesize, enemy -> enemy.type.isEnemy);
        if (hostile == null) {
            pilot.shooting(false);
            unit.controlWeapons(false);
            return;
        }
        float range = unit.range();
        boolean fire = unit.within(hostile, range);
        Vec2 aim = mindustry.entities.Predict.intercept(unit, hostile, 2.5f);
        pilot.mouseX(aim.x);
        pilot.mouseY(aim.y);
        pilot.shooting(fire);
        unit.aim(aim);
        unit.lookAt(aim);
        unit.controlWeapons(true, fire);
        if (!unit.within(core, 14f * tilesize)) {
            move(unit, core.x, core.y);
        } else if (!fire) {
            move(unit, hostile.x, hostile.y);
        } else if (unit.within(hostile, 0.52f * range)) {
            move(unit, unit.x + unit.x - hostile.x, unit.y + unit.y - hostile.y);
        }
    }

    private void move(Unit unit, float x, float y) {
        course.set(x, y).sub(unit).limit(unit.speed());
        unit.moveAt(course);
    }

    void afterTick(float delta) {
        if (!current()) return;
        elapsed += delta;
        if (realtime && elapsed >= nextServiceCheck) {
            int copper = state.stats.coreItemCount.get(mindustry.content.Items.copper);
            shownCopperRate = nextServiceCheck == 0 ? 0 : Math.max(0, copper - serviceCopper) / 8f;
            serviceCopper = copper;
            nextServiceCheck = elapsed + 480;
            itemGuns = readyGuns = 0;
            Set<PowerGraph> stressed = new HashSet<>();
            for (Building b : state.rules.defaultTeam.data().buildings) {
                if (b instanceof ItemTurretBuild gun) {
                    itemGuns++;
                    if (gun.totalAmmo > 0) readyGuns++;
                }
                if (b.power != null && b.block.consPower != null && !b.block.consPower.buffered &&
                        b.power.graph.getLastPowerNeeded() > 0.05f && b.power.status < 0.85f) {
                    stressed.add(b.power.graph);
                }
            }
            stressedGrids = stressed.size();
        }
    }

    Jval map() {
        Jval surface = Jval.newArray(), terrain = Jval.newArray(), ore = Jval.newArray(), metadata = Jval.newObject();
        for (Item item : content.items()) {
            metadata.put(Character.toString((char)('A' + item.id)), item.name);
        }
        for (int y = 0; y < world.height(); y++) {
            StringBuilder land = new StringBuilder(), row = new StringBuilder(), deposits = new StringBuilder();
            for (int x = 0; x < world.width(); x++) {
                Tile tile = world.tile(x, y);
                row.append(!world.isInMapArea(x, y) || world.getDarkness(x, y) >= 3 ? 'X'
                    : tile.block().isStatic() ? '#' : tile.floor().isLiquid ? '~' : '.');
                // Shallow water can carry belts and drills even though it is liquid.
                land.append(tile.floor().placeableOn && !tile.floor().isDeep() ? '.' : '#');
                deposits.append(tile.drop() == null ? '.' : (char)('A' + tile.drop().id));
            }
            surface.add(land.toString());
            terrain.add(row.toString());
            ore.add(deposits.toString());
        }
        Jval spawns = Jval.newArray();
        for (Tile tile : spawner.getSpawns()) spawns.add(point(tile));
        Jval approaches = Jval.newArray();
        CoreBuild core = state.rules.defaultTeam.core();
        if (core != null && !net.client()) {
            var ground = pathfinder.getField(state.rules.waveTeam, mindustry.ai.Pathfinder.costGround,
                mindustry.ai.Pathfinder.fieldCore);
            spawner.eachGroundSpawn((x, y) -> {
                Tile pos = world.tile(x, y);
                for (int i = 0; i < world.width() + world.height() && pos != null; i++) {
                    if (pos.within(core, 15f * tilesize)) {
                        approaches.add(point(pos));
                        break;
                    }
                    Tile next = pathfinder.getTargetTile(pos, ground);
                    if (next == pos) break;
                    pos = next;
                }
            });
        }
        return Jval.newObject().put("ground", surface).put("terrain", terrain).put("ore", ore).put("ore_types", metadata)
            .put("spawns", spawns).put("approaches", approaches);
    }

    private Jval point(Tile tile) { return Jval.newObject().put("x", tile.x).put("y", tile.y); }

    Jval sectors() {
        Jval available = Jval.newArray();
        for (SectorPreset p : content.sectors()) {
            if (p.planet == Planets.serpulo) {
                available.add(Jval.newObject().put("name", p.name).put("id", p.sector.id)
                    .put("eligible", eligible(p)).put("captured", p.sector.info.wasCaptured)
                    .put("saved", file(p.sector).exists()).put("attack", p.captureWave == 0));
            }
        }
        return available;
    }

    Jval snapshot(boolean detailed) {
        CoreBuild core = state.rules.defaultTeam.core();
        Jval stock = Jval.newObject(), received = Jval.newObject(), structures = Jval.newArray(), hostiles = Jval.newArray();
        Jval squad = Jval.newArray();
        for (Unit u : Groups.unit) {
            if (u.team == state.rules.defaultTeam && u.isCommandable())
                squad.add(Jval.newObject().put("id",u.id).put("type",u.type.name)
                    .put("x",u.x / tilesize).put("y",u.y / tilesize).put("hp",u.health).put("cargo",u.stack.amount));
        }
        Set<PowerGraph> graphs = new HashSet<>();
        if (core != null) for (Item item : content.items()) {
            stock.put(item.name, core.items.get(item));
            if (state.stats.coreItemCount.get(item) > 0) received.put(item.name, state.stats.coreItemCount.get(item));
        }
        for (Team team : Team.all) {
            if (team != state.rules.defaultTeam && team != state.rules.waveTeam && (!detailed || team != Team.derelict)) continue;
            for (Building building : team.data().buildings) {
                if (!detailed && training && team == state.rules.waveTeam && !(building instanceof CoreBuild)) continue;
                Jval entry = point(building.tile).put("block", building.block.name).put("size", building.block.size)
                    .put("rotation", building.rotation).put("health", building.health).put("team", building.team.id)
                    .put("max_health", building.maxHealth);
                if (building.block == Blocks.unloader || building.block instanceof mindustry.world.blocks.units.UnitFactory ||
                        building.block == Blocks.additiveReconstructor || building.block == Blocks.multiplicativeReconstructor ||
                        building.block == Blocks.overdriveDome || building.block == Blocks.rtgGenerator ||
                        building.block == Blocks.exponentialReconstructor || building.block == Blocks.cryofluidMixer ||
                        building.block == Blocks.siliconCrucible) {
                    Jval items = Jval.newObject();
                    if (building.items != null) building.items.each((item, n) -> items.put(item.name,n));
                    if (building.liquids != null) entry.put("cryo",building.liquids.get(mindustry.content.Liquids.cryofluid));
                    if (building instanceof mindustry.world.blocks.units.Reconstructor.ReconstructorBuild recon)
                        entry.put("progress", recon.progress());
                    entry.put("inventory",items).put("config",String.valueOf(building.config()))
                        .put("efficiency",building.efficiency);
                }
                if (training && team == state.rules.defaultTeam &&
                        (building.block == Blocks.massDriver || building.block == Blocks.phaseConveyor)) {
                    entry.put("buffered", building.items.total());
                }
                if (building instanceof TurretBuild t) {
                    entry.put("ammo", t.totalAmmo).put("shots", t.totalShots);
                    if (t instanceof ItemTurretBuild) entry.put("ammo_capacity", ((ItemTurret)t.block).maxAmmo);
                }
                if (building.power != null) {
                    entry.put("power", building.power.status).put("graph", building.power.graph.getID());
                    if (team == state.rules.defaultTeam) graphs.add(building.power.graph);
                }
                if (building.block == Blocks.graphitePress || building.block == Blocks.combustionGenerator ||
                    building.block == Blocks.kiln || building.block == Blocks.siliconSmelter) {
                    Jval inventory = Jval.newObject();
                    building.items.each((item, amount) -> inventory.put(item.name, amount));
                    entry.put("items", inventory).put("efficiency", building.efficiency);
                    if (building.block instanceof mindustry.world.blocks.power.ConsumeGenerator generator) {
                        entry.put("fuel_per_second", 60f / generator.itemDuration);
                    }
                }
                if (building instanceof DrillBuild d && d.dominantItem != null) {
                    entry.put("ore", d.dominantItem.name).put("ore_tiles", d.dominantItems)
                        .put("drill_rate", 60f * d.lastDrillSpeed)
                        .put("drill_capacity", 60f * d.dominantItems / ((Drill)d.block).getDrillTime(d.dominantItem))
                        .put("buffered", d.items.total())
                        .put("output_blocked", d.enabled && d.items.total() >= d.block.itemCapacity);
                } else if (building instanceof GenericCrafterBuild crafter &&
                        ((GenericCrafter)crafter.block).outputItems != null) {
                    Jval outputs = Jval.newArray();
                    boolean blocked = false;
                    for (ItemStack output : ((GenericCrafter)crafter.block).outputItems) {
                        outputs.add(output.item.name);
                        blocked |= crafter.items.get(output.item) + crafter.scaleOutput(output.amount)
                            > crafter.block.itemCapacity;
                    }
                    entry.put("outputs", outputs).put("output_blocked", crafter.enabled && blocked);
                }
                structures.add(entry);
            }
        }
        for (Unit unit : Groups.unit) {
            if (unit.team == state.rules.waveTeam && !unit.dead) {
                hostiles.add(Jval.newObject().put("x", unit.x / tilesize).put("y", unit.y / tilesize)
                    .put("type", unit.type.name).put("health", unit.health).put("flying", unit.isFlying()));
            }
        }
        Jval networks = Jval.newArray();
        graphs.stream().sorted(java.util.Comparator.comparingInt(PowerGraph::getID)).forEach(graph -> {
            float supplied = 0f, capacity = 0f, forecast = 0f, minimum = 1f;
            for (Building producer : graph.producers) {
                if (producer.enabled) {
                    supplied += producer.getPowerProduction();
                    if (producer.block instanceof PowerGenerator generator) capacity += generator.powerProduction;
                }
            }
            for (Building consumer : graph.consumers) {
                if (!consumer.enabled || consumer.block.consPower == null || consumer.block.consPower.buffered) continue;
                float usage = consumer.block.consPower.usage;
                // Conditional weapons draw according to the threats they can engage.
                forecast += usage * (consumer instanceof TurretBuild ? 0.6f : 1f);
                minimum = Math.min(minimum, consumer.power.status);
            }
            networks.add(Jval.newObject().put("id", graph.getID())
                .put("generation", supplied).put("capacity", capacity).put("forecast", forecast)
                .put("needed", graph.getPowerNeeded() / Math.max(Time.delta, 0.001f))
                .put("stored", graph.getBatteryStored()).put("storage", graph.getTotalBatteryCapacity())
                .put("minimum", minimum).put("consumers", graph.consumers.size).put("producers", graph.producers.size));
        });
        Jval flags = Jval.newArray();
        for (String flag : state.rules.objectiveFlags) flags.add(flag);
        Jval area = Jval.newArray();
        area.add(state.rules.limitMapArea);
        area.add(state.rules.limitX);
        area.add(state.rules.limitY);
        area.add(state.rules.limitWidth);
        area.add(state.rules.limitHeight);
        var enemyRules = state.rules.teams.get(state.rules.waveTeam);
        return Jval.newObject().put("rts_enabled", sector.planet.campaignRules.rtsAI).put("rts", enemyRules.rtsAi)
            .put("enemy_health", enemyRules.unitHealthMultiplier)
            .put("enemy_build", enemyRules.unitBuildSpeedMultiplier)
            .put("exclusion", state.rules.enemyCoreBuildRadius / tilesize)
            .put("casualties", casualties).put("destroyed", destroyed).put("units", squad).put("flags", flags).put("area", area)
            .put("objectives", mindustry.io.JsonIO.write(state.rules.objectives))
            .put("name", sector.preset.name).put("id", sector.id).put("tick", Math.round(state.tick))
            .put("wave", state.wave).put("win_wave", state.rules.winWave).put("wave_timer", Math.round(state.wavetime))
            .put("spawn_radius", state.rules.dropZoneRadius / tilesize).put("team", state.rules.defaultTeam.id)
            .put("waves", state.rules.waves).put("wave_timer_enabled", state.rules.waveTimer).put("captured", captured).put("lost", state.gameOver).put("attack", state.rules.attackMode)
            .put("stock", stock).put("received", received).put("networks", networks).put("structures", structures).put("enemies", hostiles)
            .put("core", core == null ? Jval.NULL : point(core.tile).put("health", core.health).put("size", core.block.size))
            .put("pilot", pilot.dead() ? Jval.NULL : Jval.newObject().put("x", pilot.x / tilesize).put("y", pilot.y / tilesize))
            .put("queue", queue.size() + (active == null ? 0 : 1)).put("built", built).put("skipped", skipped)
            .put("activity", active == null ? "idle" : active.kind.toLowerCase()).put("last", lastResult);
    }

    Jval catalog() {
        Jval blocks = Jval.newObject(), research = Jval.newObject();
        for (Block block : content.blocks()) {
            if (block.isPlaceable() && !block.privileged && block.environmentBuildable()) {
                Jval cost = Jval.newObject();
                for (ItemStack s : block.requirements) cost.put(s.item.name, Math.round(s.amount * state.rules.buildCostMultiplier));
                blocks.put(block.name, Jval.newObject().put("unlocked", block.unlockedHost())
                    .put("size", block.size).put("cost", cost)
                    .put("power_usage", block.consPower == null || block.consPower.buffered ? 0f : block.consPower.usage));
            }
        }
        for (TechNode n : TechTree.all) if (n.planet == null || n.planet == Planets.serpulo) {
            Jval cost = Jval.newObject();
            for (int i = 0; i < n.requirements.length; i++) {
                cost.put(n.requirements[i].item.name, n.requirements[i].amount - n.finishedRequirements[i].amount);
            }
            research.put(n.content.name, Jval.newObject().put("unlocked", n.content.unlockedHost())
                .put("parent", n.parent == null ? "" : n.parent.content.name)
                .put("available", n.parent != null && n.parent.content.unlockedHost() &&
                    !n.objectives.contains(o -> !o.complete())).put("cost", cost));
        }
        Jval core = Jval.newObject();
        for (ItemStack stack : Planets.serpulo.defaultCore.requirements) core.put(stack.item.name, stack.amount);
        return Jval.newObject().put("blocks", blocks).put("research", research).put("launch_core_cost", core);
    }
}
