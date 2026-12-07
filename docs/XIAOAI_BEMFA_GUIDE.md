# 接入小爱同学语音控制指南（巴法云 MQTT 桥接）

> 零硬件成本（¥0），通过本仓库自带的轻量级零依赖插件 `addons/bemfa_bridge`，把 Home Assistant 里的百朗新风接入**巴法云 MQTT 设备云**，实现家里所有小爱音箱 / 智能中控屏直接语音开关、调风速、切模式。

---

## 一、工作原理与特点

```text
小爱音箱 / 智能中控屏
  ↕ 语音控制
米家云（其他平台设备 → 巴法）
  ↕ 云云对接
巴法云 MQTT 设备云（mqtt.bemfa.com:9501）
  ↕ 长连接双向同步（使用 /up 后缀上报状态，防回环）
Home Assistant（bemfa_bridge → broadlink_freshair）
  ↕
百朗新风主机
```

### 为什么不用 HACS 上老版 `bemfa` 插件？
- 社区常见的老版 HACS 插件（如 `larry-wong/bemfa`）在 Home Assistant 2024+ 版本中容易因为移除 `homeassistant.backports.enum.StrEnum` 以及旧版 `paho-mqtt` 依赖冲突导致无法加载。
- 巴法官方的 `BeHome` 集成方向相反（用于把巴法设备导入 HA，而非把 HA 实体暴露给小爱）。
- 因此本仓库自带了**纯 Python 异步零依赖插件 `addons/bemfa_bridge/`**：
  - 不依赖 `paho-mqtt` 或任何第三方 pip 包，复制即用；
  - 纯 `asyncio` MQTT 3.1.1 客户端，自动断线重连（指数退避 `2s → 30s`）、心跳保活；
  - 向巴法上报 HA 状态时使用 `{topic}/up` 后缀（仅更新云端状态、不回弹为控制指令），并内置去重，避免新风 15 秒轮询刷屏；
  - 自带连接状态实体 `binary_sensor.ba_fa_xiao_ai_qiao_jie_zhuang_tai`，方便在面板查看在线状态；
  - 独立运行在 **MQTT 设备云（`9501` 端口）**，如果你的同一巴法云账号里同时有其他设备跑在 **TCP 设备云（`8344` 端口）**，两边端口和协议完全隔离、互不冲突。

---

## 二、重要说明：为什么小爱风速只有 4 档？

> **先说结论：不是漏配，是巴法云「风扇（`003`）」对接米家的协议硬上限。**

- **Home Assistant 与 Apple 家庭**：依然保留百朗新风完整的 **5 档风速**（`20% 低 / 40% 中低 / 60% 中 / 80% 中高 / 100% 高`）。
- **小爱同学（巴法云 `003` 风扇）**：巴法云官方文档对 `003` 风扇设备写死了仅支持 **1~4 档**（消息格式为 `on#1`、`on#2`、`on#3`、`on#4`），米家侧虚拟风扇卡片也只有 4 个档位，对风扇喊“五档”小爱不会下发 `on#5`。

### 默认 4 档映射关系

在 `addons/bemfa_bridge/__init__.py` 中，默认将小爱 1~4 档映射为最常用的 4 个档位（跳过 `40% 中低`）：

| 小爱语音指令 | 巴法消息 | 百朗新风实际风速 | 备注 |
| :--- | :---: | :---: | :--- |
| 调到 **1 档** | `on#1` | `20%`（**低**） | 静音日常换气 |
| 调到 **2 档** | `on#2` | `60%`（**中**） | 标准换气（若在 HA 调至 `40% 中低`，回传显示归入 2 档） |
| 调到 **3 档** | `on#3` | `80%`（**中高**） | 快速换气 |
| 调到 **4 档** | `on#4` | `100%`（**高**） | 最大风量强力净化 |

### 想换一套 4 档组合怎么办？
如果你平时更常用「**中低**」而很少用「**中高**」，只需修改 `custom_components/bemfa_bridge/__init__.py` 里的 `BEMFA_SPEED_TO_PCT` 与 `_pct_to_bemfa_speed`：

```python
# 示例：改成 低(20%) / 中低(40%) / 中(60%) / 高(100%)
BEMFA_SPEED_TO_PCT = {
    1: 20,   # 低
    2: 40,   # 中低
    3: 60,   # 中
    4: 100,  # 高
}
```

并将 `_pct_to_bemfa_speed` 的分段阈值相应改为 `<= 25 -> 1`、`<= 45 -> 2`、`<= 75 -> 3`、其余 `-> 4`，重启 HA 即可。

> **为什么不改用巴法 `005`（空调类型）换取 5 档风速？**
> 巴法 `005` 空调虽然支持 1~5 档风速，但小爱会把它识别成一台空调——以后对音箱喊「关闭客厅空调」时，很容易把新风一并关掉，体验得不偿失。如果确实想语音调用被跳过的那一档，更推荐额外加 1 个 `006` 开关或用「小爱训练」。

---

## 三、完整配置步骤（5 步上手）

> **前提**：你已按主文档 [README.md](../README.md) 完成 `broadlink_freshair` 安装，且 HA 里已有 `fan.ke_ting_xin_feng` 及 4 个模式开关。

### Step 1：登录巴法云并获取私钥
1. 浏览器打开巴法云控制台：[https://cloud.bemfa.com/](https://cloud.bemfa.com/) 并注册/登录（建议先微信扫码再绑定手机号）。
2. 在控制台左上角点击查看并复制你的 **32 位私钥（UID）**。
   > **安全提醒**：私钥相当于你的巴法云控制密码，**只能保存在本地 HA 的 `secrets.yaml` 里**，切勿直接明文写进公开脚本、截图或上传到 GitHub。

### Step 2：在「MQTT 设备云」创建 5 个主题
1. 在巴法云控制台左侧切换到 **MQTT 设备云**（注意：选 **MQTT 设备云 `9501`**，不要选 TCP 设备云）。
2. 新建以下 5 个主题，并逐一修改**中文昵称**（昵称就是你之后对小爱喊的名字）：

| 主题名（必填，末尾数字不可改） | 类型后缀说明 | 推荐昵称（小爱语音名） | 对应的 HA 实体 |
| :--- | :---: | :--- | :--- |
| `freshair003` | `003` = 风扇（支持开关 + 1~4 档） | **客厅新风** | `fan.ke_ting_xin_feng` |
| `freshairstd006` | `006` = 开关 | **新风标准模式** | `switch.xin_feng_xin_feng_mo_shi` |
| `freshairsmart006` | `006` = 开关 | **新风智能模式** | `switch.xin_feng_zhi_neng_mo_shi` |
| `freshairsleep006` | `006` = 开关 | **新风睡眠模式** | `switch.xin_feng_shui_mian_mo_shi` |
| `freshaircool006` | `006` = 开关 | **新风凉风模式** | `switch.xin_feng_liang_feng_mo_shi` |

> **避坑提示**：
> - 主题名末尾的 **`003` / `006`** 决定巴法云把它同步成什么类型的米家设备，不能改成其他数字；
> - **中文昵称里不要包含阿拉伯数字、横杠、标点或特殊符号**（例如不要写成 `新风-智能模式`），否则小爱同学可能识别不到。

### Step 3：复制桥接插件到 Home Assistant
将本仓库中的 `addons/bemfa_bridge/` 整个目录复制到 Home Assistant 配置目录下的 `custom_components/` 中：

```text
/config/custom_components/bemfa_bridge/
├── __init__.py
├── binary_sensor.py
├── manifest.json
└── mqtt_client.py
```

> 说明：之所以放在仓库的 `addons/` 而不是根目录 `custom_components/`，是为了保证 HACS 规范（单个 HACS 仓库的 `custom_components/` 下只允许放 1 个主集成）。

### Step 4：写入私钥与配置并重启 HA
1. 打开 `/config/secrets.yaml`（没有就新建），添加一行你的巴法私钥：
   ```yaml
   bemfa_uid: "替换为你的32位巴法云私钥"
   ```
2. 打开 `/config/configuration.yaml`，追加以下配置（如果你的新风实体名不同，替换成你 HA 里的实际 `entity_id`）：
   ```yaml
   bemfa_bridge:
     uid: !secret bemfa_uid
     host: mqtt.bemfa.com
     port: 9501
     publish_suffix: "/up"
     devices:
       - topic: freshair003
         entity_id: fan.ke_ting_xin_feng
         type: fan
       - topic: freshairstd006
         entity_id: switch.xin_feng_xin_feng_mo_shi
         type: switch
       - topic: freshairsmart006
         entity_id: switch.xin_feng_zhi_neng_mo_shi
         type: switch
       - topic: freshairsleep006
         entity_id: switch.xin_feng_shui_mian_mo_shi
         type: switch
       - topic: freshaircool006
         entity_id: switch.xin_feng_liang_feng_mo_shi
         type: switch
   ```
3. 在 HA 中重启 Home Assistant（注：首次新增 `custom_components/bemfa_bridge` 目录后，重启前做配置检查可能会提示一次 `Integration 'bemfa_bridge' not found`，属 HA 正常机制，直接重启即可加载）。

### Step 5：验证在线并同步到米家 / 小爱
1. **检查 HA 与巴法云在线**：
   - 在 HA 开发者工具 → 状态里搜索 `binary_sensor.ba_fa_xiao_ai_qiao_jie_zhuang_tai`，状态应为 **`on`**；
   - 刷新巴法云控制台「MQTT 设备云」，5 个主题均显示 **`订阅者：在线 1`**。
2. **手机米家 App 同步**：
   - 打开手机 **米家 App → 我的 → 其他平台设备 → 添加（或进入已绑定的「巴法」）**；
   - 登录同一个巴法云账号后，点击 **「同步设备」**，即可看到同步进来的 5 个新风设备。

---

## 四、常用小爱同学语音指令示例

同步完成后，家里登录同一主账号的小爱音箱 / 中控屏均可直接喊：

- **开关**：`小爱同学，打开客厅新风` / `小爱同学，关闭客厅新风`
- **调风速（1~4 档）**：`小爱同学，把客厅新风调到 1 档 / 2 档 / 3 档 / 4 档`
- **切模式**：
  - `小爱同学，打开新风标准模式`
  - `小爱同学，打开新风智能模式`
  - `小爱同学，打开新风睡眠模式`
  - `小爱同学，打开新风凉风模式`

> **米家展示范围说明**：通过巴法云云云对接的第三方设备会显示在 **米家 App → 我的 → 其他平台设备 → 巴法** 中，**不会**直接出现在米家首页设备列表里，也无法通过米家「家庭共享」同步到家人的米家 App；但只要家里放着登录同一账号的小爱音箱或中控屏，全家成员都可以直接语音控制。
