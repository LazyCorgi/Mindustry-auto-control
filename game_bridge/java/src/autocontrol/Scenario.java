package autocontrol;

import arc.Core;
import arc.math.Mathf;
import arc.math.geom.Vec2;
import arc.struct.StringMap;
import arc.util.Time;
import arc.util.serialization.Jval;
import mindustry.content.Blocks;
import mindustry.content.Items;
import mindustry.content.Planets;
import mindustry.content.UnitTypes;
import mindustry.entities.units.BuildPlan;
import mindustry.entities.units.UnitController;
import mindustry.game.Rules;
import mindustry.gen.Building;
import mindustry.gen.Unit;
import mindustry.maps.Map;
import mindustry.type.Item;
import mindustry.type.ItemStack;
import mindustry.world.Block;
import mindustry.world.Build;
import mindustry.world.Tile;
import mindustry.world.blocks.ConstructBlock.ConstructBuild;
import mindustry.world.blocks.sandbox.ItemSource.ItemSourceBuild;
import mindustry.world.blocks.power.PowerNode;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Random;

import static mindustry.Vars.*;

final class Scenario {
    static final int width = 21, height = 16;
    static final int window = 360, goal = 10, minimumWindow = 3;
    private static final String[] names = {"TransportTiny", "ProductionTiny", "SiliconTiny", "RepairTiny", "DefenseTiny", "TacticsTiny", "JointTiny"};
    private final String name;
    private final boolean production, repair;
    private final Block factory;
    private final DefenseExercise defense;
    private final TacticalExercise tactics;
    private final boolean tacticsOnly;
    private final int targetTotal, targetWindow;
    private int faultTick = -1, baselineAtFault, recoveryTick = -1, rebuildTick = -1;
    private int faultX, faultY, faultRotation;
    private final int sandY;
    private final int seed, sourceY, sinkX, sinkY;
    private final int minX = 3, minY, maxX, maxY;
    private final int deadline;
    private final Item target;
    private final int[] deliveries = new int[2 * window + 1];
    private Map map;
    private Building sink, teamCore;
    private Unit builder;
    private BuildPlan pending;
    private int planStarted, copperStart, leadStart;
    private float elapsed;
    int tick;
    boolean success, failed, truncated;
    String construction = "IDLE";
    String lastReason = "";

    Scenario(String name, int seed) {
        this.name = name;
        tacticsOnly = name.equals("TacticsTiny");
        boolean joint = name.equals("JointTiny");
        tactics = tacticsOnly || joint ? new TacticalExercise(seed, joint) : null;
        production = !tacticsOnly && !name.equals("TransportTiny");
        repair = name.equals("RepairTiny");
        defense = joint || name.equals("DefenseTiny") ? new DefenseExercise(seed) : null;
        boolean silicon = repair || name.equals("SiliconTiny");
        factory = silicon ? Blocks.siliconSmelter : production ? Blocks.graphitePress : null;
        targetTotal = silicon ? 18 : goal;
        targetWindow = silicon ? 6 : minimumWindow;
        this.seed = seed;
        Random random = new Random(seed * 0x9E3779B97F4A7C15L);
        int firstY = (production ? 5 : 6) + random.nextInt(production ? 4 : 3);
        sourceY = silicon ? 4 + firstY % 2 : firstY;
        sandY = silicon ? 8 + random.nextInt(2) : -1;
        sinkX = production ? 14 : 6 + random.nextInt(3);
        sinkY = production ? 5 + random.nextInt(5) : sourceY + random.nextInt(3) - 1;
        minY = production ? 3 : sourceY - 1;
        maxX = sinkX - 1;
        maxY = production ? 10 : sourceY + 2;
        deadline = repair ? 4800 : production ? 3600 : 1500;
        target = silicon ? Items.silicon : production ? Items.graphite : Items.copper;
    }

    void load() {
        logic.reset();
        if (headless && (defense != null || tactics != null)) {
            Time.setInternalTime(0);
            Mathf.rand.setSeed(seed);
        }
        state.rules = new Rules();
        state.rules.planet = Planets.serpulo;
        state.rules.env = Planets.serpulo.defaultEnv;
        state.rules.waves = false;
        state.rules.canGameOver = false;
        state.rules.unitCap = 10;
        copperStart = tacticsOnly ? 0 : defense != null ? 132 : target == Items.silicon ? 72 : production ? 120 : 18;
        leadStart = target == Items.silicon ? 28 : production ? 35 : 0;
        state.rules.loadout = ItemStack.list(Items.copper, copperStart, Items.lead, leadStart);
        StringMap tags = new StringMap();
        tags.put("name", "Auto Control / " + name());
        state.map = map = new Map(tags);
        world.loadGenerator(width, height, tiles -> {
            for (int y = 0; y < height; y++) {
                for (int x = 0; x < width; x++) {
                    tiles.set(x, y, new Tile(x, y, Blocks.sand, Blocks.air, Blocks.air));
                }
            }
            if (production) {
                Random rocks = new Random(((long) seed << 32) ^ 613);
                int wall = 6 + rocks.nextInt(4);
                int gap = minY + 1 + rocks.nextInt(maxY - minY - 1);
                for (int y = minY; y <= maxY; y++) {
                    if (y != gap && y != gap + 1 && (!name.equals("JointTiny") || y < 10)) {
                        tiles.getn(wall, y).setBlock(Blocks.sandWall);
                    }
                }
                // Sparse boulders on either side leave the upper and lower rows open.
                for (int i = 0; i < 3; i++) {
                    int x = 5 + rocks.nextInt(7);
                    int y = 5 + rocks.nextInt(4);
                    if (Math.abs(x - wall) > 1) tiles.getn(x, y).setBlock(Blocks.sandWall);
                }
            } else if (!tacticsOnly && (seed & 1) != 0) {
                tiles.getn(4 + Math.floorMod(seed, sinkX - 5), sourceY).setBlock(Blocks.sandWall);
            }
            tiles.getn(17, 13).setBlock(Blocks.coreShard, state.rules.defaultTeam);
            if (tacticsOnly) return;
            addSource(2, sourceY, production ? Items.coal : Items.copper);
            if (defense != null) addSource(DefenseExercise.sourceX, DefenseExercise.laneY, Items.graphite);
            if (sandY >= 0) {
                addSource(2, sandY, Items.sand);
                tiles.getn(4, 11).setBlock(Blocks.powerSource, state.rules.defaultTeam);
                tiles.getn(11, 11).setBlock(Blocks.powerSource, state.rules.defaultTeam);
            }
            tiles.getn(sinkX, sinkY).setBlock(Blocks.container, state.rules.defaultTeam);
            sink = tiles.getn(sinkX, sinkY).build;
        });
        logic.play();
        teamCore = state.rules.defaultTeam.core();
        if (tactics != null) tactics.spawn();
        builder = UnitTypes.mega.spawn(state.rules.defaultTeam, 8 * tilesize, 12 * tilesize);
        // Dedicated builder stays in range of every allowed footprint.
        builder.controller(new UnitController() {
            private Unit unit;
            @Override public void unit(Unit value) { unit = value; }
            @Override public Unit unit() { return unit; }
        });
        if (!headless) {
            Core.app.post(() -> {
                if (!isCurrent()) return;
                control.input.panCamera(new Vec2(8.5f * tilesize, 7.5f * tilesize));
                renderer.setScale(Math.min(Core.graphics.getWidth() / (23f * tilesize),
                    Core.graphics.getHeight() / (17f * tilesize)));
            });
        }
    }

    private void addSource(int x, int y, Item item) {
        Tile tile = world.tile(x, y);
        tile.setBlock(Blocks.itemSource, state.rules.defaultTeam);
        ((ItemSourceBuild) tile.build).outputItem = item;
    }

    static boolean supports(String name) { return Arrays.asList(names).contains(name); }
    String name() { return name; }
    String product() { return tacticsOnly ? "none" : target.name; }
    String phase() {
        if (success) return "TARGET REACHED";
        if (failed) return tactics != null && tactics.squadLost() ? "SQUAD LOST" : "BREACH";
        if (truncated) return "TIME LIMIT";
        if (faultTick >= 0) return rebuildTick < 0 ? "REPAIRING" : "VERIFYING RECOVERY";
        return tacticsOnly ? "SQUAD DEFENSE" : construction;
    }
    String operationStatus() {
        String detail = defense == null ? "" : "\n" + defense.status();
        if (tactics != null) detail += (defense == null ? "\n" : "   |   ") + tactics.status();
        return detail;
    }
    int delivered() { return sink == null ? 0 : sink.items.get(target); }
    Building core() { return teamCore; }
    int copper() { return core().items.get(Items.copper); }
    int lead() { return core().items.get(Items.lead); }
    boolean finished() { return success || failed || truncated; }
    boolean isCurrent() { return state.isGame() && state.map == map; }

    int recent(int offset) {
        int end = Math.max(0, tick - offset);
        int start = Math.max(0, end - window);
        return deliveries[end % deliveries.length] - deliveries[start % deliveries.length];
    }

    void afterUpdate(float delta) {
        if (finished()) return;
        elapsed += delta;
        int advanced = Math.min(deadline, (int) (elapsed + 0.0001f));
        while (tick < advanced) deliveries[++tick % deliveries.length] = delivered();

        if (pending != null) {
            Tile tile = world.tile(pending.x, pending.y);
            if (pending.breaking ? tile.block() == Blocks.air :
                    tile.block() == pending.block && tile.build != null &&
                    (!pending.block.rotate || tile.build.rotation == pending.rotation)) {
                construction = "SUCCEEDED";
                pending = null;
            } else if (builder.plans().isEmpty() || tick - planStarted > 600) {
                clearPlan();
                construction = "FAILED";
                lastReason = "construction-interrupted";
                pending = null;
            }
        }
        if (faultTick >= 0 && rebuildTick < 0) {
            Tile tile = world.tile(faultX, faultY);
            if (tile.block() == Blocks.conveyor && tile.build.rotation == faultRotation) rebuildTick = tick;
        }
        boolean sustained = recent(0) >= targetWindow && recent(window) >= targetWindow;
        if (tactics != null) tactics.update();
        boolean tacticalLoss = tactics != null && (tactics.breached || tactics.squadLost());
        boolean tacticalWin = tactics == null || tactics.cleared();
        if (tacticsOnly) {
            success = !tacticalLoss && tacticalWin;
            failed = tacticalLoss;
        } else if (defense != null) {
            boolean producing = sustained && delivered() >= targetTotal;
            defense.update(tick, teamCore, producing);
            failed = defense.breached || tacticalLoss;
            success = !failed && producing && defense.secured() && tacticalWin;
        } else if (!repair) {
            success = sustained && delivered() >= targetTotal;
        } else if (faultTick < 0 && sustained && delivered() >= targetTotal) {
            triggerFault();
        } else if (rebuildTick >= 0 && tick - rebuildTick >= 2 * window && sustained &&
                delivered() - baselineAtFault >= targetTotal) {
            recoveryTick = tick;
            success = true;
        }
        truncated = !success && !failed && tick >= deadline;
    }

    private void triggerFault() {
        var activeBelts = new ArrayList<Building>();
        for (int y = minY; y <= maxY; y++) {
            for (int x = minX; x <= maxX; x++) {
                Tile tile = world.tile(x, y);
                if (tile.block() == Blocks.conveyor && tile.build.items.total() > 0) {
                    activeBelts.add(tile.build);
                }
            }
        }
        if (activeBelts.isEmpty()) return;
        faultTick = tick;
        baselineAtFault = delivered();
        Building lost = activeBelts.get(new Random(seed ^ 51371L).nextInt(activeBelts.size()));
        faultX = lost.tileX();
        faultY = lost.tileY();
        faultRotation = lost.rotation;
        lost.kill();
    }

    private void clearPlan() {
        Tile tile = world.tile(pending.x, pending.y);
        builder.clearBuilding();
        // Clear aborted scaffolding; the engine's already spent materials stay spent.
        if (!pending.breaking && tile.build instanceof ConstructBuild && tile.team() == builder.team) tile.remove();
    }

    private boolean workArea(int x, int y) {
        return x >= minX && x <= maxX && y >= minY && y <= maxY || defense != null && defense.lane(x, y);
    }

    private boolean removable(int x, int y) {
        if (!workArea(x, y)) return false;
        Tile tile = world.tile(x, y);
        return tile.build != null && tile.build.tile == tile && tile.team() == builder.team &&
            (tile.block() == Blocks.conveyor || tile.block() == factory ||
                defense != null && tile.block() == Blocks.duo) && Build.validBreak(builder.team, x, y);
    }

    private boolean canCancel() {
        return pending != null && (!pending.breaking ||
            !(world.tile(pending.x, pending.y).build instanceof ConstructBuild));
    }

    String submit(Jval action) {
        if (action == null || !action.isObject()) return "INVALID_ACTION";
        String kind = action.getString("kind", "");
        if (kind.equals("WAIT")) return "WAIT";
        if (kind.equals("MOVE") || kind.equals("ATTACK") || kind.equals("HOLD") || kind.equals("RETREAT")) {
            return tactics == null ? "INVALID_ACTION" : tactics.submit(action, kind);
        }
        if (tacticsOnly) return "INVALID_ACTION";
        if (kind.equals("CANCEL_PLAN")) {
            if (pending == null) return "NO_PLAN";
            if (!canCancel()) {
                return "REMOVAL_ALREADY_STARTED";
            }
            clearPlan();
            pending = null;
            construction = "CANCELLED";
            return "ACCEPTED";
        }
        if (!kind.equals("PLACE") && !kind.equals("REMOVE")) return "INVALID_ACTION";
        if (pending != null) return "BUSY";
        int x = action.getInt("x", -1), y = action.getInt("y", -1);
        if (kind.equals("REMOVE")) {
            if (!removable(x, y)) return "INVALID_REMOVAL";
            return enqueue(new BuildPlan(x, y));
        }
        String blockName = action.getString("block", "");
        Block block = switch (blockName) {
            case "conveyor" -> Blocks.conveyor;
            case "duo" -> defense == null ? null : Blocks.duo;
            case "graphite-press", "silicon-smelter" ->
                factory != null && factory.name.equals(blockName) ? factory : null;
            default -> null;
        };
        int rotation = action.getInt("rotation", -1);
        if (block == null || rotation < 0 || rotation > 3 || (!block.rotate && rotation != 0)) {
            return "INVALID_BLOCK_OR_ROTATION";
        }
        if (!affordable(block)) return "INSUFFICIENT_RESOURCES";
        if (!placeable(block, x, y, rotation)) return "INVALID_PLACEMENT";
        return enqueue(new BuildPlan(x, y, rotation, block));
    }

    private String enqueue(BuildPlan plan) {
        pending = plan;
        planStarted = tick;
        construction = "IN_PROGRESS";
        lastReason = "";
        builder.addBuild(pending);
        return "ACCEPTED";
    }

    private boolean affordable(Block block) {
        return Arrays.stream(block.requirements).allMatch(item -> core().items.has(item.item, item.amount));
    }

    private boolean placeable(Block block, int x, int y, int rotation) {
        if (defense != null && defense.lane(x, y)) {
            if (block != Blocks.conveyor && (block != Blocks.duo || !defense.turretCell(x, y))) return false;
        } else if (block == Blocks.duo || x < minX || y < minY || x > maxX - block.size + 1 ||
                y > maxY - block.size + 1) {
            return false;
        }
        for (int dy = 0; dy < block.size; dy++) {
            for (int dx = 0; dx < block.size; dx++) {
                if (world.tile(x + dx, y + dy).block() != Blocks.air) return false;
            }
        }
        if (!Build.validPlace(block, builder.team, x, y, rotation)) return false;
        if (block != Blocks.siliconSmelter) return true;
        boolean[] powered = {false};
        PowerNode.getNodeLinks(world.tile(x, y), block, builder.team, other -> powered[0] = true);
        return powered[0];
    }

    private char symbol(Tile tile) {
        if (tile.block() == Blocks.air) return '.';
        if (tile.block() == Blocks.coreShard) return 'C';
        if (tile.block() == Blocks.itemSource) return 'S';
        if (sink != null && tile.build == sink) return 'D';
        if (tile.block() == factory) return 'P';
        if (tile.block() == Blocks.powerSource) return 'E';
        if (tile.block() == Blocks.duo) return 'T';
        if (tile.block() == Blocks.conveyor) return ">^<v".charAt(tile.build.rotation);
        if (tile.build instanceof ConstructBuild) return '+';
        return '#';
    }

    Jval snapshot() {
        Jval result = Jval.newObject();
        result.add("scenario", name());
        result.put("seed", seed);
        result.add("product", product());
        result.put("tick", tick);
        result.put("deadline", deadline);
        result.put("success", success);
        result.put("terminal_reason", failed ? (tactics != null && tactics.squadLost() ? "squad-lost" : "breach") : success ? "goal" : truncated ? "time-limit" : "");
        result.put("goal", targetTotal);
        result.put("minimum_window", targetWindow);
        result.put("fault_tick", faultTick);
        result.put("recovery_tick", recoveryTick);
        result.put("rebuild_tick", rebuildTick);
        result.put("post_fault_delivered", faultTick < 0 ? 0 : delivered() - baselineAtFault);
        Jval sources = Jval.newArray();
        if (!tacticsOnly) sources.add(Jval.newObject().put("x", 2).put("y", sourceY)
            .put("item", production ? Items.coal.name : Items.copper.name));
        if (sandY >= 0) sources.add(Jval.newObject().put("x", 2).put("y", sandY).put("item", Items.sand.name));
        result.put("sources", sources);
        if (factory != null) {
            Jval cost = Jval.newObject();
            for (ItemStack item : factory.requirements) cost.put(item.item.name, item.amount);
            result.put("factory", Jval.newObject().put("block", factory.name).put("cost", cost));
        }
        result.put("delivered", delivered());
        result.put("recent", recent(0));
        result.put("previous_window", recent(window));
        result.put("copper", copper());
        result.put("lead", lead());
        result.put("spent", copperStart - copper() + leadStart - lead());
        result.add("construction", construction);
        result.add("reason", lastReason);
        result.put("busy", pending != null);
        result.put("cancel", !finished() && canCancel());
        boolean belt = !finished() && pending == null && affordable(Blocks.conveyor);
        boolean press = !finished() && pending == null && factory != null && affordable(factory);
        Jval grid = Jval.newArray(), mask = Jval.newArray(), removals = Jval.newArray(), machines = Jval.newArray();
        for (int y = 0; y < height; y++) {
            StringBuilder row = new StringBuilder(), legal = new StringBuilder();
            for (int x = 0; x < width; x++) {
                Tile tile = world.tile(x, y);
                row.append(symbol(tile));
                if (tile.block() == factory && tile.build.tile == tile) {
                    machines.add(Jval.newObject().put("x", x).put("y", y)
                        .put("coal", tile.build.items.get(Items.coal)).put("sand", tile.build.items.get(Items.sand))
                        .put("product", tile.build.items.get(target)).put("efficiency", tile.build.efficiency)
                        .put("power", tile.build.power == null ? 1f : tile.build.power.status));
                }
                if (!finished() && pending == null && removable(x, y)) {
                    removals.add(Jval.newObject().put("x", x).put("y", y));
                }
                int bits = 0;
                if (belt) {
                    for (int r = 0; r < 4; r++) {
                        if (placeable(Blocks.conveyor, x, y, r)) bits |= 1 << r;
                    }
                }
                if (press && placeable(factory, x, y, 0)) bits |= 16;
                legal.append(Character.forDigit(bits, 32));
            }
            grid.add(row.toString());
            mask.add(legal.toString());
        }
        result.add("grid", grid);
        result.add("mask", mask);
        result.add("remove", removals);
        result.add("machines", machines);
        if (defense != null) {
            Jval defenseState = defense.snapshot(teamCore);
            var turrets = Jval.newArray();
            if (!finished() && pending == null && affordable(Blocks.duo)) {
                for (int x = DefenseExercise.firstTurret; x <= DefenseExercise.lastTurret; x++) {
                    if (placeable(Blocks.duo, x, DefenseExercise.laneY, 0)) {
                        turrets.add(Jval.newObject().put("x", x).put("y", DefenseExercise.laneY));
                    }
                }
            }
            result.put("defense", defenseState.put("place_turret", turrets));
        }
        if (tactics != null) result.put("tactics", tactics.snapshot());
        return result;
    }
}
