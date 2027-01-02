import com.destroystokyo.paper.event.server.ServerTickEndEvent;
import com.destroystokyo.paper.event.server.ServerTickStartEvent;
import com.google.gson.*;
import com.google.gson.stream.JsonWriter;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.ComparatorBlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.Property;
import org.bukkit.Bukkit;
import org.bukkit.Material;
import org.bukkit.World;
import org.bukkit.block.Block;
import org.bukkit.block.data.type.Switch;
import org.bukkit.craftbukkit.CraftWorld;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.block.BlockRedstoneEvent;
import org.bukkit.event.block.NotePlayEvent;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.logging.Level;

/** One synchronous capture. Only world coordinates are used as lookup keys. */
final class Lab implements Listener {
    private record Input(String name, Site site, boolean state) {}
    private static final class Site {
        final BlockPos pos;
        final int[] local;
        BlockState previous;
        JsonObject snapshot;
        Site(BlockPos pos, int[] local) { this.pos = pos; this.local = local; }
    }

    private final PaperVerify plugin;
    private final World world;
    private final ServerLevel level;
    private final BlockPos origin;
    private final Path config, output;
    private final Gson gson = new Gson();
    private final Map<BlockPos, Site> sites = new LinkedHashMap<>();
    private final Map<Integer, List<Input>> schedule = new HashMap<>();
    private final Map<BlockState, JsonObject> states = new IdentityHashMap<>();
    private JsonWriter writer;
    private Path partial;
    private int duration, startTick, tick, seq;
    private String phase;
    private boolean stopped;

    Lab(PaperVerify plugin, World world, BlockPos origin, Path config, Path output) {
        this.plugin = plugin;
        this.world = world;
        this.level = ((CraftWorld) world).getHandle();
        this.origin = origin;
        this.config = config;
        this.output = output.toAbsolutePath();
    }

    private static int integer(JsonElement e) {
        if (!e.getAsJsonPrimitive().isNumber()) throw new IllegalArgumentException("Expected integer: " + e);
        return e.getAsBigDecimal().intValueExact();
    }

    private static int[] xyz(JsonElement e) {
        JsonArray a = e.getAsJsonArray();
        if (a.size() != 3) throw new IllegalArgumentException("Invalid position: " + a);
        return new int[]{integer(a.get(0)), integer(a.get(1)), integer(a.get(2))};
    }

    private Site watch(int[] p) {
        BlockPos pos = origin.offset(p[0], p[1], p[2]);
        return sites.computeIfAbsent(pos, key -> new Site(key, p));
    }

    private void configure(JsonObject cfg) {
        duration = integer(cfg.get("duration_gt"));
        if (duration <= 0) throw new IllegalArgumentException("duration_gt must be positive");
        for (JsonElement e : cfg.getAsJsonArray("sites")) watch(xyz(e));
        Map<String, Site> ports = new HashMap<>();
        cfg.getAsJsonObject("ports").entrySet().forEach(e -> ports.put(e.getKey(), watch(xyz(e.getValue()))));
        cfg.getAsJsonObject("probes").entrySet().forEach(e -> watch(xyz(e.getValue())));
        for (JsonElement e : cfg.getAsJsonArray("regions")) {
            JsonArray r = e.getAsJsonArray();
            int[] lo = xyz(r.get(0)), hi = xyz(r.get(1));
            for (long x = lo[0]; x <= hi[0]; x++)
                for (long y = lo[1]; y <= hi[1]; y++)
                    for (long z = lo[2]; z <= hi[2]; z++) watch(new int[]{(int)x, (int)y, (int)z});
        }
        for (JsonElement e : cfg.getAsJsonArray("inputs")) {
            JsonObject o = e.getAsJsonObject();
            int t = integer(o.get("tick"));
            String name = o.get("name").getAsString();
            JsonPrimitive value = o.getAsJsonPrimitive("state");
            if (t < 0 || t >= duration || !ports.containsKey(name) || !value.isBoolean())
                throw new IllegalArgumentException("Invalid input: " + o);
            schedule.computeIfAbsent(t, k -> new ArrayList<>()).add(new Input(name, ports.get(name), value.getAsBoolean()));
        }
    }

    void start() {
        try {
            configure(JsonParser.parseString(Files.readString(config)).getAsJsonObject());
            Set<Long> chunks = new HashSet<>();
            for (BlockPos p : sites.keySet()) {
                int x = p.getX() >> 4, z = p.getZ() >> 4;
                if (chunks.add(((long)x << 32) ^ (z & 0xffffffffL))) world.setChunkForceLoaded(x, z, true);
            }
            partial = Files.createTempFile(output.getParent(), "lab-", ".tmp");
            writer = gson.newJsonWriter(Files.newBufferedWriter(partial));
            startTick = Bukkit.getCurrentTick();
            writer.beginObject().name("duration_gt").value(duration).name("start_server_tick").value(startTick);
            writer.name("initial").beginArray();
            scan(true);
            writer.endArray().name("events").beginArray();
            Bukkit.getPluginManager().registerEvents(this, plugin);
            // The scheduler already passed ServerTickStartEvent for GT 0.
            applyInputs();
        } catch (Throwable error) { abort(error); }
    }

    private void applyInputs() {
        seq = 0;
        for (Input i : schedule.getOrDefault(tick, List.of())) {
            phase = "input";
            BlockPos pos = i.site.pos;
            Block b = world.getBlockAt(pos.getX(), pos.getY(), pos.getZ());
            JsonObject row = event("input", i.site);
            row.addProperty("name", i.name);
            row.addProperty("state", i.state);
            emit(row);
            if (b.getBlockData() instanceof Switch sw) {
                sw.setPowered(i.state);
                b.setBlockData(sw, true);
            } else if (b.getType().isAir() || b.getType() == Material.REDSTONE_BLOCK) {
                b.setType(i.state ? Material.REDSTONE_BLOCK : Material.AIR, true);
            } else throw new IllegalArgumentException("Unsupported port " + i.name + ": " + b.getType());
            if (stopped) return;
            phase = "after_input";
            scan(false);
        }
        phase = "world";
    }

    @EventHandler(priority = EventPriority.LOWEST)
    public void beginTick(ServerTickStartEvent e) {
        if (stopped) return;
        try {
            tick = Bukkit.getCurrentTick() - startTick;
            if (tick <= 0 || tick >= duration) throw new IllegalStateException("Unexpected GT " + tick);
            applyInputs();
        } catch (Throwable error) { abort(error); }
    }

    @EventHandler(priority = EventPriority.MONITOR)
    public void endTick(ServerTickEndEvent e) {
        if (stopped) return;
        try {
            if (tick != Bukkit.getCurrentTick() - startTick) throw new IllegalStateException("Tick mismatch");
            phase = "tick_end";
            scan(false);
            if (tick + 1 == duration) {
                writer.endArray().endObject().close();
                Files.move(partial, output, StandardCopyOption.REPLACE_EXISTING);
                stopped = true;
                Bukkit.shutdown();
            }
        } catch (Throwable error) { abort(error); }
    }

    private Site lookup(Block b) {
        return b.getWorld() == world ? sites.get(new BlockPos(b.getX(), b.getY(), b.getZ())) : null;
    }

    @EventHandler(priority = EventPriority.MONITOR)
    public void redstone(BlockRedstoneEvent e) {
        if (stopped) return;
        try {
            Site s = lookup(e.getBlock());
            if (s == null) return;
            JsonObject row = event("redstone", s);
            row.addProperty("old_current", e.getOldCurrent());
            row.addProperty("new_current", e.getNewCurrent());
            emit(row);
        } catch (Throwable error) { abort(error); }
    }

    @EventHandler(priority = EventPriority.MONITOR)
    public void note(NotePlayEvent e) {
        if (stopped) return;
        try {
            Site s = lookup(e.getBlock());
            if (s == null) return;
            JsonObject row = event("note", s);
            row.addProperty("instrument", e.getInstrument().name());
            row.addProperty("note", e.getNote().getId());
            row.addProperty("cancelled", e.isCancelled());
            emit(row);
        } catch (Throwable error) { abort(error); }
    }

    private JsonObject event(String kind, Site site) {
        JsonObject o = new JsonObject();
        o.addProperty("kind", kind);
        o.addProperty("tick", tick);
        o.addProperty("server_tick", Bukkit.getCurrentTick());
        o.addProperty("seq", seq++);
        o.addProperty("phase", phase);
        o.add("pos", gson.toJsonTree(site.local));
        return o;
    }

    private void emit(JsonObject row) {
        gson.toJson(row, writer);
    }

    private void scan(boolean initial) {
        for (Site site : sites.values()) {
            BlockState state = level.getBlockState(site.pos);
            boolean comparator = state.is(Blocks.COMPARATOR);
            if (state == site.previous && !comparator) continue;
            JsonObject now = states.computeIfAbsent(state, Lab::describe);
            if (comparator) {
                now = comparator(site.pos, state, now.deepCopy());
                if (now.equals(site.snapshot)) continue;
            }
            if (initial) {
                JsonObject row = new JsonObject();
                row.add("pos", gson.toJsonTree(site.local));
                row.add("state", now);
                emit(row);
            } else {
                JsonObject row = event("change", site);
                row.add("before", site.snapshot);
                row.add("after", now);
                emit(row);
            }
            site.previous = state;
            site.snapshot = now;
        }
    }

    private static JsonObject describe(BlockState state) {
        JsonObject o = new JsonObject();
        o.addProperty("block", BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString());
        for (Property<?> property : state.getProperties()) add(o, state, property);
        return o;
    }

    private static <T extends Comparable<T>> void add(JsonObject o, BlockState s, Property<T> p) {
        T value = s.getValue(p);
        if (value instanceof Boolean b) o.addProperty(p.getName(), b);
        else if (value instanceof Integer n) o.addProperty(p.getName(), n);
        else o.addProperty(p.getName(), p.getName(value));
    }

    private JsonObject comparator(BlockPos pos, BlockState state, JsonObject o) {
        // Diode FACING points towards the rear input, not the output.
        Direction back = state.getValue(BlockStateProperties.HORIZONTAL_FACING);
        Direction front = back.getOpposite(), left = front.getCounterClockWise(), right = front.getClockWise();
        int power = level.getBlockEntity(pos) instanceof ComparatorBlockEntity c ? c.getOutputSignal() : 0;
        o.addProperty("power", Math.clamp(power, 0, 15));
        o.addProperty("front", level.getSignal(pos.relative(front), front));
        o.addProperty("back", rearSignal(pos.relative(back), back));
        o.addProperty("left", level.getControlInputSignal(pos.relative(left), left, false));
        o.addProperty("right", level.getControlInputSignal(pos.relative(right), right, false));
        return o;
    }

    private int rearSignal(BlockPos p, Direction d) {
        BlockState s = level.getBlockState(p);
        if (s.hasAnalogOutputSignal()) return s.getAnalogOutputSignal(level, p, d);
        int power = level.getSignal(p, d);
        if (s.is(Blocks.REDSTONE_WIRE)) power = Math.max(power, s.getValue(BlockStateProperties.POWER));
        if (power < 15 && s.isRedstoneConductor(level, p)) {
            BlockPos beyond = p.relative(d);
            BlockState other = level.getBlockState(beyond);
            if (other.hasAnalogOutputSignal()) return other.getAnalogOutputSignal(level, beyond, d);
        }
        return power;
    }

    private void abort(Throwable error) {
        if (stopped) return;
        stopped = true;
        try { if (writer != null) writer.close(); } catch (IOException ex) { error.addSuppressed(ex); }
        try { if (partial != null) Files.deleteIfExists(partial); } catch (IOException ex) { error.addSuppressed(ex); }
        fail(plugin, error);
    }

    static void fail(PaperVerify plugin, Throwable error) {
        plugin.getLogger().log(Level.SEVERE, "Lab capture failed", error);
        Bukkit.shutdown();
    }
}
