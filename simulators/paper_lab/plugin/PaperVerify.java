import org.bukkit.Bukkit;
import org.bukkit.GameMode;
import org.bukkit.Material;
import org.bukkit.World;
import org.bukkit.block.Block;
import org.bukkit.block.data.BlockData;
import org.bukkit.block.data.type.Switch;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import org.bukkit.craftbukkit.CraftWorld;
import org.bukkit.craftbukkit.block.data.CraftBlockData;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.block.NotePlayEvent;
import org.bukkit.event.player.PlayerCommandPreprocessEvent;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.entity.Player;
import org.bukkit.block.data.type.NoteBlock;
import org.bukkit.plugin.java.JavaPlugin;

import java.io.BufferedReader;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Paper 红石验证插件：粘贴结构 → 注入触发 → 采集音符盒 → 导出 JSON → 停服。
 *
 * 任务文件为 {@code plugins/PaperVerify/task.txt}，内容是 {@code key=value}：
 *
 * <pre>
 * world=verify
 * blocks=blocks.tsv
 * nbt=nbt.tsv
 * launch=0,64,0;3,64,0
 * max-ticks=2000
 * out=/abs/path/result.json
 * </pre>
 *
 * 方块表每行 {@code x<TAB>y<TAB>z<TAB>minecraft:id[k=v,...]}；
 * 方块实体表每行 {@code x<TAB>y<TAB>z<TAB><SNBT>}（已去掉引号外空白）。
 */
public final class PaperVerify extends JavaPlugin implements Listener {

    /** 单个音符盒事件（避免深层泛型，兼容 JDK 25 的 javac）。 */
    private static final class NoteRec {
        final int tick;
        final int x;
        final int y;
        final int z;
        final String instrument;
        final int note;

        NoteRec(int tick, int x, int y, int z, String instrument, int note) {
            this.tick = tick;
            this.x = x;
            this.y = y;
            this.z = z;
            this.instrument = instrument;
            this.note = note;
        }
    }

    private final Map<String, String> task = new HashMap<String, String>();
    private final List<NoteRec> notes = new ArrayList<NoteRec>();
    private final List<NoteRec> noteEvents = new ArrayList<>();
    private final java.util.Set<BlockPos> noteSites = new java.util.HashSet<>();
    private final List<LeverAction> leverActions = new ArrayList<>();
    private record LeverAction(int tick, int x, int y, int z, boolean requested,
                               Boolean before, Boolean after) {}
    private World captureWorld;
    private int cancelledNotes;
    private int customHeads;
    private final List<int[]> notePositions = new ArrayList<int[]>();
    private final List<Boolean> notePowered = new ArrayList<Boolean>();
    // 诊断用：中继器/铜灯的首次通电 tick，用来判断电路是否被调度。
    private final List<int[]> repPositions = new ArrayList<int[]>();
    private final List<Integer> repFirstOn = new ArrayList<Integer>();
    private final List<Boolean> repPowered = new ArrayList<Boolean>();
    private final List<String> repTrace = new ArrayList<String>();
    private final List<int[]> bulbPositions = new ArrayList<int[]>();
    private final List<Boolean> bulbLit = new ArrayList<Boolean>();
    private final List<String> bulbTrace = new ArrayList<String>();
    // 诊断：--probe 指定的坐标，每 tick 变化都记录（方块 id + 粉电平/通电）
    private final List<int[]> probePositions = new ArrayList<int[]>();
    private final List<String> probeTrace = new ArrayList<String>();
    private final List<String> probeLast = new ArrayList<String>();
    private final List<int[]> launchPositions = new ArrayList<int[]>();
    private boolean finished = false;
    private int startTick = -1;
    private int lastTick = 0;
    private int maxTicks = 2000;
    private int pulseTicks = 0;
    private int leverRepeat = 1;
    private int leverInterval = 10;
    private long leverStartTick = -1;
    private long leverLastRep = -1;
    private String leverSpec = "";
    private int pasteOriginX = 0;
    private int pasteOriginZ = 0;
    private int pasteDeltaY = 0;
    private String outPath = "result.json";

    @Override
    public void onEnable() {
        loadTask();
        // 等世界完全加载（spawn chunk/方块实体就绪）再粘贴。
        Bukkit.getScheduler().runTaskLater(this, new Runnable() {
            @Override
            public void run() {
                if (!labMode()) {
                    begin();
                    return;
                }
                try {
                    begin();
                } catch (Throwable error) {
                    Lab.fail(PaperVerify.this, error);
                }
            }
        }, 20L);
    }

    private void loadTask() {
        Path path = getDataFolder().toPath().resolve("task.txt");
        if (!Files.exists(path)) {
            getLogger().severe("缺少 task.txt，插件不会做任何事");
            return;
        }
        try {
            // 手写 key=value 解析：Properties.load 会把 Windows 路径里的
            // 反斜杠当成转义符（盘符路径会被吃掉分隔符）。
            for (String line : Files.readAllLines(path, StandardCharsets.UTF_8)) {
                int index = line.indexOf('=');
                if (index > 0) {
                    task.put(line.substring(0, index).trim(),
                            line.substring(index + 1));
                }
            }
        } catch (IOException exception) {
            getLogger().severe("读取 task.txt 失败：" + exception);
        }
        maxTicks = Integer.parseInt(task.getOrDefault("max-ticks", "2000"));
        pulseTicks = Integer.parseInt(task.getOrDefault("pulse-ticks", "0"));
        outPath = task.getOrDefault("out", "result.json");
    }

    private boolean labMode() {
        return !task.getOrDefault("lab", "").isBlank();
    }

    private void begin() {
        String worldName = task.get("world");
        World selected = Bukkit.getWorlds().get(0);
        if (worldName != null && Bukkit.getWorld(worldName) != null) {
            selected = Bukkit.getWorld(worldName);
        }
        final World world = selected;
        captureWorld = world;
        // Register only the block-event observer, not the interactive player hooks.
        if (!labMode()) Bukkit.getPluginManager().registerEvents(new Listener() {
            @EventHandler(priority = EventPriority.MONITOR)
            public void onNote(NotePlayEvent event) {
                collectNoteEvent(event);
            }
        }, this);
        world.setAutoSave(false);

        // 清掉上次运行残留的掉落物，避免误以为是本次粘贴产生的。
        for (org.bukkit.entity.Item item : world.getEntitiesByClass(
                org.bukkit.entity.Item.class)) {
            item.remove();
        }

        long started = System.currentTimeMillis();
        int placed = paste(world);
        getLogger().info("粘贴 " + placed + " 个方块，用时 "
                + (System.currentTimeMillis() - started) + " ms");

        if (labMode()) {
            new Lab(this, world, new BlockPos(pasteOriginX, pasteDeltaY, pasteOriginZ),
                    Path.of(task.get("lab")), Path.of(outPath)).start();
            return;
        }

        String launch = task.getOrDefault("launch", "");
        String[] launches = launch.split(";");
        for (int index = 0; index < launches.length; index++) {
            String item = launches[index];
            if (item.isBlank()) {
                continue;
            }
            String[] parts = item.split(",");
            if (parts.length < 3) {
                continue;
            }
            Block block = world.getBlockAt(
                    Integer.parseInt(parts[0].trim()) + pasteOriginX,
                    Integer.parseInt(parts[1].trim()) + pasteDeltaY,
                    Integer.parseInt(parts[2].trim()) + pasteOriginZ);
            // 先清空再放置：即使该位置原本就是红石块，也会产生一次
            // 真实的方块更新，让粘贴后处于静态的电路开始 tick。
            block.setType(Material.AIR, true);
            block.setBlockData(Material.REDSTONE_BLOCK.createBlockData(), true);
            launchPositions.add(new int[]{block.getX(), block.getY(),
                    block.getZ()});
            getLogger().info("注入启动红石块 " + block.getX() + ","
                    + block.getY() + "," + block.getZ());
        }

        for (String item : task.getOrDefault("probes", "").split(";")) {
            if (item.isBlank()) {
                continue;
            }
            String[] parts = item.split(",");
            if (parts.length < 3) {
                continue;
            }
            probePositions.add(new int[]{
                Integer.parseInt(parts[0].trim()),
                Integer.parseInt(parts[1].trim()),
                Integer.parseInt(parts[2].trim())});
            probeLast.add("");
        }

        final String levers = task.getOrDefault("levers", "");
        final World leverWorld = world;
        int leverDelay = Integer.parseInt(
                task.getOrDefault("lever-delay", "20"));
        int leverCycle = Integer.parseInt(
                task.getOrDefault("lever-cycle", "0"));
        leverRepeat = Integer.parseInt(
                task.getOrDefault("lever-repeat", "1"));
        leverInterval = Integer.parseInt(
                task.getOrDefault("lever-interval", "10"));
        if (!levers.isBlank()) {
            if (leverRepeat > 1) {
                // 逐 tick 状态机在 collectNotes 里执行（sprint 下 runTaskLater 不可靠）
                leverSpec = levers;
                leverStartTick = Bukkit.getCurrentTick() + leverDelay;
                leverLastRep = -1;
            } else if (leverCycle > 0) {
                // 模拟“先打开（停止）再关闭（播放）”：一个下降沿启动。
                Bukkit.getScheduler().runTaskLater(this, new Runnable() {
                    @Override
                    public void run() {
                        setLevers(leverWorld, levers, true);
                    }
                }, leverDelay);
                Bukkit.getScheduler().runTaskLater(this, new Runnable() {
                    @Override
                    public void run() {
                        setLevers(leverWorld, levers, false);
                    }
                }, leverDelay + leverCycle);
            } else {
                Bukkit.getScheduler().runTaskLater(this, new Runnable() {
                    @Override
                    public void run() {
                        setLevers(leverWorld, levers, true);
                    }
                }, leverDelay);
            }
        }

        final String buttons = task.getOrDefault("buttons", "");
        int buttonHold = Integer.parseInt(
                task.getOrDefault("button-hold", "20"));
        if (!buttons.isBlank()) {
            final World buttonWorld = world;
            // 模拟玩家点击按钮：按下后在 buttonHold tick 释放。
            Bukkit.getScheduler().runTaskLater(this, new Runnable() {
                @Override
                public void run() {
                    pressButtons(buttonWorld, buttons, true);
                }
            }, leverDelay + 5);
            Bukkit.getScheduler().runTaskLater(this, new Runnable() {
                @Override
                public void run() {
                    pressButtons(buttonWorld, buttons, false);
                }
            }, leverDelay + 5 + buttonHold);
        }

        startTick = Bukkit.getCurrentTick();
        getLogger().info("开始采集，起始 tick " + startTick
                + "，目标 " + maxTicks + " tick");
        boolean interactive = "1".equals(
                task.getOrDefault("interactive", "0"));
        if (interactive) {
            getLogger().info("交互模式已开启：请用 26.2 客户端连接 "
                    + "localhost:25566，手动操作后输入 /verifystop 结束");
        }
        if (!interactive
                && !"0".equals(task.getOrDefault("sprint", "1"))) {
            try {
                // Paper 26.2：请求服务端冲刺跑完 maxTicks（比 20 TPS 实时快很多，
                // 但每个 tick 仍按正常顺序执行，红石行为不变）。
                Bukkit.getServer().getServerTickManager()
                        .requestGameToSprint(maxTicks + 1);
            } catch (Throwable error) {
                getLogger().warning("无法启用 tick sprint，按 20 TPS 回放：" + error);
            }
        }
        Bukkit.getScheduler().runTaskTimer(this, new Runnable() {
            @Override
            public void run() {
                // 模拟按钮“按一下再松开”：到达 pulseTicks 时移除启动红石块。
                if (pulseTicks > 0 && lastTick == pulseTicks) {
                    for (int index = 0; index < launchPositions.size(); index++) {
                        int[] pos = launchPositions.get(index);
                        world.getBlockAt(pos[0], pos[1], pos[2])
                                .setType(Material.AIR, true);
                    }
                }
                collectNotes();
                lastTick = Bukkit.getCurrentTick() - startTick;
                if (!"1".equals(task.getOrDefault("interactive", "0"))
                        && lastTick >= maxTicks) {
                    finish();
                }
            }
        }, 1L, 1L);
    }

    /**
     * 逐 tick 采样音符盒的 ``powered`` 上升沿。
     *
     * 只代表采样时的通电变化，独立于方块播放事件，二者可有采样相位差。
     */
    private void collectNotes() {
        World world = captureWorld;
        if (!leverSpec.isBlank() && leverRepeat > 1 && leverStartTick > 0) {
            long now = Bukkit.getCurrentTick();
            if (now >= leverStartTick) {
                long rep = (now - leverStartTick) / leverInterval;
                if (rep < leverRepeat && rep != leverLastRep) {
                    leverLastRep = rep;
                    setLevers(world, leverSpec, rep % 2 == 0);
                }
            }
        }
        for (int index = 0; index < notePositions.size(); index++) {
            int[] pos = notePositions.get(index);
            BlockData data = world.getBlockAt(pos[0], pos[1], pos[2])
                    .getBlockData();
            boolean powered = data instanceof NoteBlock
                    && ((NoteBlock) data).isPowered();
            boolean previous = index < notePowered.size()
                    && notePowered.get(index);
            if (powered && !previous && data instanceof NoteBlock) {
                NoteBlock noteData = (NoteBlock) data;
                notes.add(new NoteRec(Bukkit.getCurrentTick(),
                        pos[0], pos[1], pos[2],
                        noteData.getInstrument().name(),
                        noteData.getNote().getId()));
            }
            if (index < notePowered.size()) {
                notePowered.set(index, powered);
            } else {
                notePowered.add(powered);
            }
        }
        // 诊断：记录中继器首次通电 tick 与铜灯状态变化。
        for (int index = 0; index < repPositions.size(); index++) {
            int[] pos = repPositions.get(index);
            BlockData data = world.getBlockAt(pos[0], pos[1], pos[2])
                    .getBlockData();
            boolean powered = data instanceof org.bukkit.block.data.Powerable powerable
                    && powerable.isPowered();
            boolean previous = repPowered.get(index);
            if (powered != previous && repTrace.size() < 400) {
                repTrace.add(Bukkit.getCurrentTick() + ":" + pos[0] + ","
                        + pos[1] + "," + pos[2] + "=" + powered);
            }
            if (powered && !previous && repFirstOn.get(index) < 0) {
                repFirstOn.set(index, Bukkit.getCurrentTick());
            }
            repPowered.set(index, powered);
        }
        for (int index = 0; index < bulbPositions.size(); index++) {
            int[] pos = bulbPositions.get(index);
            BlockData data = world.getBlockAt(pos[0], pos[1], pos[2])
                    .getBlockData();
            boolean lit = data.getAsString().contains("lit=true");
            Boolean previous = bulbLit.get(index);
            if (previous == null) {
                // 第一次采样：以结构里的 lit 为初始状态，不算变化
                bulbLit.set(index, lit);
            } else if (lit != previous) {
                bulbLit.set(index, lit);
                bulbTrace.add(Bukkit.getCurrentTick() + ":" + pos[0] + ","
                        + pos[1] + "," + pos[2] + "=" + lit);
            }
        }
        for (int index = 0; index < probePositions.size(); index++) {
            int[] pos = probePositions.get(index);
            String data = world.getBlockAt(pos[0] + pasteOriginX,
                    pos[1] + pasteDeltaY, pos[2] + pasteOriginZ)
                    .getBlockData().getAsString();
            String desc = world.getBlockAt(pos[0] + pasteOriginX,
                    pos[1] + pasteDeltaY, pos[2] + pasteOriginZ)
                    .getType().name();
            int powerAt = data.indexOf("power=");
            if (powerAt >= 0) {
                int end = data.indexOf(',', powerAt);
                desc += ":" + (end > 0 ? data.substring(powerAt, end)
                        : data.substring(powerAt));
            } else if (data.contains("powered=true")) {
                desc += ":on";
            }
            String prev = probeLast.get(index);
            if (!desc.equals(prev) && probeTrace.size() < 800) {
                probeTrace.add(Bukkit.getCurrentTick() + ":" + pos[0] + ","
                        + pos[1] + "," + pos[2] + "=" + desc);
                probeLast.set(index, desc);
            }
        }
    }


    @EventHandler
    public void onJoin(PlayerJoinEvent event) {
        Player player = event.getPlayer();
        // 调试服务器：任何加入的玩家自动获得 OP + 创造模式。
        player.setOp(true);
        player.setGameMode(GameMode.CREATIVE);
        getLogger().info("玩家 " + player.getName() + " 加入，已设为 OP + 创造模式");
    }

    @EventHandler
    public void onCommand(PlayerCommandPreprocessEvent event) {
        if (event.getMessage().trim().equalsIgnoreCase("/verifystop")) {
            event.setCancelled(true);
            getLogger().info("收到 /verifystop，结束采集");
            finish();
        }
    }

    // Paper 26.2 fires this in NoteBlock.triggerEvent, after the air check and
    // queue, just before playSeededSound. It is not client audio confirmation.
    private void collectNoteEvent(NotePlayEvent event) {
        Block b = event.getBlock();
        if (finished || b.getWorld() != captureWorld
                || !noteSites.contains(new BlockPos(b.getX(), b.getY(), b.getZ()))) {
            return;
        }
        if (event.isCancelled()) {
            cancelledNotes++;
            return;
        }
        // Custom skull sounds can fail lookup after the event is dispatched.
        if (event.getInstrument() == org.bukkit.Instrument.CUSTOM_HEAD) {
            customHeads++;
            return;
        }
        noteEvents.add(new NoteRec(Bukkit.getCurrentTick(), b.getX(), b.getY(),
                b.getZ(), event.getInstrument().name(), event.getNote().getId()));
    }

    private void setLevers(World world, String levers, boolean powered) {
        for (String item : levers.split(";")) {
            if (item.isBlank()) {
                continue;
            }
            String[] parts = item.split(",");
            if (parts.length < 3) {
                continue;
            }
            Block block = world.getBlockAt(
                    Integer.parseInt(parts[0].trim()) + pasteOriginX,
                    Integer.parseInt(parts[1].trim()) + pasteDeltaY,
                    Integer.parseInt(parts[2].trim()) + pasteOriginZ);
            BlockData data = block.getBlockData();
            int tick = Bukkit.getCurrentTick();
            Boolean before = data instanceof Switch s && block.getType() == Material.LEVER
                    ? s.isPowered() : null;
            if (before != null) {
                ((Switch) data).setPowered(powered);
                block.setBlockData(data, true);
                getLogger().info((powered ? "打开拉杆 " : "关闭拉杆 ")
                        + block.getX() + "," + block.getY() + ","
                        + block.getZ());
            } else {
                getLogger().warning("不是拉杆：" + block.getX() + ","
                        + block.getY() + "," + block.getZ());
            }
            Boolean after = block.getBlockData() instanceof Switch s && block.getType() == Material.LEVER
                    ? s.isPowered() : null;
            leverActions.add(new LeverAction(tick, block.getX(), block.getY(),
                    block.getZ(), powered, before, after));
        }
    }

    private void pressButtons(World world, String buttons, boolean powered) {
        for (String item : buttons.split(";")) {
            if (item.isBlank()) {
                continue;
            }
            String[] parts = item.split(",");
            if (parts.length < 3) {
                continue;
            }
            Block block = world.getBlockAt(
                    Integer.parseInt(parts[0].trim()) + pasteOriginX,
                    Integer.parseInt(parts[1].trim()) + pasteDeltaY,
                    Integer.parseInt(parts[2].trim()) + pasteOriginZ);
            BlockData data = block.getBlockData();
            if (data instanceof Switch) {
                ((Switch) data).setPowered(powered);
                block.setBlockData(data, true);
                getLogger().info((powered ? "按下按钮 " : "松开按钮 ")
                        + block.getX() + "," + block.getY() + ","
                        + block.getZ());
            } else {
                getLogger().warning("不是按钮：" + block.getX() + ","
                        + block.getY() + "," + block.getZ());
            }
        }
    }

    private boolean isRedstoneComponent(Material material) {
        switch (material) {
            case REDSTONE_WIRE:
            case REPEATER:
            case COMPARATOR:
            case REDSTONE_TORCH:
            case REDSTONE_WALL_TORCH:
            case LEVER:
            case OBSERVER:
            case PISTON:
            case STICKY_PISTON:
            case NOTE_BLOCK:
            case REDSTONE_LAMP:
            case TARGET:
            case DAYLIGHT_DETECTOR:
            case TRIPWIRE_HOOK:
            case TRIPWIRE:
                return true;
            default:
                String name = material.name();
                return name.endsWith("_BUTTON")
                        || name.endsWith("_PRESSURE_PLATE")
                        || name.endsWith("_BULB");
        }
    }

    private int paste(World world) {
        String pasteMode = task.getOrDefault("paste-mode", "reload");
        Path base = getDataFolder().toPath();
        String blocksFile = task.getOrDefault("blocks", "blocks.tsv");
        String nbtFile = task.getOrDefault("nbt", "nbt.tsv");
        int count = 0;
        List<int[]> placed = new ArrayList<int[]>();
        List<BlockData> states = new ArrayList<BlockData>();
        try (BufferedReader reader = Files.newBufferedReader(
                base.resolve(blocksFile), StandardCharsets.UTF_8)) {
            String line;
            while ((line = reader.readLine()) != null) {
                String[] parts = line.split("\t", 4);
                if (parts.length < 4) {
                    if (labMode() && !line.isBlank()) throw new IllegalArgumentException(line);
                    continue;
                }
                int x = Integer.parseInt(parts[0]);
                int y = Integer.parseInt(parts[1]);
                int z = Integer.parseInt(parts[2]);
                BlockData data = Bukkit.createBlockData(parts[3]);
                placed.add(new int[]{x, y, z});
                states.add(data);
                if (data.getMaterial() == Material.NOTE_BLOCK) {
                    notePositions.add(new int[]{x, y, z});
                } else if (data.getMaterial() == Material.REPEATER) {
                    repPositions.add(new int[]{x, y, z});
                } else if (data.getMaterial() == Material.COPPER_BULB
                        || data.getMaterial().name().endsWith("COPPER_BULB")) {
                    bulbPositions.add(new int[]{x, y, z});
                }
                count++;
            }
        } catch (Exception exception) {
            if (labMode()) throw new IllegalStateException("blocks.tsv", exception);
            getLogger().severe("粘贴 blocks.tsv 失败：" + exception);
        }
        getLogger().info("结构解析：方块=" + count
                + " 音符=" + notePositions.size()
                + " 中继器=" + repPositions.size()
                + " 铜灯=" + bulbPositions.size());
        // 第二遍：所有方块就位后逐格触发物理更新，等价于一次区域更新，
        // 让红石粉/中继器按完整结构重新结算。
        if (!placed.isEmpty() || labMode()) {
            int minY = Integer.MAX_VALUE;
            for (int index = 0; index < placed.size(); index++) {
                minY = Math.min(minY, placed.get(index)[1]);
            }
            int originX = 0;
            int originZ = 0;
            String originSpec = task.getOrDefault("origin", "0,0,0");
            String[] originParts = originSpec.split(",");
            if (originParts.length >= 3) {
                originX = Integer.parseInt(originParts[0].trim());
                originZ = Integer.parseInt(originParts[2].trim());
            }
            int baseY = labMode() ? Integer.parseInt(task.getOrDefault("lab-dy", "-55"))
                    : world.getHighestBlockYAt(originX, originZ) + 1;
            pasteOriginX = originX;
            pasteOriginZ = originZ;
            pasteDeltaY = labMode() ? baseY : baseY - minY;
            for (int index = 0; index < placed.size(); index++) {
                int[] pos = placed.get(index);
                pos[0] += pasteOriginX;
                pos[1] += pasteDeltaY;
                pos[2] += pasteOriginZ;
            }
            for (int index = 0; index < notePositions.size(); index++) {
                int[] pos = notePositions.get(index);
                pos[0] += pasteOriginX;
                pos[1] += pasteDeltaY;
                pos[2] += pasteOriginZ;
            }
            for (int[] pos : notePositions) {
                noteSites.add(new BlockPos(pos[0], pos[1], pos[2]));
            }
            for (int index = 0; index < repPositions.size(); index++) {
                int[] pos = repPositions.get(index);
                pos[0] += pasteOriginX;
                pos[1] += pasteDeltaY;
                pos[2] += pasteOriginZ;
                repFirstOn.add(-1);
                repPowered.add(false);
            }
            for (int index = 0; index < bulbPositions.size(); index++) {
                int[] pos = bulbPositions.get(index);
                pos[0] += pasteOriginX;
                pos[1] += pasteDeltaY;
                pos[2] += pasteOriginZ;
                bulbLit.add(null);
            }
            getLogger().info("结构贴地：origin=(" + pasteOriginX + ","
                    + pasteDeltaY + "," + pasteOriginZ
                    + ")，地表 y=" + (baseY - 1));
        }

        // 只清空本次会覆盖的坐标（而不是整个包围盒），大结构能快两个数量级。
        if (!placed.isEmpty()
                && !"0".equals(task.getOrDefault("clear-region", "1"))) {
            ServerLevel clearLevel = ((CraftWorld) world).getHandle();
            for (int index = 0; index < placed.size(); index++) {
                int[] pos = placed.get(index);
                clearLevel.setBlock(new BlockPos(pos[0], pos[1], pos[2]),
                        Blocks.AIR.defaultBlockState(), 0);
            }
        }
        // 放置方式：
        //   reload   —— physics=false 全部放好，再重载区块（默认）
        //   physics  —— 按 blocks.tsv 原顺序逐个 physics=true
        //   worldedit—— 按 y,z,x 顺序逐个 physics=true（模拟 //paste 的更新）
        if ("physics".equals(pasteMode) || "worldedit".equals(pasteMode)
                || "remove-place".equals(pasteMode)
                || "observer-first".equals(pasteMode)
                || "silent".equals(pasteMode)) {
            List<Integer> order = new ArrayList<Integer>();
            for (int index = 0; index < placed.size(); index++) {
                order.add(index);
            }
            if ("observer-first".equals(pasteMode)) {
                // 侦测器先放、其余方块后放：每个侦测器都能检测到
                // 目标方块“从空气到方块”的变化，等价于 //paste 启动。
                order.sort(new java.util.Comparator<Integer>() {
                    @Override
                    public int compare(Integer left, Integer right) {
                        boolean lo = states.get(left).getMaterial()
                                == Material.OBSERVER;
                        boolean ro = states.get(right).getMaterial()
                                == Material.OBSERVER;
                        if (lo != ro) {
                            return lo ? -1 : 1;
                        }
                        int[] pa = placed.get(left);
                        int[] pb = placed.get(right);
                        if (pa[1] != pb[1]) {
                            return Integer.compare(pa[1], pb[1]);
                        }
                        if (pa[2] != pb[2]) {
                            return Integer.compare(pa[2], pb[2]);
                        }
                        return Integer.compare(pa[0], pb[0]);
                    }
                });
            }
            if ("worldedit".equals(pasteMode) || "remove-place".equals(pasteMode)) {
                order.sort(new java.util.Comparator<Integer>() {
                    @Override
                    public int compare(Integer left, Integer right) {
                        int[] pa = placed.get(left);
                        int[] pb = placed.get(right);
                        if (pa[1] != pb[1]) {
                            return Integer.compare(pa[1], pb[1]);
                        }
                        if (pa[2] != pb[2]) {
                            return Integer.compare(pa[2], pb[2]);
                        }
                        return Integer.compare(pa[0], pb[0]);
                    }
                });
            }
            ServerLevel level = ((CraftWorld) world).getHandle();
            // physics/worldedit：必须走 Bukkit 的 setBlockData(..., true)，
            // NMS 的 level.setBlock 不会触发 DiodeBlock.onPlace 的调度，
            // 中继器/比较器会永远停在 powered=false（音符盒的即时更新却正常）。
            boolean bukkitPhysics = "physics".equals(pasteMode)
                    || "worldedit".equals(pasteMode);
            for (int index = 0; index < order.size(); index++) {
                int at = order.get(index);
                int[] pos = placed.get(at);
                if (bukkitPhysics) {
                    world.getBlockAt(pos[0], pos[1], pos[2])
                            .setBlockData(states.get(at), true);
                    continue;
                }
                BlockPos blockPos = new BlockPos(pos[0], pos[1], pos[2]);
                if ("silent".equals(pasteMode)) {
                    // 直接写方块数据，不通知邻居：红石粉/中继器不会
                    // 在支撑方块还没放好时掉落。flag 2 只同步客户端。
                    BlockState silentState =
                            ((CraftBlockData) states.get(at)).getState();
                    level.setBlock(blockPos, silentState, 0);
                    continue;
                }
                if ("remove-place".equals(pasteMode)) {
                    // 先移除再放回：每一步都产生 NMS 级方块更新，
                    // 侦测器才能检测到“变化”并启动循环。
                    level.setBlock(blockPos, Blocks.AIR.defaultBlockState(), 3);
                }
                BlockState nms = ((CraftBlockData) states.get(at)).getState();
                // flag 3 = UPDATE_NEIGHBORS | UPDATE_CLIENTS；再显式通知
                // 邻居（侦测器靠 neighborChanged 调度自检）。
                level.setBlock(blockPos, nms, 3);
                level.updateNeighborsAt(blockPos, nms.getBlock());
            }
            if ("silent".equals(pasteMode)) {
                // 全部方块就位后统一触发一次邻居更新（WorldEdit 的
                // “先改数据、再统一更新”语义）。只更新红石元件，羊毛/木板
                // 这类装饰方块不需要更新，能省掉大量无意义计算。
                for (int index = 0; index < order.size(); index++) {
                    int at = order.get(index);
                    if (!isRedstoneComponent(states.get(at).getMaterial())) {
                        continue;
                    }
                    int[] pos = placed.get(at);
                    BlockState nms =
                            ((CraftBlockData) states.get(at)).getState();
                    BlockPos blockPos = new BlockPos(pos[0], pos[1], pos[2]);
                    // 再设置一次并带 flag 3：同时触发邻居更新与形状更新，
                    // 中继器/红石粉的连接才会真正建立。
                    level.setBlock(blockPos, nms, 3);
                }
            }
        } else {
            for (int index = 0; index < placed.size(); index++) {
                int[] pos = placed.get(index);
                world.getBlockAt(pos[0], pos[1], pos[2])
                        .setBlockData(states.get(index), false);
            }
        }

        // 让区块重新加载：MC 在 chunk load 时会重新调度红石粉/中继器，
        // 等价于“世界刚加载”，比逐个 setBlock 更接近真实粘贴后的启动。
        if ("reload".equals(pasteMode) && !placed.isEmpty()
                && !"0".equals(task.getOrDefault("reload-chunks", "1"))) {
            int minX = Integer.MAX_VALUE, maxX = Integer.MIN_VALUE;
            int minZ = Integer.MAX_VALUE, maxZ = Integer.MIN_VALUE;
            for (int index = 0; index < placed.size(); index++) {
                int[] pos = placed.get(index);
                minX = Math.min(minX, pos[0]);
                maxX = Math.max(maxX, pos[0]);
                minZ = Math.min(minZ, pos[2]);
                maxZ = Math.max(maxZ, pos[2]);
            }
            for (int cx = minX >> 4; cx <= maxX >> 4; cx++) {
                for (int cz = minZ >> 4; cz <= maxZ >> 4; cz++) {
                    world.unloadChunk(cx, cz, true);
                    world.loadChunk(cx, cz, true);
                }
            }
        }

        try (BufferedReader reader = Files.newBufferedReader(
                base.resolve(nbtFile), StandardCharsets.UTF_8)) {
            String line;
            while ((line = reader.readLine()) != null) {
                String[] parts = line.split("\t", 4);
                if (parts.length < 4) {
                    if (labMode() && !line.isBlank()) throw new IllegalArgumentException(line);
                    continue;
                }
                if (labMode()) {
                    parts[0] = String.valueOf(Integer.parseInt(parts[0]) + pasteOriginX);
                    parts[1] = String.valueOf(Integer.parseInt(parts[1]) + pasteDeltaY);
                    parts[2] = String.valueOf(Integer.parseInt(parts[2]) + pasteOriginZ);
                }
                String command = "data merge block " + parts[0] + " " + parts[1]
                        + " " + parts[2] + " " + parts[3];
                Bukkit.dispatchCommand(Bukkit.getConsoleSender(), command);
            }
        } catch (Exception exception) {
            if (labMode()) throw new IllegalStateException("nbt.tsv", exception);
            getLogger().severe("写入方块实体失败：" + exception);
        }

        // 强制加载并 tick 结构涉及的区块：无玩家时有些 Paper 配置不会
        // 把 spawn chunk 放进 ticking 列表，中继器/比较器的 scheduled tick
        // 就永远不执行（音符盒的即时方块更新却照常，极易误判）。
        for (int index = 0; index < placed.size(); index++) {
            int[] pos = placed.get(index);
            world.setChunkForceLoaded(pos[0] >> 4, pos[2] >> 4, true);
        }
        getLogger().info("已 force-load 结构涉及区块");
        // 再给每个红石元件一次真实的 neighborChanged：中继器/比较器
        // 只在收到方块更新时才调度自己的 tick，而区块加载/批量放置
        // （尤其是 physics=false 的粘贴）不会替它们做这件事。
        int nudged = 0;
        for (int index = 0; index < repPositions.size(); index++) {
            int[] pos = repPositions.get(index);
            Block block = world.getBlockAt(pos[0], pos[1], pos[2]);
            block.setBlockData(block.getBlockData(), true);
            nudged++;
        }
        for (int index = 0; index < bulbPositions.size(); index++) {
            int[] pos = bulbPositions.get(index);
            Block block = world.getBlockAt(pos[0], pos[1], pos[2]);
            block.setBlockData(block.getBlockData(), true);
            nudged++;
        }
        getLogger().info("已对 " + nudged + " 个红石元件做一次方块更新");

        return count;
    }

    private static void appendNotes(StringBuilder json, List<NoteRec> records) {
        json.append('[');
        for (int index = 0; index < records.size(); index++) {
            NoteRec note = records.get(index);
            if (index > 0) {
                json.append(',');
            }
            json.append("{\"tick\":").append(note.tick)
                    .append(",\"pos\":[").append(note.x).append(',')
                    .append(note.y).append(',').append(note.z).append(']')
                    .append(",\"instrument\":\"").append(note.instrument)
                    .append("\",\"note\":").append(note.note).append('}');
        }
        json.append(']');
    }

    private void finish() {
        if (finished) {
            return;
        }
        finished = true;
        try {
            Bukkit.getServer().getServerTickManager().stopSprinting();
        } catch (Throwable ignored) {
        }
        StringBuilder json = new StringBuilder();
        json.append("{\"notes\":");
        appendNotes(json, notes);
        json.append(",\"note_events\":");
        appendNotes(json, noteEvents);
        json.append(",\"note_events_source\":\"Bukkit.NotePlayEvent.MONITOR\"")
                .append(",\"cancelled_note_events\":").append(cancelledNotes)
                .append(",\"custom_head_events\":").append(customHeads)
                .append(",\"lever_actions\":[");
        for (int i = 0; i < leverActions.size(); i++) {
            LeverAction a = leverActions.get(i);
            if (i > 0) json.append(',');
            json.append("{\"tick\":").append(a.tick)
                    .append(",\"pos\":[").append(a.x).append(',').append(a.y)
                    .append(',').append(a.z).append(']')
                    .append(",\"requested\":").append(a.requested)
                    .append(",\"before\":").append(a.before)
                    .append(",\"after\":").append(a.after)
                    .append(",\"changed\":").append(a.before != null && a.after != null
                            && !a.before.equals(a.after)).append('}');
        }
        json.append("],\"start_tick\":").append(startTick)
                .append(",\"last_tick\":").append(lastTick);
        json.append(",\"repeaters\":[");
        for (int index = 0; index < repPositions.size(); index++) {
            int[] pos = repPositions.get(index);
            if (index > 0) {
                json.append(',');
            }
            World w = Bukkit.getWorlds().get(0);
            json.append("{\"pos\":[").append(pos[0]).append(',')
                    .append(pos[1]).append(',').append(pos[2]).append(']')
                    .append(",\"first_on\":").append(repFirstOn.get(index))
                    .append(",\"last_powered\":")
                    .append(repPowered.get(index))
                    .append(",\"state\":\"")
                    .append(w.getBlockAt(pos[0], pos[1], pos[2])
                            .getBlockData().getAsString())
                    .append("\",\"below\":\"")
                    .append(w.getBlockAt(pos[0], pos[1] - 1, pos[2])
                            .getType().name())
                    .append("\",\"west\":\"")
                    .append(w.getBlockAt(pos[0] - 1, pos[1], pos[2])
                            .getType().name())
                    .append("\",\"east\":\"")
                    .append(w.getBlockAt(pos[0] + 1, pos[1], pos[2])
                            .getType().name())
                    .append("\",\"y\":\"").append(pos[1]).append("\"}")
                    ;
        }
        json.append("],\"rep_trace\":[");
        for (int index = 0; index < repTrace.size(); index++) {
            if (index > 0) {
                json.append(',');
            }
            json.append('"').append(repTrace.get(index)).append('"');
        }
        json.append("],\"bulbs\":[");
        for (int index = 0; index < bulbPositions.size(); index++) {
            int[] pos = bulbPositions.get(index);
            if (index > 0) {
                json.append(',');
            }
            json.append("{\"pos\":[").append(pos[0]).append(',')
                    .append(pos[1]).append(',').append(pos[2]).append("]}");
        }
json.append("],\"bulb_trace\":[");
        for (int index = 0; index < bulbTrace.size(); index++) {
            if (index > 0) {
                json.append(',');
            }
            json.append('"').append(bulbTrace.get(index)).append('"');
        }
        json.append("],\"probe_trace\":[");
        for (int index = 0; index < probeTrace.size(); index++) {
            if (index > 0) {
                json.append(',');
            }
            json.append('"').append(probeTrace.get(index)).append('"');
        }
        json.append("]}");
        try {
            Files.writeString(Paths.get(outPath), json.toString(),
                    StandardCharsets.UTF_8);
        } catch (IOException exception) {
            getLogger().severe("写 result.json 失败：" + exception);
        }
        getLogger().info("采集结束，通电上升沿 " + notes.size()
                + "，NotePlayEvent " + noteEvents.size() + "，取消 " + cancelledNotes
                + "，自定义头颅 " + customHeads + "，拉杆操作 " + leverActions.size() + "，停服");
        Bukkit.shutdown();
    }
}
