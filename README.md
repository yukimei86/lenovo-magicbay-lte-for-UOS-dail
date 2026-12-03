# 联想 Magic Bay LTE 拨号器（UOS / 银河麒麟 / deepin）

为联想 Magic Bay LTE（高通 MDM9207 / MBIM）等 USB LTE 模组提供的图形化拨号工具，
用于解决 **UOS / 银河麒麟 / deepin 桌面没有「移动宽带」配置入口、插上卡件一直闪灯却用不了** 的问题。

![界面截图](docs/screenshot.png)

## 为什么需要它

联想 Magic Bay LTE 插到 UOS 上是**完全被识别的**，不是驱动不兼容：

| 层级 | 实测状态 |
|---|---|
| USB 枚举 | `17ef:7240 Lenovo`，型号 `MDM9207-MTP` |
| 内核驱动 | `cdc_mbim` 正常绑定，生成 `wwan0` + `cdc-wdm0` |
| ModemManager | 已注册网络，LTE 接入，信号正常，能读出 SIM 与运营商 |
| NetworkManager | 把 `cdc-wdm0` 识别为 `gsm` 设备 |
| **APN 拨号** | **缺失 —— 没有任何连接配置，所以不会拨号** |

ModemManager 只负责「识别模组 + 注册网络」，**数据连接必须由 NetworkManager
用一条带 APN 的 profile 去建立**。Windows 下是联想自带客户端在后台替你填了 APN 并拨号；
Linux 下这件事没人做，而 UOS 的 DDE 控制中心（5.7）并没有移动宽带配置页
（`/usr/lib/dde-control-center/plugins/` 里没有 wwan 插件），所以翻遍设置也找不到入口。

模组本身 `initial-bearer.settings.apn` 为空，即**不自带 APN**，必须由外部提供。

## 功能

- 实时状态：模组状态、网络注册、运营商、接入技术、信号强度、数据 IP、系统连接状态
- 接入点（APN）选择：内置 12 个常见运营商 / 物联网卡 APN，也可直接输入自定义值
- 一键**拨号**、**断开**、**重置配置**（删除本工具创建的连接，恢复到插卡前状态）
- 可选填写用户名 / 密码，支持 IPv4 / IPv4+IPv6 / IPv6
- 权限不足时自动通过 `pkexec` 提权，弹出系统认证框
- 零第三方依赖，只用 Python 标准库 `tkinter`

## 安装

**推荐用 apt 安装**（会自动补齐缺失的依赖）：

```bash
sudo apt install ./lte-dialer_1.1.0_all.deb
```

只用 dpkg 也可以，但需要自己先装好依赖：

```bash
sudo dpkg -i lte-dialer_1.1.0_all.deb
```

安装后从启动器搜索「LTE」或「拨号」，或直接执行：

```bash
lte-dialer
```

### 依赖与平台兼容性

包是 `Architecture: all`（纯 Python，无编译产物），**arm64 / amd64 / loongarch64 通用**，
可在 UOS、银河麒麟 V10 SP1、deepin 等 Debian 系国产桌面环境安装。

依赖：`python3 (>=3.6)`、`python3-tk`、`modemmanager`、`network-manager`、`policykit-1`。

需要注意：**银河麒麟 V10 SP1 桌面版默认不预装 `python3-tk`**，UOS 一般已预装。
如果漏装，安装脚本会在结尾打印缺失项和对应的 `apt install` 命令；也可以手动补：

```bash
sudo apt install -y python3-tk
```

## 从源码重新打包

```bash
bash build-deb.sh
```

产物为 `lte-dialer_1.1.0_all.deb`。

## 使用提示

- **物联网卡请填卡商提供的定向 APN**，内置列表只是常见值参考。若拨号 15 秒左右超时，
  基本就是 APN 不对，换卡商给的值重试。
- 创建出的连接默认 `autoconnect=yes`，后续插卡会自动尝试拨号。不想自动连可点「断开」。
- 「重置配置」只删除本工具建的 NetworkManager 连接，不碰设备和其他网络配置。

## 卸载

```bash
sudo dpkg -r lte-dialer
```

卸载不会删除已创建的 NetworkManager 连接。如需一并清理：

```bash
nmcli connection delete 物联网卡-LTE
```

## 环境说明

开发与验证环境：UOS（统信）桌面，`/usr/bin/python3` 3.7.3 + Tk 8.6.9，arm64。
界面尺寸按内容自适应，兼容 Tk 8.6 / 9.0 不同的字体度量。

银河麒麟 V10 SP1 与本项目使用的包名、依赖项一致（同属 Debian 系），
包为 `all` 架构因此不挑 CPU。但**作者手边没有麒麟环境，未在麒麟上实机验证**；
如果在麒麟上遇到问题，欢迎反馈。

## License

MIT
