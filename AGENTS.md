# AGENTS.md — AI 通用协助部署手册

> 本文件专为各类 AI 助手编写（包括 **Antigravity、Cursor、Claude Code、Windsurf、Trae、Codex** 等可操作终端/文件的 Agent，以及 **ChatGPT、Claude、DeepSeek、豆包、Kimi、Gemini** 等网页对话式 AI）。
> 当用户把本仓库交给你并请求「帮我把家里的新风接入 Home Assistant / Apple 家庭」时，请严格按本手册分步执行，**不要跳过安全清理，也不要重复踩已知协议坑**。

---

## 1. 先向用户确认的 4 个信息（开局必问，降低沟通成本）

在动手前，用最通俗的语言向用户确认：
1. **常电主机环境**：你的 Home Assistant 跑在哪里？（如群晖 NAS Docker、软路由、Mac mini、树莓派、N100 小主机），以及你能怎么往 HA 的 `/config` 目录传文件（SMB 共享目录、SSH、Samba、VS Code 插件或 File Editor）？
2. **当前电脑系统**：你现在用的是 macOS 还是 Windows？（用于提供对应抓包与清理命令）
3. **新风品牌与型号**：墙面新风面板是什么型号？（本仓库默认按 **百朗 Broan `EWP015 / Q-touch DC`** 适配；若是其他品牌/型号，稍后需核对风速与模式枚举）
4. **控制目标**：
   - 只需要接入 **Home Assistant**，还是同时接入 **Apple 家庭（HomeKit）** 和/或 **小爱同学（巴法云 MQTT 桥接）**？
   - 是否需要**每日定时开关 / 倒计时关闭 / 会话离线告警**？
   - 空调和地暖是否已走其他本地方案（如中弘/米家）？**默认只接新风（`include_heaters: false`）；如用户需要博联分房独立地暖，可显式开启 `include_heaters: true`，切勿未经确认重复导入用户已接好的设备！**

> 如果用户使用的是**纯网页对话式 AI（你无法直接执行命令）**，请采用「**一次只给 1 步、附带完整可复制命令、等用户贴回结果再走下一步**」的节奏，避免一次性甩出一大段术语吓跑非技术用户。

---

## 2. 本仓库文件说明

- `custom_components/broadlink_freshair/`：零第三方依赖的 HA 主集成（支持百朗新风与可选分房独立地暖 `climate.py`；已含共用异步锁、瞬断重试、点击即响应/失败回退机制、新风 15 秒轮询 / 地暖单请求 30 秒轮询、4 秒校对、异步读文件防阻塞）。
- `addons/bemfa_bridge/`：可选的零第三方依赖纯异步 MQTT 3.1.1 小爱同学桥接集成（放在 `addons/` 以保持 HACS 单集成规范，使用时复制到 `/config/custom_components/bemfa_bridge/`）。
- `examples/mitm_capture_helper.py`：专用 `mitmproxy` 过滤脚本，只解密 `*.ibroadlink.com`，自动提取并生成 `broadlink_freshair_session.json`。
- `examples/broadlink_freshair_session.example.json`：会话文件结构示例。
- `examples/configuration.example.yaml`：`configuration.yaml` 接入片段（含 `broadlink_freshair` 与可选 `bemfa_bridge` 示例）。
- `examples/automations.example.yaml`：离线告警 + 每日定时开关 + 单次倒计时关闭自动化模板。
- `docs/CAPTURE_GUIDE.md`：抓包与强制安全清理 SOP。
- `docs/XIAOAI_BEMFA_GUIDE.md`：巴法云 MQTT 接入小爱同学完整分步教程（含 4 档风速协议说明与映射调整方法）。

---

## 3. 标准执行流程（7 步闭环）

### Step 1：临时抓包提取会话（仅在用户电脑端执行）
- 优先使用 `examples/mitm_capture_helper.py`，且**务必携带** `--ignore-hosts '^(?!.*ibroadlink\.com).+$'`，避免拦截微信聊天、苹果、谷歌等无关 HTTPS 流量。
- 指导用户在电脑版微信打开「全屋智控」小程序并点进新风页，确认生成 `broadlink_freshair_session.json`。
- **绝对安全红线**：
  1. 抓包一成功，**立刻**停掉 `mitmdump`、关闭系统代理、从系统钥匙串/证书库**彻底删除临时 `mitmproxy` 根证书**，并向用户验证代理已关闭、证书已移除。
  2. **绝不**在对话、日志、文档或 Git 提交中打印或保留用户的 `loginsession`、`cookie`、`aeskeyToken`、`userid` 等私密字段。

### Step 2：核对用户的风速与模式枚举（防型号差异）
- 本仓库 `custom_components/broadlink_freshair/const.py` 默认适配百朗 `Q-touch DC`：
  - 5 档风速：`ORDERED_SPEEDS = [2, 7, 3, 8, 4]`（低=`2` / 中低=`7` / 中=`3` / 中高=`8` / 高=`4`——注意非递增，勿按数字排序！）
  - 4 种模式：`FAN`（新风）、`SMART`（智能）、`QUITE`（睡眠）、`COOL`（凉风）
- 如用户是其他品牌/型号新风，先用一次只读 `DiscoverAppliancesRequest` / `ReportStateRequest` 查看该设备的 `legalValue` 或实测小程序切换后的 `fanSpeed` / `mode` 值，再相应调整 `const.py` 和 `switch.py`。

### Step 3：部署集成与配置到 Home Assistant
1. 复制 `custom_components/broadlink_freshair/` 到 HA 的 `/config/custom_components/broadlink_freshair/`。
2. 复制生成的 `broadlink_freshair_session.json` 到 HA 的 `/config/broadlink_freshair_session.json`。
3. 在 HA 的 `/config/configuration.yaml` 中添加：
   ```yaml
   broadlink_freshair: {}
   # 若用户同时需要博联分房独立地暖，改为：
   # broadlink_freshair:
   #   include_heaters: true
   ```
4. 做一次配置语法检查（`check_config`），然后重启 Home Assistant。

### Step 4：验证核心实体与运行日志
重启后核对以下实体全部正常在线且 `home-assistant.log` **无 `broadlink_freshair` 报错或警告**：
- 主风扇：`fan.ke_ting_xin_feng`（或按用户设备名生成的 `fan.*`）
- 4 个模式开关：`switch.xin_feng_{xin_feng,zhi_neng,shui_mian,liang_feng}_mo_shi`
- 模式选择器：`select.ke_ting_xin_feng_mo_shi`
- 5 个传感器：PM2.5、室内温度、室外进风温度、室内湿度、故障状态（注意：新风**关机**时硬件停测，PM2.5 为 `unknown` 属正常现象！）
- （如启用了 `include_heaters: true`）各房间地暖实体：`climate.*`（检查实时室温、目标温度与 `available` 状态是否正常）

### Step 5：接入 Apple 家庭（HomeKit）的正确姿势
- **严禁直接篡改运行中的 HA `.storage/*` 文件**，请通过 HA UI（`设置 → 设备与服务 → HomeKit Bridge → 配置`）或 HA WebSocket API 操作。
- 如用户已有 HomeKit 主桥（白名单 `Include` 模式），务必**先保留原有全部实体再追加**以下 5 个实体（切勿覆盖丢失用户原有房间排版）：
  1. `fan.ke_ting_xin_feng`
  2. `switch.xin_feng_xin_feng_mo_shi`
  3. `switch.xin_feng_zhi_neng_mo_shi`
  4. `switch.xin_feng_shui_mian_mo_shi`
  5. `switch.xin_feng_liang_feng_mo_shi`
- **提示用户**：在 Apple「家庭」App 里，建议让主风扇和 4 个模式开关**保持独立磁贴**（不要合并为单个总磁贴，否则点击组合磁贴“打开”时会同时点亮 4 种模式开关）。

### Step 6：按需配置定时开关、倒计时与离线告警
- 按 `examples/automations.example.yaml` 顶部注释创建 4 个辅助元素（`input_boolean` + 2 个仅时间的 `input_datetime` + 勾选重启恢复的 `timer`）并导入 3 条自动化。
- 提醒用户把离线告警里的通知动作替换成自己的推送渠道（如 HA App `notify.mobile_app_*`、Bark、企业微信或飞书）。

### Step 7：（可选）接入小爱同学语音控制（巴法云 MQTT）
如用户需要通过家里的小爱音箱 / 中控屏语音控制新风，严格按 `docs/XIAOAI_BEMFA_GUIDE.md` 执行：
1. **切勿安装社区老版 `larry-wong/bemfa`**（在 HA 2024+ 存在 `StrEnum` 移除和 `paho-mqtt` 依赖冲突），直接使用本仓库零依赖的 `addons/bemfa_bridge/` 复制到 `/config/custom_components/bemfa_bridge/`。
2. 指导用户在巴法云 **MQTT 设备云（`mqtt.bemfa.com:9501`）** 创建 5 个主题（`freshair003` + `freshairstd006` / `freshairsmart006` / `freshairsleep006` / `freshaircool006`）并设置**不含数字和标点**的中文昵称；如用户同一巴法账号已有其他 TCP 设备云（`8344`）设备，MQTT 通道与之完全隔离，切勿改动用户原有 TCP 主题。
3. **隐私红线**：将用户 32 位巴法私钥写入 `/config/secrets.yaml`（`bemfa_uid`），在 `configuration.yaml` 用 `!secret bemfa_uid` 引用，**绝不**在对话、日志或 Git 提交中打印明文私钥。
4. 重启 HA 后验证 `binary_sensor.ba_fa_xiao_ai_qiao_jie_zhuang_tai` 为 `on`、巴法云 5 个 MQTT 主题全部显示在线且日志 0 报错，并提醒用户在手机 **米家 App → 我的 → 其他平台设备 → 巴法 → 同步设备**。
5. **提前向用户说明 4 档限制**：HA 与 Apple 家庭保留完整 5 档风速，但巴法云 `003` 风扇协议对接米家上限为 4 档（`on#1`~`on#4`），默认映射 `低(20%)/中(60%)/中高(80%)/高(100%)`；如用户更常用「中低」，帮其按需调整 `BEMFA_SPEED_TO_PCT` 与 `_pct_to_bemfa_speed`。

---

## 4. 已踩过的 6 个硬核大坑（AI 改代码时切勿破坏！）

1. **`SetModeRequest` 必须传 `"deviceType": "AIR_CONDITION"`**：即便设备本身是 `AIR_FRESHER`，博联 `houseproxy` 协议切模式时传 `AIR_FRESHER` 会报错，必须固定传 `AIR_CONDITION`（见 `api.py`）。
2. **睡眠模式拼写是 `QUITE` 而非 `QUIET`**：这是博联/厂商侧的真实拼写错误，切勿“顺手纠错”改成 `QUIET`，否则切睡眠模式会直接失效！
3. **不要把 `preset_modes` 直接挂回 `FanEntity` 给 HomeKit 桥接**：HA HomeKit 桥会把 `FanEntity.preset_modes` 暴露成无 `ConfiguredName` 的子服务开关，iOS Apple 家庭会忽略子服务名并把 5 个按钮全都显示成「客厅新风」，且关机时预设开关仍亮着。保持 `FanEntity` 无 `preset_modes` + 4 个独立命名 `SwitchEntity` 是最优解。
4. **必须保留 `asyncio.Lock` 串行队列 + `switch.py` 幂等判断**：HomeKit 批量关闭房间/组合磁贴会在同一毫秒并发下发多个 `turn_off`，不加锁和幂等检查会把博联工程网关打崩并报 `TargetConnectivityUnstableError`。
5. **保持异步读文件与 `@callback` 线程安全**：`api.py` 通过 `executor` 读 `broadlink_freshair_session.json`；`coordinator.py` 的 `async_call_later` 回调必须带 `@callback` 装饰器，否则 HA 会报事件循环阻塞或跨线程 `RuntimeError`。
6. **分房地暖与后续空调扩展**：分房独立地暖（`HEATER`）已内置在 `climate.py` 中，通过 `include_heaters: true` 一键开启（`BroadLinkHeatersCoordinator` 单次 `DiscoverAppliancesRequest` 30 秒轮询全屋地暖，并与新风共用同一个 `asyncio.Lock`）。如果用户未来还想扩展同一网关下的空调（`AIR_CONDITION`），请先确认各房间面板 `connectivity` 是否为 `REACHABLE` 再按同一套架构扩展。
