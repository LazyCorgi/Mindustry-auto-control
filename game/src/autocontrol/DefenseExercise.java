package autocontrol;

import arc.math.geom.Vec2;
import arc.util.serialization.Jval;
import mindustry.content.Blocks;
import mindustry.content.Items;
import mindustry.content.UnitTypes;
import mindustry.entities.units.AIController;
import mindustry.gen.Building;
import mindustry.gen.Unit;
import mindustry.world.Tile;
import mindustry.world.blocks.defense.turrets.Turret.TurretBuild;

import java.util.ArrayList;
import java.util.Random;

import static mindustry.Vars.*;

final class DefenseExercise {
    static final int sourceX = 10, laneY = 2, firstTurret = 12, lastTurret = 15;
    static final int turretCost = 35;
    private static final int waveCount = 2, interval = 340;
    private final int firstWave;
    private final ArrayList<Unit> raiders = new ArrayList<>();
    private int launched, defeated, productionReady = -1;
    boolean breached;

    DefenseExercise(int seed) {
        Random random = new Random(seed * 0x632BE59BD9B4E019L);
        firstWave = (random.nextBoolean() ? 45 : 700) + random.nextInt(85);
    }

    boolean lane(int x, int y) {
        return y == laneY && x > sourceX && x <= lastTurret;
    }

    boolean turretCell(int x, int y) {
        return lane(x, y) && x >= firstTurret;
    }

    void update(int tick, Building core, boolean producing) {
        if (productionReady < 0 && producing) productionReady = tick;
        if (launched < waveCount && tick >= firstWave + launched * interval) {
            Unit enemy = UnitTypes.dagger.spawn(state.rules.waveTeam, (19f - launched * 0.25f) * tilesize, 3 * tilesize);
            enemy.health(45f + 9f * launched);
            enemy.controller(new AIController() {
                private final Vec2 course = new Vec2();

                @Override public void updateMovement() {
                    unit.moveAt(course.set(core).sub(unit).limit(0.36f));
                    faceTarget();
                }
            });
            raiders.add(enemy);
            launched++;
        }
        for (var iterator = raiders.iterator(); iterator.hasNext();) {
            Unit unit = iterator.next();
            if (unit.dead || !unit.isAdded()) {
                defeated++;
                iterator.remove();
            } else if (unit.y >= 10.5f * tilesize) {
                breached = true;
            }
        }
        if (core.dead()) breached = true;
    }

    String status() { return "Raids stopped  " + defeated + "/" + waveCount; }

    boolean secured() { return defeated == waveCount && !breached; }

    Jval snapshot(Building core) {
        Jval turretState = Jval.newArray();
        for (int x = firstTurret; x <= lastTurret; x++) {
            Tile tile = world.tile(x, laneY);
            if (tile.build instanceof TurretBuild turret) {
                turretState.add(Jval.newObject().put("x", x).put("y", laneY)
                    .put("ammo", turret.totalAmmo).put("health", turret.health()).put("shots", turret.totalShots));
            }
        }
        return Jval.newObject()
            .put("source", Jval.newObject().put("x", sourceX).put("y", laneY).put("item", Items.graphite.name))
            .put("next_wave", launched == waveCount ? -1 : firstWave + launched * interval)
            .put("waves", launched).put("defeated", defeated).put("threats", raiders.size())
            .put("core_health", core.health()).put("breached", breached)
            .put("production_ready_tick", productionReady).put("turrets", turretState)
            .put("turret_cost", turretCost);
    }
}
