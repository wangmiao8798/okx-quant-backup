# OKX 量化交易系统 — MOCA 自适应引擎

基于 Opbot 原生逻辑的 OKX V5 全自动量化交易程序
纯 Python 实现，模块化分层架构，本地运行，无云端托管

## 架构

```
okx_quant/
├── config/config.yaml      # 全局配置文件（所有参数外置）
├── core/
│   ├── moca_engine.py      # MOCA 自适应引擎（核心）
│   └── engine.py           # 主引擎（流程编排）
├── strategies/
│   ├── base.py             # 策略基类
│   ├── spot_grid.py        # 现货币币策略（阶梯加仓+分层止盈）
│   └── futures_hedge.py    # 合约多空对冲策略（动态止盈+复投）
├── api/
│   ├── okx_client.py       # OKX V5 REST API 封装
│   ├── ws_client.py        # WebSocket 客户端（预留）
│   └── crypto_utils.py     # 密钥加密存储
├── risk/
│   ├── black_swan.py       # 黑天鹅熔断
│   ├── liquidation_guard.py# 梯度强平风控
│   └── risk_manager.py     # 风控总控
├── utils/
│   ├── helpers.py          # 工具函数 + 技术指标
│   ├── logger.py           # 统一日志系统
│   └── recorder.py         # 盈亏记录 + CSV导出
├── data/                   # 运行时数据（gitignore）
├── logs/                   # 运行日志（gitignore）
├── main.py                 # 主入口
├── requirements.txt
└── README.md
```

## 核心功能

### MOCA 自适应引擎
- **7种市场状态**：强震荡、弱震荡、单边上涨、单边下跌、插针异动、高波动、低波动
- **自适应调参**：网格密度、加仓层数、杠杆倍数、止盈阈值 随市场状态动态调整
- 技术指标：ATR、布林带、ADX、成交量分析、插针检测

### 现货币币策略
- 下跌阶梯分批加仓（金字塔式，增厚筹码）
- 反弹分层止盈（分批卖出，锁定利润）
- 最大补仓层数限制，杜绝无限摊亏
- MOCA 自适应：震荡期加密网格，趋势期放宽止盈

### 合约多空对冲
- 初始等量多空底仓，风险对冲
- 行情不利方向动态补仓（金字塔放大）
- 首次止盈（50%）+ 终极止盈（全平）+ 追踪止盈
- 利润自动复投
- 实时计算强平安全距离，柔性调杠杆

### 风控系统
- 黑天鹅熔断：极速涨跌自动平仓 + 冷却休眠
- 梯度强平：四级风控（紧急全平→降杠杆→减仓→预警）
- 断线重连 + 订单重试

## 安装部署

### 环境要求
- Python 3.8+
- 操作系统：Ubuntu / Debian / CentOS / macOS
- 依赖量：轻量级，低配服务器可运行

### 安装步骤

```bash
# 1. 克隆项目
cd okx_quant

# 2. 安装依赖
pip install -r requirements.txt

# 3. 修改配置
# 编辑 config/config.yaml，根据需求调整参数
# 注意：所有策略参数都在配置文件中，无需改源码

# 4. 启动（首次运行输入API密钥）
python main.py

# 或使用已保存的加密密钥文件
python main.py --key-file data/keys.enc
```

### 运行模式

```bash
# 交互式输入密钥启动
python main.py

# 演示模式（不连接交易所，仅测试框架）
python main.py --demo

# 指定配置文件
python main.py --config my_config.yaml

# 非交互式（配合密钥文件）
python main.py --password "your_password"
```

## 配置说明

所有参数在 `config/config.yaml` 中，主要分组：

| 配置段 | 说明 |
|--------|------|
| `exchange` | 交易所连接设置，支持测试网/实盘切换 |
| `global` | 策略开关、运行间隔 |
| `spot` | 现货策略参数：投入金额、层数、步长、止盈 |
| `futures` | 合约策略参数：杠杆、底仓、补仓、止盈 |
| `moca` | MOCA 引擎参数：周期、阈值、自适应范围 |
| `risk` | 风控参数：熔断阈值、强平安全线 |
| `network` | 网络参数：重连策略、订单重试 |
| `logging` | 日志级别、文件大小、备份数 |

## 安全说明

- 所有 API 密钥使用 Fernet 加密 + PBKDF2 口令派生存储在本地
- 仅需交易权限（禁止开通提币权限）
- 无云端托管、无授权验证、无后门
- 纯本地运行，资金不过手

## 免责声明

加密货币交易具有高风险。本程序仅供学习和研究，不构成投资建议。
使用前请充分测试，自行承担风险。
