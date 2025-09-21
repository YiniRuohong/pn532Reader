# NFC Toolkit

NFC卡片读取、克隆和验证工具

## ⚠️ 重要声明

**此工具仅供学习和合法用途使用！**
- 只能用于复制您拥有的卡片
- 不得用于未经授权的访问
- 仅用于安全研究和学习目的

## 快速开始

### 安装依赖
```bash
pip install adafruit-circuitpython-pn532 pyserial nfcpy
```

### 基本使用

#### 交互模式（推荐）
```bash
python nfc_toolkit.py interactive
```

#### 命令行模式
```bash
# 诊断系统
python nfc_toolkit.py diagnose

# 读取卡片
python nfc_toolkit.py read

# 克隆卡片
python nfc_toolkit.py clone <数据文件>

# 验证克隆
python nfc_toolkit.py verify <数据文件>
```

## 硬件要求

- PN532 NFC读卡器 (USB/UART接口)
- 可读写的NFC卡片

## 支持的卡片

- MIFARE Classic 1K/4K
- NTAG213/215/216
- Ultralight系列

## 功能特性

- 🔍 智能卡片检测
- 📖 完整数据读取
- 🔄 自动化克隆
- ✅ 结果验证
- 🛠️ 系统诊断
- 🎯 交互式界面

## 使用流程

1. **连接硬件** - 插入PN532读卡器
2. **系统诊断** - 确保硬件正常
3. **读取原卡** - 保存卡片数据
4. **克隆新卡** - 写入空白卡片
5. **验证结果** - 确认克隆成功

## 技术限制

- UID无法复制（硬件限制）
- 加密数据需要密钥
- 某些区域可能受保护

## 许可证

仅供学习研究使用