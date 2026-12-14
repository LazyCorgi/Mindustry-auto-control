package autocontrol;

import arc.math.geom.Vec2;
import arc.util.serialization.Jval;
import mindustry.content.UnitTypes;
import mindustry.entities.units.AIController;
import mindustry.gen.Unit;

import java.util.ArrayList;
import java.util.List;
import java.util.Random;

import static mindustry.Vars.*;

final class TacticalExercise {
    private final int seed;
    private final boolean joint;
    private final List<SquadMember> squad = new ArrayList<>();
    private final List<Unit> enemies = new ArrayList<>();
    private final Vec2 rally;
    private String order = "HOLD";
    private int target = -1, commands;
    boolean breached;

    TacticalExercise(int seed, boolean joint) {
        this.seed = seed;
        this.joint = joint;
        rally = new Vec2((joint ? 10 : 16) * tilesize, (joint ? 11.5f : 5f) * tilesize);
    }

    void spawn() {
        Random rng = new Random(seed * 0xD1B54A32D192ED03L);
        for (int i = 0; i < 2; i++) {
            Unit unit = UnitTypes.mace.spawn(state.rules.defaultTeam, rally.x, rally.y + i * 9f);
            SquadMember member = new SquadMember(unit);
            unit.controller(member.controller);
            squad.add(member);
        }

        int y = joint ? 11 : rng.nextBoolean() ? 4 : 10;
        int count = 2 + rng.nextInt(2);
        Vec2 gate = new Vec2((joint ? 13 : 18) * tilesize, (y + 1) * tilesize);
        for (int i = 0; i < count; i++) {
            Unit unit = UnitTypes.dagger.spawn(state.rules.waveTeam, (3 + i * 0.75f) * tilesize,
                (y + i * 0.45f) * tilesize);
            unit.health(70f + rng.nextInt(50));
            unit.controller(new AIController() {
                private final Vec2 course = new Vec2();

                @Override public void updateMovement() {
                    // Keep the raider path separate from native weapon targeting.
                    unit.moveAt(course.set(gate).sub(unit).limit(0.29f));
                    faceTarget();
                }
            });
            enemies.add(unit);
        }
    }

    void update() {
        for (Unit enemy : enemies) {
            if (alive(enemy) && enemy.x >= (joint ? 12.5f : 17.5f) * tilesize) breached = true;
        }
    }

    private static boolean alive(Unit unit) { return !unit.dead && unit.isAdded(); }

    String status() {
        return "Squad alive  " + squad.stream().filter(member -> alive(member.unit)).count() + "/" + squad.size()
            + "   |   Raiders left  " + enemies.stream().filter(TacticalExercise::alive).count();
    }

    boolean cleared() { return enemies.stream().noneMatch(TacticalExercise::alive); }
    boolean squadLost() { return squad.stream().noneMatch(member -> alive(member.unit)); }

    String submit(Jval action, String kind) {
        if (squadLost()) return "NO_SQUAD";
        int nextTarget = -1;
        Vec2 destination = null;
        switch (kind) {
            case "ATTACK" -> {
                nextTarget = action.getInt("target", -1);
                if (nextTarget < 0 || nextTarget >= enemies.size() || !alive(enemies.get(nextTarget))) {
                    return "INVALID_TARGET";
                }
            }
            case "MOVE" -> {
                int x = action.getInt("x", -1), y = action.getInt("y", -1);
                if (x < 2 || x >= world.width() - 2 || y < 2 || y >= world.height() - 2 ||
                        world.tile(x, y).solid()) return "INVALID_DESTINATION";
                destination = new Vec2(x * tilesize, y * tilesize);
            }
            case "RETREAT" -> destination = rally;
            case "HOLD" -> { }
            default -> { return "INVALID_ACTION"; }
        }
        target = nextTarget;
        order = kind;
        commands++;
        for (int i = 0; i < squad.size(); i++) {
            SquadMember member = squad.get(i);
            if (destination == null) {
                member.waypoint.set(member.unit);
            } else {
                member.waypoint.set(destination).add(0f, i * 9f);
            }
        }
        return "ACCEPTED";
    }

    Jval snapshot() {
        var friendly = Jval.newArray();
        var hostile = Jval.newArray();
        for (int i = 0; i < squad.size(); i++) {
            Unit unit = squad.get(i).unit;
            if (alive(unit)) friendly.add(unitState(i, unit));
        }
        for (int i = 0; i < enemies.size(); i++) {
            Unit unit = enemies.get(i);
            if (alive(unit)) hostile.add(unitState(i, unit));
        }
        float damage = 0f;
        for (SquadMember member : squad) {
            damage += member.unit.maxHealth() - (alive(member.unit) ? Math.max(0, member.unit.health()) : 0);
        }
        return Jval.newObject().put("damage_taken", damage).put("friendly", friendly).put("hostile", hostile)
            .put("order", order).put("target", target).put("commands", commands)
            .put("defeated", enemies.size() - hostile.asArray().size).put("losses", squad.size() - friendly.asArray().size)
            .put("breached", breached).put("gate_x", joint ? 13 : 18);
    }

    private Jval unitState(int index, Unit unit) {
        return Jval.newObject().put("id", index).put("x", unit.x / tilesize).put("y", unit.y / tilesize)
            .put("health", unit.health()).put("max_health", unit.maxHealth());
    }

    private final class SquadMember {
        final Unit unit;
        final Vec2 waypoint;
        final AIController controller = new AIController() {
            @Override public void updateMovement() {
                int selected = TacticalExercise.this.target;
                if (selected >= 0 && alive(enemies.get(selected))) {
                    moveTo(enemies.get(selected), 24f, 16f);
                } else {
                    moveTo(waypoint, 2f, 9f);
                }
                faceTarget();
            }
        };

        SquadMember(Unit unit) {
            this.unit = unit;
            waypoint = new Vec2(unit.x, unit.y);
        }
    }
}
