# BroadLink Fresh Air for Home Assistant (`broadlink_freshair`)

> 零硬件成本（¥0）逆向精装房开发商预装的**博联（BroadLink）地产工程版全屋智能**，将**百朗新风（Broan `EWP015 / Q-touch DC`）**与可选的**全屋分房独立地暖（`HEATER`）**接入 **Home Assistant**、**Apple 家庭（HomeKit / Siri）**与 **小爱同学（巴法云 MQTT 桥接）**，支持 HA/Apple 家庭完整 5 档风速、小爱 4 档语音调速、4 种模式、分房 `16–35°C` 独立地暖控温、实时空气传感、每日定时开关、单次倒计时关闭与毫秒级界面即时响应。

---

## 一、项目背景与初衷

很多精装交付楼盘（例如招商蛇口等地产精装项目）原厂预装了一套**博联（BroadLink）工程版全屋智能系统**：
- 弱电箱内配有一台博联无线中枢网关（网口 + Type-C 供电，常见如 `IC.IHG2` 体系），无线对接各房间温控面板；
- 手机端通常只能通过微信小程序 **「全屋智控」** 来控制全屋的 **空调、地暖、新风**（本项目实测新风主机为 **百朗 Broan `EWP015 / Q-touch DC`**）。

**为什么做了这个项目？**
- 家里已经通过**中弘（`lemesh`）网关模块**把**空调和地暖**接入了米家本地中枢，纯局域网控制、响应极快且极其稳定；
- 但如果想把**新风**也一起接入，中弘还需要再单独加购一块百朗新风模块，费用不便宜（¥500+）；
- 既然开发商预装的博联微信小程序本来就能控新风，干脆直接**逆向博联云端 `houseproxy`（DuerOS ConnectedHome）接口**，0 元把新风接入 Home Assistant，再桥接到 Apple 家庭。

**适用范围与扩展性：**
- **默认只接入新风**（`include_heaters: false`），完全不碰你原有的中弘空调/地暖，零冲突；
- **内置可选「分房独立地暖」支持（`include_heaters: true`）**：不少中弘地暖模块只暴露一个全屋总开关/中枢，而博联地产网关下天然挂着**每个房间独立的 `HEATER` 地暖温控器**。开启 `include_heaters: true` 后，本集成会自动发现并生成各房间的标准 HA `climate` 实体（独立开关、实时室温、`16–35°C` 调温，可直连 Apple 家庭）；
- 如你家里未装中弘模块、还想把空调（`AIR_CONDITION`）一并接入，也可按同一套 `BroadLinkFreshAirClient` 架构继续扩展或参考文末开源先例。

---

## 二、已实现能力 & 后续规划

### 已实现（Home Assistant + Apple 家庭 + 小爱同学）
- **核心控制**：
  - 独立纯净风扇实体 `fan.ke_ting_xin_feng`：开关 + **5 档风速**（`低 / 中低 / 中 / 中高 / 高`），关机状态下直接开机默认进入「新风」模式。
  - **Apple 家庭（HomeKit）深度适配**：单独生成 4 个清晰中文命名模式开关（`新风-新风模式` / `新风-智能模式` / `新风-睡眠模式` / `新风-凉风模式`），彻底解决 iOS「家庭」App 把风扇子模式全显示成同名开关且关机不熄灭的顽疾；关闭「智能/睡眠/凉风」自动回落默认「新风」，关闭「新风-新风模式」直接关机。
  - **小爱同学语音控制（开箱即用，零依赖）**：内置纯异步 MQTT 3.1.1 桥接插件 `addons/bemfa_bridge/`，通过**巴法云 MQTT 设备云（`mqtt.bemfa.com:9501`）**直接对接小爱同学，支持语音开关、**1~4 档调速**与 **4 种模式切换**，并自动双向同步状态（详见 [docs/XIAOAI_BEMFA_GUIDE.md](./docs/XIAOAI_BEMFA_GUIDE.md)）。
    - **关于 4 档风速的特别说明**：百朗新风本体在 **HA 与 Apple 家庭中均为完整 5 档**（`20% 低 / 40% 中低 / 60% 中 / 80% 中高 / 100% 高`）；但**巴法云 `003` 风扇对接米家/小爱的协议上限为 4 档**（仅支持 `on#1` ~ `on#4`，喊“五档”不会下发 `on#5`）。默认映射为 `1档=低(20%) / 2档=中(60%) / 3档=中高(80%) / 4档=高(100%)`（跳过 40% 中低），如需改为 `低/中低/中/高` 可在代码中改 4 行配置自行调整。
  - 配套 `select` 模式实体（便于自定义前端卡片渲染模式胶囊）与 **5 个传感器**：`PM2.5`、`室内温度`、`室外进风温度`、`室内湿度`、`故障状态`。
  - **可选分房独立地暖温控（`include_heaters: true`）**：复用同一份会话文件与串行队列锁，单次 `DiscoverAppliancesRequest` 30 秒同步全屋所有在线 `HEATER` 地暖（例如客厅/主卧/次卧/书房），生成标准 HA `climate.*` 温控实体（`OFF / HEAT`、实时室温、`16–35°C` 步进 `1°C`、加热/恒温状态判断、乐观即时反馈 + 失败回滚），可直接桥接进 Apple 家庭。
- **体验与稳定性优化（零依赖纯 Python）**：
  - **点击秒响应（无卡顿 UI）**：针对博联云端回包慢（0.3s–4.8s 波动）的痛点，点击开关/切模式/调档时**界面先在 ~30ms 内立刻切换**，后台再异步发指令给云端确认；如果云端执行失败再自动弹回原状态，二段切模式也无闪烁。
  - **15 秒高频轮询 + 4 秒动作后校对 + 防覆写保护**：墙面物理面板操作十几秒即可同步到手机；开机后 4 秒自动补查硬件状态与 PM2.5。
  - **并发串行锁 + 幂等防撞车 + 瞬断自动重试**：彻底杜绝 HomeKit 批量关闭房间/组合磁贴时把博联工程网关打崩报 `TargetConnectivityUnstableError`。
  - **会话热更新 + 离线告警**：凭证独立存于 `/config/broadlink_freshair_session.json`，过期后覆盖即可生效无需重启 HA；附带连续离线 15 分钟告警自动化。
- **完整定时能力（弥补小程序无定时开机）**：
  - 附带 **每日定时开/关**（面板随时改时间）+ **单次倒计时自动关闭**（`30分 / 1小时 / 2小时 / 4小时`，关机时启动自动开机并到点关机），可与 Apple 家庭「离家/回家定位自动化」互补配合。

### 后续备选路线
- **纯本地无云端备选路线**：若未来博联云端停服或会话频繁过期，可使用约 ¥60 的 **RS485 转 Wi-Fi / 网口串口服务器**（如汉枫 `Elfin-EW11A` / `Elfin-EE11`）接百朗 `Q-touch DC` / 主机控制盒的 RS485 `A/B` 端子，以 Modbus TCP 彻底本地化直连 HA。

---

## 三、前置必要条件 & 能不能接入米家？

### 必要条件（先看清再动手）
1. **家里必须有一台 24 小时不关机的主机**来运行 Home Assistant（例如：**群晖/威联通 NAS、软路由、Mac mini、树莓派、N100 小主机或闲置旧笔记本**均可）。
2. **一台能运行电脑版微信的电脑**（macOS 或 Windows），用于完成一次性的 3 分钟临时抓包。
3. **诚实说明局限**：本方案走的是博联云端接口（免费），虽然手机界面已优化到 ~30ms 瞬间响应，但**物理风机起风仍有 1–2 秒云端中转延迟**，且博联登录会话可能隔数周/数月过期需重抓一次（已配离线告警兜底）。

### 能不能接入米家？（超直白对比）

| 方案 | 成本 | 能不能进米家 App 首页 | 能不能小爱语音控制 | 说明与建议 |
| :--- | :---: | :---: | :---: | :--- |
| **1. 本项目纯软件（HA + Apple 家庭）** | **¥0** | ❌ 不行 | ❌（用 Siri 语音） | 博联地产专供版无法绑定米家云，且米家不支持把 HA 实体反向生成米家 App 设备卡片。用 iPhone / HomePod 的家庭最推荐此方案。 |
| **2. 在 HA 里做米家 ↔ 新风双向联动** | **¥0** | ❌（入口在 HA / Apple 家庭） | ✅ 可用米家物理开关/传感器触发 | 只要把米家接入 HA（官方 `Xiaomi Home`），墙面米家离家键、人在传感器、温湿度计都能 100% 联动控制新风。 |
| **3. HA → 巴法云 → 小爱同学（本项目已内置）** | **¥0** | ❌（仅在「其他平台设备→巴法」） | ✅ 支持小爱直接语音控制（1~4 档风速 + 4 模式） | 已内置零依赖 `addons/bemfa_bridge/` 桥接插件，详见 [docs/XIAOAI_BEMFA_GUIDE.md](./docs/XIAOAI_BEMFA_GUIDE.md)；家里小爱音箱/中控屏全家都能喊，但不会出现在米家首页，也不能共享给家人手机米家 App。 |
| **4. 买中弘百朗新风硬件模块** | **¥500+** | ✅ 原生进米家 App + 本地米家中枢 | ✅ 原生支持 | 想要真正出现在米家 App 首页且纯本地零折腾，只能走硬件网关方案。 |

---

## 四、🔥 怎么用 AI 帮你一键实现（零基础极简教程）

不同人平时用的 AI 工具不一样，本项目专门写了 **`AGENTS.md`（AI 通用操作手册）** 和 **自动过滤抓包脚本 `examples/mitm_capture_helper.py`**，**把折腾门槛降到最低**。按你手头的 AI 类型直接复制对应提示词即可：

### 场景 A：你用的是能操作电脑/文件的 AI 编程助手（最省事，几乎全自动）
适用工具：**Antigravity、Cursor、Claude Code、Windsurf、Trae、OpenAI Codex、Gemini CLI** 等。

1. 先把本仓库下载到电脑（或直接让 AI 帮你 `git clone`）：
   ```bash
   git clone https://github.com/tigerrrr2020/broadlink-freshair-ha.git
   ```
2. 用你的 AI 工具打开该目录，直接复制下面这段话发给它：

```text
请先完整阅读本仓库的 AGENTS.md、docs/CAPTURE_GUIDE.md 和 docs/XIAOAI_BEMFA_GUIDE.md。
我想把家里开发商装的博联「全屋智控」微信小程序里的新风接入我的 Home Assistant、Apple 家庭（HomeKit）和小爱同学（不需要小爱就删掉这几个字）。

我的环境信息如下（不懂的留空，你可以一步步问我）：
- 我当前电脑系统：macOS / Windows（改成你的系统）
- 我的 Home Assistant 运行在：群晖 NAS / 软路由 / 小主机，局域网地址是 http://192.168.x.x:8123
- 我往 HA 传文件的方式：SMB 共享 / SSH / 网页 File Editor（改成你的方式）
- 我家里空调和地暖：【只需要接新风 / 还要一起开启分房独立地暖（include_heaters: true）】

请你严格按照 AGENTS.md 的步骤带我操作：
1. 先帮我准备好只拦截 ibroadlink.com 的临时 mitmproxy 抓包命令，等我打开电脑微信「全屋智控」小程序后自动生成 broadlink_freshair_session.json；
2. 抓包一成功，立刻帮我关闭系统代理、彻底删除临时 mitmproxy 根证书并验证清理干净；
3. 核对我家新风的风速档位和模式枚举是否和 const.py 一致，不一致就帮我调整；
4. 帮我把集成和会话文件部署到 HA，重启验证 0 报错；
5. 指导我安全接入 Apple 家庭（不破坏现有 HomeKit 房间）和配置每日定时/倒计时关闭；
6. （如需小爱同学）按 docs/XIAOAI_BEMFA_GUIDE.md 帮我部署 addons/bemfa_bridge 并把巴法私钥安全写入 secrets.yaml。
全程注意绝对不要在对话或日志里打印我的敏感 Token/Cookie/巴法私钥。
```

---

### 场景 B：你用的是网页版 / App 对话式 AI（无需装 IDE）
适用工具：**ChatGPT、Claude、DeepSeek、豆包、Kimi、Gemini 网页版 / App** 等。

网页版 AI 不能直接敲你电脑的命令，但可以让它当你的**一对一私人教练**（一步一步给命令，报错直接截图/贴文字给它）。直接把下面这段话发给 AI：

```text
我想参考这个 GitHub 开源项目把家里精装房的博联微信小程序「全屋智控」里的新风接入 Home Assistant、Apple 家庭和小爱同学（不需要小爱就删掉这几个字）：
https://github.com/tigerrrr2020/broadlink-freshair-ha

请你先读取这个仓库的 README.md、AGENTS.md、docs/CAPTURE_GUIDE.md 和 docs/XIAOAI_BEMFA_GUIDE.md（如果你无法直接访问 GitHub，告诉我，我把 AGENTS.md 的文字粘贴给你）。

我不是专业程序员，请你用最简单的大白话一步一步带我做：
- 每次只给我【当前这 1 步】要执行的命令或点击位置，等我把结果发给你，你再给下一步；
- 我的电脑是：macOS / Windows；
- 我的 Home Assistant 装在：群晖 NAS / 树莓派 / 软路由（填你的情况）；
- 抓完包之后务必提醒并核验我关闭系统代理和删除临时证书；
- 涉及隐私凭证（loginsession / cookie / 巴法私钥）时提醒我不要发到公开网络。
现在请从第 1 步开始引导我吧！
```

> **小技巧**：如果某些国内网页版 AI 无法直接打开 GitHub 链接，直接在浏览器点开本仓库里的 [AGENTS.md](./AGENTS.md) 点击右上角「Copy raw file」，全文粘贴发给 AI 即可，效果完全一样！

---

## 五、手动安装与配置简明步骤

如果你习惯自己动手，只需 4~5 步：

1. **抓包生成会话文件**：参照 [docs/CAPTURE_GUIDE.md](./docs/CAPTURE_GUIDE.md) 运行 `examples/mitm_capture_helper.py`，自动生成 `broadlink_freshair_session.json`，并**立刻关闭代理、删除临时证书**。
2. **安装集成**（任选其一）：
   - **手动安装**：将 `custom_components/broadlink_freshair` 整个文件夹复制到 HA 的 `/config/custom_components/` 下。
   - **HACS 安装**：在 HACS → 自定义存储库添加 `https://github.com/tigerrrr2020/broadlink-freshair-ha`（类别选 `Integration`），下载安装。
3. **放入会话文件并启用**：
   - 将你的 `broadlink_freshair_session.json` 放入 `/config/broadlink_freshair_session.json`。
   - 在 `/config/configuration.yaml` 中加入：
     ```yaml
     # 默认仅接入新风
     broadlink_freshair: {}

     # 如需同时自动发现并接入博联分房独立地暖（climate 实体），改为：
     # broadlink_freshair:
     #   include_heaters: true
     ```
   - 重启 Home Assistant。
4. **接入 Apple 家庭（HomeKit）与定时**：
   - 在 HA 的 `HomeKit Bridge`（建议使用白名单 `Include` 模式）勾选 `fan.ke_ting_xin_feng` 及 4 个 `switch.xin_feng_*_mo_shi` 开关；若启用了 `include_heaters: true`，也可以一并勾选生成的各房间 `climate.*_di_nuan` 地暖温控器。
   - **Apple 家庭使用建议**：让主风扇和 4 个模式开关保持独立磁贴，不要合并成一个磁贴（避免点开组合磁贴时同时开启全部 4 种模式）。
   - 定时开/关、倒计时关闭与离线告警模板见 [examples/automations.example.yaml](./examples/automations.example.yaml)。
5. **（可选）接入小爱同学语音控制**：
   - 按 [docs/XIAOAI_BEMFA_GUIDE.md](./docs/XIAOAI_BEMFA_GUIDE.md) 的 5 步教程，在巴法云 **MQTT 设备云** 新建 5 个主题（`freshair003` + 4 个 `006` 模式开关），将 `addons/bemfa_bridge/` 复制到 `/config/custom_components/bemfa_bridge/`，把巴法私钥存入 `secrets.yaml`，重启 HA 后在手机 **米家 App → 其他平台设备 → 巴法 → 同步设备** 即可语音控制（注意：受巴法 `003` 风扇协议上限限制，小爱支持 1~4 档风速，HA/Apple 家庭保持完整 5 档）。

---

## 六、实测踩坑速查（为何代码里这样写）

1. **`SetModeRequest` 必须传 `"deviceType": "AIR_CONDITION"`**：即便设备类型为 `AIR_FRESHER`，博联 `houseproxy` 切模式仍要求传 `AIR_CONDITION`。
2. **睡眠模式拼写是 `QUITE` 而非 `QUIET`**：厂商接口原样如此，切勿修改。
3. **百朗 `Q-touch DC` 5 档风速值不是递增的 1~5**：墙面物理面板实测真实顺序为 **`(2, 7, 3, 8, 4)`**，分别对应 `低(2) / 中低(7) / 中(3) / 中高(8) / 高(4)`（因为 DuerOS 协议保留了 `2/3/4` 作为传统低/中/高三档，后来把 `7/8` 分别补给中低/中高，按数字大小排会错位！）。
4. **关机后 PM2.5 为 `unknown` 是正常硬件行为**：风机停转时内部激光传感器停测，博联接口不再返回 `pm25` 字段；开机几秒后自动恢复。
5. **Apple 家庭子服务同名坑**：直接用 `FanEntity.preset_modes` 会让 iOS 家庭出现 5 个全叫「客厅新风」的开关；拆成 1 个纯净 `Fan` + 4 个独立中文 `Switch` 体验最好。
6. **并发撞车报错 `TargetConnectivityUnstableError`**：已通过 `asyncio.Lock` 串行队列 + 幂等判断 + 自动重试根治。
7. **小爱同学风速为何只有 4 档 & 为何不用老版 HACS `bemfa` 插件**：
   - 巴法云 `003` 风扇对接米家的官方协议上限为 4 档（`on#1` ~ `on#4`），不是集成漏配；HA 和 Apple 家庭依然保留完整 5 档，小爱默认映射为 `低(20%) / 中(60%) / 中高(80%) / 高(100%)`（可按文档自行调整为 `低/中低/中/高`）。
   - 社区老版 `larry-wong/bemfa` 在 HA 2024+ 因 `StrEnum` 移除和 `paho-mqtt` 依赖冲突容易报错；本仓库 `addons/bemfa_bridge/` 为零依赖纯异步 MQTT 3.1.1 客户端，并通过 `{topic}/up` 上报状态彻底避免指令回环。
8. **分房地暖轮询与限流设计**：
   - 相比逐个房间发 N 次 `ReportStateRequest`，`BroadLinkHeatersCoordinator` 利用 `DiscoverAppliancesRequest` 一次拉回全屋所有 `HEATER` 的开关、室温、设定温度与在线状态（每 30 秒 1 次请求），并与新风共用同一个 `asyncio.Lock` 串行队列，避免多房间并发控制把工程网关打崩；温度上下限自动解析云端 `legalValue`（常见 `[16,35]`）。

---

## 七、致谢与免责声明

- **致谢**：本项目抓包思路与博联 `houseproxy / DuerOS` 协议分析受开源项目 [SUNBinzhi/broadlink-ihg2-to-homekit](https://github.com/SUNBinzhi/broadlink-ihg2-to-homekit) 启发，特此感谢！若你需要接入同一博联体系下的灯光、窗帘、全屋空调与地暖，也非常推荐参考该项目。
- **隐私与免责**：本仓库不含任何真实账号、Cookie、Token 或设备 ID；仅供个人家庭局域网自用与技术学习交流，请勿用于任何商业用途或传播个人登录凭证。本项目按 [MIT License](./LICENSE) 开源。
