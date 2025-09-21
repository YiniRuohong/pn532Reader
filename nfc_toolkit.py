#!/usr/bin/env python3
"""
NFC Toolkit - 完整的NFC卡片读取、克隆和验证工具

⚠️ 重要声明：此工具仅供学习和合法用途使用！
- 只能用于复制您拥有的卡片
- 不得用于未经授权的访问他人卡片
- 仅用于安全研究和学习目的
- 任何违法使用后果自负

功能：
- 读取NFC卡片数据
- 克隆卡片到空白卡片
- 验证克隆结果
- 诊断读卡器连接
"""

import sys
import time
import json
import glob
import argparse
import logging
import binascii
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple

# 依赖库检查
try:
    import serial
    from adafruit_pn532.uart import PN532_UART
    HAVE_PN532 = True
except ImportError:
    HAVE_PN532 = False

try:
    import nfc
    HAVE_NFCPY = True
except ImportError:
    HAVE_NFCPY = False

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('nfc_toolkit.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class NFCConfig:
    """NFC工具配置类"""

    def __init__(self):
        self.default_device = '/dev/cu.usbmodem0FB1D97305A62'
        self.baud_rate = 115200
        self.timeout = 3.0
        self.max_attempts = 10
        self.read_timeout = 2.0

        # 默认MIFARE密钥
        self.default_keys = [
            b'\xFF\xFF\xFF\xFF\xFF\xFF',  # 默认密钥
            b'\x00\x00\x00\x00\x00\x00',  # 全零密钥
            b'\xA0\xA1\xA2\xA3\xA4\xA5',  # 常见密钥1
            b'\xD3\xF7\xD3\xF7\xD3\xF7',  # 常见密钥2
        ]


class NFCCardData:
    """NFC卡片数据结构"""

    def __init__(self):
        self.uid: Optional[str] = None
        self.card_type: Optional[str] = None
        self.ats: Optional[str] = None
        self.atqa: Optional[str] = None
        self.sak: Optional[str] = None
        self.sectors: Dict[str, Any] = {}
        self.ndef_data: Optional[List[str]] = None
        self.timestamp: str = datetime.now().isoformat()
        self.readable_blocks: Dict[str, str] = {}

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        return {
            'uid': self.uid,
            'type': self.card_type,
            'ats': self.ats,
            'atqa': self.atqa,
            'sak': self.sak,
            'sectors': self.sectors,
            'ndef_data': self.ndef_data,
            'timestamp': self.timestamp,
            'readable_blocks': self.readable_blocks
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'NFCCardData':
        """从字典创建对象"""
        card = cls()
        card.uid = data.get('uid')
        card.card_type = data.get('type')
        card.ats = data.get('ats')
        card.atqa = data.get('atqa')
        card.sak = data.get('sak')
        card.sectors = data.get('sectors', {})
        card.ndef_data = data.get('ndef_data')
        card.timestamp = data.get('timestamp')
        card.readable_blocks = data.get('readable_blocks', {})
        return card

    def save_to_file(self, filename: Optional[str] = None) -> str:
        """保存到文件"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            uid_suffix = self.uid[:8] if self.uid else "unknown"
            filename = f"nfc_card_{uid_suffix}_{timestamp}.json"

        filepath = Path(filename)
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)
            logger.info(f"卡片数据已保存到: {filepath.absolute()}")
            return str(filepath.absolute())
        except Exception as e:
            logger.error(f"保存文件失败: {e}")
            raise

    @classmethod
    def load_from_file(cls, filename: str) -> 'NFCCardData':
        """从文件加载"""
        try:
            with open(filename, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return cls.from_dict(data)
        except Exception as e:
            logger.error(f"加载文件失败: {e}")
            raise


class NFCConnection:
    """NFC连接管理类"""

    def __init__(self, config: NFCConfig):
        self.config = config
        self.pn532 = None
        self.serial_conn = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect()

    def find_devices(self) -> List[str]:
        """查找可用的串口设备"""
        devices = glob.glob('/dev/cu.usbmodem*') + glob.glob('/dev/tty.usbmodem*')
        working_devices = []

        for device in devices:
            try:
                ser = serial.Serial(device, self.config.baud_rate, timeout=1)
                ser.close()
                working_devices.append(device)
                logger.debug(f"设备 {device} 可用")
            except Exception as e:
                logger.debug(f"设备 {device} 不可用: {e}")

        return working_devices

    def connect(self) -> bool:
        """连接PN532读卡器"""
        if not HAVE_PN532:
            raise RuntimeError("未安装adafruit-circuitpython-pn532库")

        devices = self.find_devices()
        if not devices:
            raise RuntimeError("未找到可用的串口设备")

        device = devices[0]  # 使用第一个可用设备
        logger.info(f"使用设备: {device}")

        try:
            self.serial_conn = serial.Serial(
                device,
                baudrate=self.config.baud_rate,
                timeout=self.config.timeout
            )

            self.pn532 = PN532_UART(self.serial_conn, debug=False)
            self.pn532.SAM_configuration()

            # 检查固件版本
            fw = self.pn532.firmware_version
            if fw:
                ic, ver, rev, support = fw
                logger.info(f"PN532 固件: IC=0x{ic:02X} v{ver}.{rev} Support=0x{support:02X}")
            else:
                logger.warning("无法读取PN532固件信息")

            return True

        except Exception as e:
            logger.error(f"连接PN532失败: {e}")
            self.disconnect()
            raise

    def disconnect(self):
        """断开连接"""
        try:
            if self.serial_conn:
                self.serial_conn.close()
                self.serial_conn = None
            self.pn532 = None
            logger.debug("已断开PN532连接")
        except Exception as e:
            logger.error(f"断开连接时出错: {e}")

    def wait_for_card(self, timeout: float = None) -> Optional[bytes]:
        """等待检测卡片"""
        if not self.pn532:
            raise RuntimeError("PN532未连接")

        timeout = timeout or self.config.read_timeout
        return self.pn532.read_passive_target(timeout=timeout)


class NFCReader:
    """NFC读卡器类"""

    def __init__(self, connection: NFCConnection, config: NFCConfig):
        self.connection = connection
        self.config = config

    def read_card(self) -> NFCCardData:
        """读取卡片数据"""
        logger.info("等待卡片...")

        for attempt in range(self.config.max_attempts):
            logger.debug(f"读取尝试 {attempt + 1}/{self.config.max_attempts}")

            try:
                uid = self.connection.wait_for_card()
                if uid is None:
                    logger.debug("未检测到卡片")
                    continue

                logger.info(f"检测到卡片: {self._bytes_to_hex(uid)}")

                card_data = NFCCardData()
                card_data.uid = self._bytes_to_hex(uid)
                card_data.card_type = self._analyze_card_type(uid)

                # 读取数据块
                self._read_card_blocks(uid, card_data)

                return card_data

            except Exception as e:
                logger.error(f"读取尝试失败: {e}")
                time.sleep(0.5)

        raise RuntimeError("超过最大尝试次数，读取失败")

    def _read_card_blocks(self, uid: bytes, card_data: NFCCardData):
        """读取卡片数据块"""
        # 尝试MIFARE Classic读取
        mifare_success = self._try_mifare_read(uid, card_data)

        # 如果MIFARE失败，尝试NTAG读取
        if not mifare_success:
            self._try_ntag_read(card_data)

    def _try_mifare_read(self, uid: bytes, card_data: NFCCardData) -> bool:
        """尝试MIFARE Classic读取"""
        logger.debug("尝试MIFARE Classic读取")
        success_count = 0

        for block in range(16):
            for key in self.config.default_keys:
                try:
                    if self.connection.pn532.mifare_classic_authenticate_block(uid, block, 0x60, key):
                        data = self.connection.pn532.mifare_classic_read_block(block)
                        if data:
                            card_data.readable_blocks[str(block)] = self._bytes_to_hex(data)
                            logger.debug(f"MIFARE读取块 {block} 成功")
                            success_count += 1
                            break
                except Exception as e:
                    logger.debug(f"MIFARE读取块 {block} 失败: {e}")
                    continue

        return success_count > 0

    def _try_ntag_read(self, card_data: NFCCardData) -> bool:
        """尝试NTAG/Ultralight读取"""
        logger.debug("尝试NTAG/Ultralight读取")
        success_count = 0

        for page in range(16):
            try:
                data = self.connection.pn532.ntag2xx_read_block(page)
                if data:
                    card_data.readable_blocks[str(page)] = self._bytes_to_hex(data)
                    logger.debug(f"NTAG读取页 {page} 成功")
                    success_count += 1
            except Exception as e:
                logger.debug(f"NTAG读取页 {page} 失败: {e}")
                continue

        return success_count > 0

    def _analyze_card_type(self, uid: bytes) -> str:
        """分析卡片类型"""
        uid_len = len(uid)
        if uid_len == 4:
            return "MIFARE_Classic_1K"
        elif uid_len == 7:
            return "MIFARE_Classic_4K_or_NTAG"
        else:
            return "Unknown"

    @staticmethod
    def _bytes_to_hex(data: bytes) -> str:
        """字节转十六进制字符串"""
        return binascii.hexlify(data).decode().lower() if data else ""


class NFCWriter:
    """NFC写卡器类"""

    def __init__(self, connection: NFCConnection, config: NFCConfig):
        self.connection = connection
        self.config = config

    def clone_card(self, card_data: NFCCardData) -> bool:
        """克隆卡片"""
        logger.info("开始克隆过程...")

        for attempt in range(self.config.max_attempts):
            logger.debug(f"克隆尝试 {attempt + 1}/{self.config.max_attempts}")

            try:
                uid = self.connection.wait_for_card()
                if uid is None:
                    logger.debug("未检测到目标卡片")
                    continue

                target_uid = NFCReader._bytes_to_hex(uid)
                logger.info(f"检测到目标卡片: {target_uid}")

                # 根据卡片类型选择写入策略
                card_type = NFCReader(self.connection, self.config)._analyze_card_type(uid)

                if "MIFARE" in card_type:
                    success_count = self._write_mifare(uid, card_data)
                else:
                    success_count = self._write_ntag(card_data)

                logger.info(f"克隆完成，成功写入 {success_count} 个数据单元")
                return success_count > 0

            except Exception as e:
                logger.error(f"克隆尝试失败: {e}")
                time.sleep(0.5)

        raise RuntimeError("超过最大尝试次数，克隆失败")

    def _write_mifare(self, uid: bytes, card_data: NFCCardData) -> int:
        """写入MIFARE卡片"""
        logger.debug("使用MIFARE写入方式")
        success_count = 0

        for block_str, data_hex in card_data.readable_blocks.items():
            block_num = int(block_str)

            # 跳过系统块
            if block_num == 0 or (block_num + 1) % 4 == 0:
                logger.debug(f"跳过系统块 {block_num}")
                continue

            data_bytes = self._hex_to_bytes(data_hex)
            if not data_bytes:
                continue

            # 调整数据长度为16字节
            data_bytes = self._pad_data(data_bytes, 16)

            # 尝试不同密钥写入
            for key in self.config.default_keys:
                try:
                    if self.connection.pn532.mifare_classic_authenticate_block(uid, block_num, 0x60, key):
                        if self.connection.pn532.mifare_classic_write_block(block_num, data_bytes):
                            logger.debug(f"MIFARE写入块 {block_num} 成功")
                            success_count += 1
                            break
                except Exception as e:
                    logger.debug(f"MIFARE写入块 {block_num} 失败: {e}")
                    continue

        return success_count

    def _write_ntag(self, card_data: NFCCardData) -> int:
        """写入NTAG卡片"""
        logger.debug("使用NTAG写入方式")
        success_count = 0

        for page_str, data_hex in card_data.readable_blocks.items():
            page_num = int(page_str)

            # 跳过系统页
            if page_num < 4:
                logger.debug(f"跳过系统页 {page_num}")
                continue

            data_bytes = self._hex_to_bytes(data_hex)
            if not data_bytes:
                continue

            # 调整数据长度为4字节
            data_bytes = self._pad_data(data_bytes, 4)

            try:
                if self.connection.pn532.ntag2xx_write_block(page_num, data_bytes):
                    logger.debug(f"NTAG写入页 {page_num} 成功")
                    success_count += 1
            except Exception as e:
                logger.debug(f"NTAG写入页 {page_num} 失败: {e}")

        return success_count

    @staticmethod
    def _hex_to_bytes(hex_str: str) -> bytes:
        """十六进制字符串转字节"""
        try:
            return binascii.unhexlify(hex_str) if hex_str else b""
        except Exception:
            return b""

    @staticmethod
    def _pad_data(data: bytes, target_length: int) -> bytes:
        """填充数据到目标长度"""
        if len(data) < target_length:
            return data + b'\x00' * (target_length - len(data))
        elif len(data) > target_length:
            return data[:target_length]
        return data


class NFCVerifier:
    """NFC验证器类"""

    def __init__(self, connection: NFCConnection, config: NFCConfig):
        self.connection = connection
        self.config = config

    def verify_clone(self, original_data: NFCCardData) -> Tuple[bool, float]:
        """验证克隆结果"""
        logger.info("开始验证克隆结果...")

        # 读取克隆卡片
        reader = NFCReader(self.connection, self.config)
        cloned_data = reader.read_card()

        # 比较数据
        matches = 0
        total_checks = 0

        for block, original_value in original_data.readable_blocks.items():
            total_checks += 1
            if block in cloned_data.readable_blocks:
                cloned_value = cloned_data.readable_blocks[block]
                # 比较前几个字节（考虑填充差异）
                if original_value[:4] == cloned_value[:4]:
                    logger.debug(f"块 {block} 匹配")
                    matches += 1
                else:
                    logger.debug(f"块 {block} 不匹配: {original_value} != {cloned_value}")
            else:
                logger.debug(f"块 {block} 在克隆卡片中不存在")

        success_rate = (matches / total_checks * 100) if total_checks > 0 else 0
        logger.info(f"验证完成: {matches}/{total_checks} 项匹配 ({success_rate:.1f}%)")

        return success_rate >= 70, success_rate


class NFCToolkit:
    """NFC工具包主类"""

    def __init__(self, config: NFCConfig = None):
        self.config = config or NFCConfig()

    def diagnose(self) -> bool:
        """诊断系统"""
        print("=== NFC工具包诊断 ===")

        # 检查依赖库
        if not HAVE_PN532:
            print("✗ 缺少adafruit-circuitpython-pn532库")
            return False
        print("✓ PN532库已安装")

        if not HAVE_NFCPY:
            print("⚠ nfcpy库未安装（可选）")
        else:
            print("✓ nfcpy库已安装")

        # 测试连接
        try:
            with NFCConnection(self.config) as conn:
                print("✓ PN532连接成功")
                return True
        except Exception as e:
            print(f"✗ PN532连接失败: {e}")
            return False

    def read_card(self, output_file: str = None) -> str:
        """读取卡片"""
        with NFCConnection(self.config) as conn:
            reader = NFCReader(conn, self.config)
            card_data = reader.read_card()

            # 显示卡片信息
            self._display_card_info(card_data)

            # 保存数据
            saved_file = card_data.save_to_file(output_file)
            print(f"✓ 数据已保存到: {saved_file}")

            return saved_file

    def clone_card(self, data_file: str) -> bool:
        """克隆卡片"""
        # 加载数据
        card_data = NFCCardData.load_from_file(data_file)
        print("要克隆的卡片信息:")
        self._display_card_info(card_data)

        print("\n请放置目标空白卡片...")

        with NFCConnection(self.config) as conn:
            writer = NFCWriter(conn, self.config)
            return writer.clone_card(card_data)

    def verify_card(self, original_file: str) -> bool:
        """验证卡片"""
        original_data = NFCCardData.load_from_file(original_file)
        print("原始卡片信息:")
        self._display_card_info(original_data)

        print("\n请放置克隆卡片进行验证...")

        with NFCConnection(self.config) as conn:
            verifier = NFCVerifier(conn, self.config)
            success, rate = verifier.verify_clone(original_data)

            if success:
                print(f"🎉 验证成功！匹配率: {rate:.1f}%")
            else:
                print(f"⚠️ 验证失败，匹配率: {rate:.1f}%")

            return success

    @staticmethod
    def _display_card_info(card_data: NFCCardData):
        """显示卡片信息"""
        print(f"UID: {card_data.uid}")
        print(f"类型: {card_data.card_type}")
        print(f"时间: {card_data.timestamp}")
        if card_data.readable_blocks:
            print(f"数据块: {len(card_data.readable_blocks)} 个")
            for block, data in list(card_data.readable_blocks.items())[:3]:
                print(f"  块 {block}: {data[:16]}...")


def create_parser() -> argparse.ArgumentParser:
    """创建命令行参数解析器"""
    parser = argparse.ArgumentParser(
        description="NFC卡片读取、克隆和验证工具",
        epilog="⚠️ 仅供学习和合法用途使用！"
    )

    subparsers = parser.add_subparsers(dest='command', help='可用命令')

    # 交互模式
    subparsers.add_parser('interactive', help='交互式模式')

    # 诊断命令
    subparsers.add_parser('diagnose', help='诊断系统和硬件')

    # 读取命令
    read_parser = subparsers.add_parser('read', help='读取NFC卡片')
    read_parser.add_argument('-o', '--output', help='输出文件名')

    # 克隆命令
    clone_parser = subparsers.add_parser('clone', help='克隆NFC卡片')
    clone_parser.add_argument('file', help='要克隆的数据文件')

    # 验证命令
    verify_parser = subparsers.add_parser('verify', help='验证克隆结果')
    verify_parser.add_argument('file', help='原始数据文件')

    # 信息命令
    info_parser = subparsers.add_parser('info', help='显示卡片信息')
    info_parser.add_argument('file', help='数据文件')

    # 全局参数
    parser.add_argument('-v', '--verbose', action='store_true', help='详细输出')
    parser.add_argument('--device', help='指定设备路径')

    return parser


def interactive_mode(toolkit: 'NFCToolkit'):
    """交互式模式"""
    print("\n🎯 NFC Toolkit 交互模式")
    print("=" * 40)

    while True:
        print("\n📋 可用操作:")
        print("1. 📡 诊断系统")
        print("2. 📖 读取卡片")
        print("3. 🔄 克隆卡片")
        print("4. ✅ 验证克隆")
        print("5. 📄 查看卡片信息")
        print("6. 📚 查看数据文件列表")
        print("0. 🚪 退出")

        try:
            choice = input("\n请选择操作 [0-6]: ").strip()

            if choice == '0':
                print("👋 再见！")
                break

            elif choice == '1':
                print("\n🔍 正在诊断系统...")
                success = toolkit.diagnose()
                if success:
                    print("✅ 系统诊断通过")
                else:
                    print("❌ 系统诊断失败")

            elif choice == '2':
                print("\n📖 读取卡片模式")
                print("请将卡片放在读卡器上...")

                output_file = input("输出文件名 (留空自动生成): ").strip()
                if not output_file:
                    output_file = None

                try:
                    saved_file = toolkit.read_card(output_file)
                    print(f"✅ 读取成功！文件已保存为: {saved_file}")

                    # 询问是否查看信息
                    if input("是否查看卡片信息? [y/N]: ").lower() == 'y':
                        card_data = NFCCardData.load_from_file(saved_file)
                        toolkit._display_card_info(card_data)

                except Exception as e:
                    print(f"❌ 读取失败: {e}")

            elif choice == '3':
                print("\n🔄 克隆卡片模式")

                # 显示可用文件
                available_files = list_json_files()
                if not available_files:
                    print("❌ 没有找到可用的数据文件")
                    print("请先使用选项2读取卡片")
                    continue

                print("可用的数据文件:")
                for i, file in enumerate(available_files, 1):
                    print(f"  {i}. {file}")

                try:
                    file_choice = int(input("选择文件编号: ").strip()) - 1
                    if 0 <= file_choice < len(available_files):
                        data_file = available_files[file_choice]
                        print(f"\n请将空白卡片放在读卡器上...")
                        input("准备好后按回车继续...")

                        success = toolkit.clone_card(data_file)
                        if success:
                            print("✅ 克隆成功！")
                            if input("是否立即验证? [y/N]: ").lower() == 'y':
                                toolkit.verify_card(data_file)
                        else:
                            print("❌ 克隆失败")
                    else:
                        print("❌ 无效的文件编号")
                except (ValueError, IndexError):
                    print("❌ 输入无效")
                except Exception as e:
                    print(f"❌ 克隆失败: {e}")

            elif choice == '4':
                print("\n✅ 验证克隆模式")

                available_files = list_json_files()
                if not available_files:
                    print("❌ 没有找到可用的数据文件")
                    continue

                print("选择原始数据文件:")
                for i, file in enumerate(available_files, 1):
                    print(f"  {i}. {file}")

                try:
                    file_choice = int(input("选择文件编号: ").strip()) - 1
                    if 0 <= file_choice < len(available_files):
                        data_file = available_files[file_choice]
                        print(f"\n请将克隆卡片放在读卡器上...")
                        input("准备好后按回车继续...")

                        success = toolkit.verify_card(data_file)
                        if success:
                            print("✅ 验证成功！")
                        else:
                            print("❌ 验证失败")
                    else:
                        print("❌ 无效的文件编号")
                except (ValueError, IndexError):
                    print("❌ 输入无效")
                except Exception as e:
                    print(f"❌ 验证失败: {e}")

            elif choice == '5':
                print("\n📄 查看卡片信息")

                available_files = list_json_files()
                if not available_files:
                    print("❌ 没有找到可用的数据文件")
                    continue

                print("选择数据文件:")
                for i, file in enumerate(available_files, 1):
                    print(f"  {i}. {file}")

                try:
                    file_choice = int(input("选择文件编号: ").strip()) - 1
                    if 0 <= file_choice < len(available_files):
                        data_file = available_files[file_choice]
                        card_data = NFCCardData.load_from_file(data_file)
                        print(f"\n📊 {data_file} 的详细信息:")
                        toolkit._display_card_info(card_data)
                    else:
                        print("❌ 无效的文件编号")
                except (ValueError, IndexError):
                    print("❌ 输入无效")
                except Exception as e:
                    print(f"❌ 读取失败: {e}")

            elif choice == '6':
                print("\n📚 数据文件列表:")
                available_files = list_json_files()
                if available_files:
                    for i, file in enumerate(available_files, 1):
                        print(f"  {i}. {file}")
                else:
                    print("❌ 没有找到任何数据文件")

            else:
                print("❌ 无效的选择，请输入0-6之间的数字")

        except KeyboardInterrupt:
            print("\n\n👋 用户中断，退出程序")
            break
        except Exception as e:
            print(f"❌ 操作失败: {e}")

        # 等待用户确认
        if choice != '0':
            input("\n按回车继续...")


def list_json_files() -> List[str]:
    """列出当前目录下的JSON文件"""
    import glob
    return glob.glob("*.json")


def main():
    """主函数"""
    parser = create_parser()
    args = parser.parse_args()

    # 设置日志级别
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    # 显示法律声明
    print("NFC Toolkit v2.0")
    print("=" * 50)
    print("⚠️ 重要声明：此工具仅供学习和合法用途使用！")
    print("- 只能复制您拥有的卡片")
    print("- 不得用于未经授权的访问")
    print("- 仅用于安全研究和学习目的")
    print("=" * 50)

    # 创建配置
    config = NFCConfig()
    if args.device:
        config.default_device = args.device

    # 创建工具包
    toolkit = NFCToolkit(config)

    try:
        if args.command == 'interactive':
            interactive_mode(toolkit)

        elif args.command == 'diagnose':
            success = toolkit.diagnose()
            sys.exit(0 if success else 1)

        elif args.command == 'read':
            saved_file = toolkit.read_card(args.output)
            print(f"\n下一步可以:")
            print(f"  克隆: python nfc_toolkit.py clone {Path(saved_file).name}")
            print(f"  信息: python nfc_toolkit.py info {Path(saved_file).name}")
            print(f"  交互: python nfc_toolkit.py interactive")

        elif args.command == 'clone':
            success = toolkit.clone_card(args.file)
            if success:
                print("✓ 克隆成功！")
                print(f"验证: python nfc_toolkit.py verify {args.file}")
            else:
                print("✗ 克隆失败")
                sys.exit(1)

        elif args.command == 'verify':
            success = toolkit.verify_card(args.file)
            sys.exit(0 if success else 1)

        elif args.command == 'info':
            card_data = NFCCardData.load_from_file(args.file)
            toolkit._display_card_info(card_data)

        else:
            # 如果没有指定命令，进入交互模式
            if not args.command:
                print("💡 提示: 使用 'python nfc_toolkit.py interactive' 进入交互模式")
                print("或查看帮助: 'python nfc_toolkit.py --help'")
            parser.print_help()

    except KeyboardInterrupt:
        print("\n\n用户中断")
        sys.exit(1)
    except Exception as e:
        logger.error(f"程序执行失败: {e}")
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()