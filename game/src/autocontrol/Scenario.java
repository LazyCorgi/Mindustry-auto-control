package autocontrol;

import arc.Core;
import arc.math.geom.Vec2;
import arc.struct.StringMap;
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

import java.util.Arrays;
import java.util.Random;

import static mindustry.Vars.*;

final class Scenario {
    static final int width = 21, height = 16;
    static final int window = 360, goal = 10, minimumWindow = 3;
    private final boolean production;
    private final int seed, sourceY, sinkX, sinkY;
    private final int minX = 3, minY, maxX, maxY;
    private final int deadline;
    private final Item target;
    private final int[] deliveries = new int[2 * window + 1];
    private Map map;
    private Building sink;
    private Unit builder;
    private BuildPlan pending;
    private int planStarted, copperStart, leadStart;
    private float elapsed;
    int tick;
    boolean success, truncated;
    String construction = "IDLE";
    String lastReason = "";

    Scenario(String name, int seed) {
        production = name.equals("ProductionTiny");
        this.seed = seed;
        Random random = new Random(seed * 0x9E3779B97F4A7C15L);
        sourceY = (production ? 5 : 6) + random.nextInt(production ? 4 : 3);
        sinkX = production ? 14 : 6 + random.nextInt(3);
        sinkY = production ? 5 + random.nextInt(5) : sourceY + random.nextInt(3) - 1;
        minY = production ? 3 : sourceY - 1;
        maxX = sinkX - 1;
        maxY = production ? 10 : sourceY + 2;
        deadline = production ? 3600 : 1500;
        target = production ? Items.graphite : Items.copper;
    }

    void load() {
        logic.reset();
        state.rules = new Rules();
        state.rules.planet = Planets.serpulo;
        state.rules.env = Planets.serpulo.defaultEnv;
        state.rules.waves = false;
        state.rules.canGameOver = false;
        state.rules.unitCap = 10;
        copperStart = production ? 120 : 18;
        leadStart = production ? 35 : 0;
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
                    if (y != gap && y != gap + 1) tiles.getn(wall, y).setBlock(Blocks.sandWall);
                }
                // Sparse boulders on either side leave the upper and lower rows open.
                for (int i = 0; i < 3; i++) {
                    int x = 5 + rocks.nextInt(7);
                    int y = 5 + rocks.nextInt(4);
                    if (Math.abs(x - wall) > 1) tiles.getn(x, y).setBlock(Blocks.sandWall);
                }
            } else if ((seed & 1) != 0) {
                tiles.getn(4 + Math.floorMod(seed, sinkX - 5), sourceY).setBlock(Blocks.sandWall);
            }
            tiles.getn(17, 13).setBlock(Blocks.coreShard, state.rules.defaultTeam);
            tiles.getn(2, sourceY).setBlock(Blocks.itemSource, state.rules.defaultTeam);
            ((ItemSourceBuild) tiles.getn(2, sourceY).build).outputItem = production ? Items.coal : Items.copper;
            tiles.getn(sinkX, sinkY).setBlock(Blocks.container, state.rules.defaultTeam);
            sink = tiles.getn(sinkX, sinkY).build;
        });
        logic.play();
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

    String name() { return production ? "ProductionTiny" : "TransportTiny"; }
    String product() { return target.name; }
    int delivered() { return sink.items.get(target); }
    Building core() { return state.rules.defaultTeam.core(); }
    int copper() { return core().items.get(Items.copper); }
    int lead() { return core().items.get(Items.lead); }
    boolean finished() { return success || truncated; }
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
            if (tile.block() == pending.block && tile.build != null &&
                    (!pending.block.rotate || tile.build.rotation == pending.rotation)) {
                construction = "SUCCEEDED";
                pending = null;
            } else if (builder.plans().isEmpty() || tick - planStarted > 600) {
                builder.clearBuilding();
                // Release the unfinished footprint on timeout. Already spent items stay spent.
                if (tile.build instanceof ConstructBuild && tile.team() == builder.team) tile.remove();
                construction = "FAILED";
                lastReason = "construction-interrupted";
                pending = null;
            }
        }
        success = delivered() >= goal && recent(0) >= minimumWindow && recent(window) >= minimumWindow;
        truncated = !success && tick >= deadline;
    }

    String submit(Jval action) {
        if (action == null || !action.isObject()) return "INVALID_ACTION";
        String kind = action.getString("kind", "");
        if (kind.equals("WAIT")) return "WAIT";
        if (!kind.equals("PLACE")) return "INVALID_ACTION";
        if (pending != null) return "BUSY";
        String blockName = action.getString("block", "");
        Block block = switch (blockName) {
            case "conveyor" -> Blocks.conveyor;
            case "graphite-press" -> production ? Blocks.graphitePress : null;
            default -> null;
        };
        int x = action.getInt("x", -1), y = action.getInt("y", -1);
        int rotation = action.getInt("rotation", -1);
        if (block == null || rotation < 0 || rotation > 3 || (!block.rotate && rotation != 0)) {
            return "INVALID_BLOCK_OR_ROTATION";
        }
        if (!affordable(block)) return "INSUFFICIENT_RESOURCES";
        if (!placeable(block, x, y, rotation)) return "INVALID_PLACEMENT";
        pending = new BuildPlan(x, y, rotation, block);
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
        if (x < minX || y < minY || x > maxX - block.size + 1 || y > maxY - block.size + 1) return false;
        for (int dy = 0; dy < block.size; dy++) {
            for (int dx = 0; dx < block.size; dx++) {
                if (world.tile(x + dx, y + dy).block() != Blocks.air) return false;
            }
        }
        return Build.validPlace(block, builder.team, x, y, rotation);
    }

    private char symbol(Tile tile) {
        if (tile.block() == Blocks.air) return '.';
        if (tile.block() == Blocks.coreShard) return 'C';
        if (tile.block() == Blocks.itemSource) return 'S';
        if (tile.build == sink) return 'D';
        if (tile.block() == Blocks.graphitePress) return 'P';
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
        result.put("delivered", delivered());
        result.put("recent", recent(0));
        result.put("previous_window", recent(window));
        result.put("copper", copper());
        result.put("lead", lead());
        result.put("spent", copperStart - copper() + leadStart - lead());
        result.add("construction", construction);
        result.add("reason", lastReason);
        result.put("busy", pending != null);
        boolean belt = !finished() && pending == null && affordable(Blocks.conveyor);
        boolean press = belt && production && affordable(Blocks.graphitePress);
        Jval grid = Jval.newArray(), mask = Jval.newArray();
        for (int y = 0; y < height; y++) {
            StringBuilder row = new StringBuilder(), legal = new StringBuilder();
            for (int x = 0; x < width; x++) {
                row.append(symbol(world.tile(x, y)));
                int bits = 0;
                if (belt) {
                    for (int r = 0; r < 4; r++) {
                        if (placeable(Blocks.conveyor, x, y, r)) bits |= 1 << r;
                    }
                }
                if (press && placeable(Blocks.graphitePress, x, y, 0)) bits |= 16;
                legal.append(Character.forDigit(bits, 32));
            }
            grid.add(row.toString());
            mask.add(legal.toString());
        }
        result.add("grid", grid);
        result.add("mask", mask);
        return result;
    }
}
