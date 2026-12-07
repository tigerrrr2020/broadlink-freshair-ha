# 博联「全屋智控」微信小程序抓包与安全清理指南

> 本流程只需在电脑上执行 **一次（约 3 分钟）**。抓包只针对 `*.ibroadlink.com` 域名，微信聊天、苹果、谷歌等其他所有 HTTPS 流量全部直通不解密；抓完后**务必立刻关闭代理并删除临时证书**。

---

## 准备工具

1. 电脑版微信（macOS 或 Windows 均可），已登录能打开「全屋智控」小程序的账号。
2. 安装 `mitmproxy`：
   - **macOS**：`brew install mitmproxy`
   - **Windows**：`pip install mitmproxy`（或从 [mitmproxy.org](https://mitmproxy.org/) 下载安装包）

---

## 第 1 步：启动只拦截博联域名的临时抓包脚本

在仓库根目录执行：

```bash
mitmdump -s examples/mitm_capture_helper.py --listen-port 8888 \
  --ignore-hosts '^(?!.*ibroadlink\.com).+$'
```

- 首次运行会在 `~/.mitmproxy/` 自动生成本机临时 CA 证书（`mitmproxy-ca-cert.pem` / `.cer`）。
- `--ignore-hosts '^(?!.*ibroadlink\.com).+$'` 表示**除 `ibroadlink.com` 外的所有域名全部跳过解密**，最大限度保障隐私安全。

---

## 第 2 步：临时信任证书 + 开启系统代理

### macOS（以 Wi-Fi 为例）

```bash
# 1. 临时信任 mitmproxy 根证书
sudo security add-trusted-cert -d -r trustRoot \
  -k /Library/Keychains/System.keychain ~/.mitmproxy/mitmproxy-ca-cert.pem

# 2. 开启系统代理（如用有线网请把 "Wi-Fi" 换成实际网络服务名）
networksetup -setwebproxy "Wi-Fi" 127.0.0.1 8888
networksetup -setsecurewebproxy "Wi-Fi" 127.0.0.1 8888
```

### Windows

1. 双击 `%USERPROFILE%\.mitmproxy\mitmproxy-ca-cert.cer` → 安装证书 → **本地计算机** → 放入 **「受信任的根证书颁发机构」**。
2. 打开 Windows `设置 → 网络和 Internet → 代理 → 手动设置代理`，地址填 `127.0.0.1`，端口填 `8888`，保存。

---

## 第 3 步：打开微信小程序触发抓包

1. 在电脑版微信中打开 **「全屋智控」** 小程序（如果之前开着，先关掉小程序重新打开以触发设备发现接口）。
2. 进入你的**新风**页面，点一下刷新状态（或开关/调一次风速）。
3. 看到终端输出：
   ```text
   [SUCCESS] 已自动生成会话文件: .../broadlink_freshair_session.json
   ```
   即可按 **`Ctrl + C`** 停止 `mitmdump`！

> **核对风速与模式枚举（不同型号必看）**：
> 如果你的新风不是百朗 `Q-touch DC / EWP015`，可以在抓包时把小程序页面里的「所有风速档位」和「所有模式」各点一遍，核对 `fanSpeed` 和 `mode` 实际下发的值，然后对照修改 `custom_components/broadlink_freshair/const.py`。

---

## 第 4 步：⚠️ 务必立刻执行安全清理！

抓包拿到 `broadlink_freshair_session.json` 后，**立刻还原系统环境**，切勿把临时代理证书留在系统里：

### macOS 清理命令

```bash
# 1. 关闭系统代理
networksetup -setwebproxystate "Wi-Fi" off
networksetup -setsecurewebproxystate "Wi-Fi" off

# 2. 从系统钥匙串删除临时 mitmproxy 证书
sudo security delete-certificate -c mitmproxy /Library/Keychains/System.keychain

# 3. 确认代理已关闭且证书已清空
networksetup -getsecurewebproxy "Wi-Fi"
security find-certificate -c mitmproxy /Library/Keychains/System.keychain || echo "证书已彻底删除"
```

### Windows 清理步骤

1. 在 `设置 → 网络和 Internet → 代理` 中关闭手动代理。
2. 按 `Win + R` 运行 `certlm.msc` → `受信任的根证书颁发机构 → 证书` → 找到 `mitmproxy` 右键删除。

---

## 第 5 步：部署会话文件到 Home Assistant

将生成的 `broadlink_freshair_session.json` 复制到你的 Home Assistant 配置根目录：

```text
/config/broadlink_freshair_session.json
```

> **安全提醒**：`broadlink_freshair_session.json` 包含你的博联登录凭证，**切勿上传到 GitHub 或分享给他人**！以后如果会话过期（HA 提示离线），只需重走一遍本指南覆盖这个文件即可**免重启 HA 热更新生效**。
