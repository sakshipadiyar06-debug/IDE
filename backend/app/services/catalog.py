from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Board, SdkBoardCompatibility, SdkRegistry


BOARDS = [
    {
        "key": "arduino-uno-r3",
        "vendor": "Arduino",
        "name": "Arduino Uno R3",
        "mcu": "ATmega328P",
        "metadata": {"supported_environments": ["arduino", "platformio"], "architecture": "AVR", "flash_kb": 32},
    },
    {
        "key": "esp32-devkit-v1",
        "vendor": "Espressif",
        "name": "ESP32 DevKit V1",
        "mcu": "ESP32-WROOM-32",
        "metadata": {"supported_environments": ["arduino", "platformio", "esp_idf", "micropython"], "architecture": "Xtensa LX6"},
    },
    {
        "key": "esp32-s3-devkitc-1",
        "vendor": "Espressif",
        "name": "ESP32-S3-DevKitC-1",
        "mcu": "ESP32-S3",
        "metadata": {"supported_environments": ["arduino", "platformio", "esp_idf", "micropython"], "architecture": "Xtensa LX7"},
    },
    {
        "key": "nucleo-f446re",
        "vendor": "STMicroelectronics",
        "name": "NUCLEO-F446RE",
        "mcu": "STM32F446RE",
        "metadata": {"supported_environments": ["stm32", "micropython"], "architecture": "Arm Cortex-M4", "flash_kb": 512},
    },
    {
        "key": "raspberry-pi-pico",
        "vendor": "Raspberry Pi",
        "name": "Raspberry Pi Pico",
        "mcu": "RP2040",
        "metadata": {"supported_environments": ["pico", "micropython"], "architecture": "Arm Cortex-M0+", "flash_mb": 2},
    },
    {
        "key": "raspberry-pi-pico-w",
        "vendor": "Raspberry Pi",
        "name": "Raspberry Pi Pico W",
        "mcu": "RP2040",
        "metadata": {"supported_environments": ["pico", "micropython"], "architecture": "Arm Cortex-M0+", "wireless": True, "flash_mb": 2},
    },
    {
        "key": "raspberry-pi-pico-2",
        "vendor": "Raspberry Pi",
        "name": "Raspberry Pi Pico 2",
        "mcu": "RP2350",
        "metadata": {"supported_environments": ["pico", "micropython"], "architecture": "Arm Cortex-M33 or RISC-V", "flash_mb": 4},
    },
]


def _profile(key: str, board_key: str, label: str, **settings: object) -> dict[str, object]:
    return {"key": key, "board_key": board_key, "label": label, "settings": settings}


SDKS = [
    {
        "name": "Arduino CLI",
        "version": "1.6.0",
        "framework": "Arduino",
        "toolchain": "arduino-cli",
        "compiler_version": None,
        "toolchain_location": "/opt/arduino-cli",
        "required_dependencies": ["arduino:avr@1.8.8", "esp32:esp32@3.3.12"],
        "build_commands": [["arduino-cli", "compile", "--fqbn", "<registered-fqbn>", "--build-path", "/workspace/build", "--output-dir", "/workspace/output", "/workspace/project"]],
        "output_artifacts": ["bin", "hex", "elf"],
        "build_profiles": {
            "environment": "arduino",
            "profiles": [
                _profile("arduino-uno-r3", "arduino-uno-r3", "Uno R3 · AVR", board_fqbn="arduino:avr:uno"),
                _profile("arduino-esp32-devkit", "esp32-devkit-v1", "ESP32 DevKit · ESP32 core", board_fqbn="esp32:esp32:esp32"),
                _profile("arduino-esp32-s3", "esp32-s3-devkitc-1", "ESP32-S3 DevKitC-1", board_fqbn="esp32:esp32:esp32s3"),
            ],
        },
        "manifest": {"release_source": "https://github.com/arduino/arduino-cli/releases/tag/v1.6.0"},
        "board_keys": ["arduino-uno-r3", "esp32-devkit-v1", "esp32-s3-devkitc-1"],
    },
    {
        "name": "PlatformIO Core",
        "version": "6.2.0",
        "framework": "PlatformIO",
        "toolchain": "platformio-core",
        "compiler_version": None,
        "toolchain_location": "/opt/platformio",
        "required_dependencies": ["espressif32@7.1.3", "atmelavr@5.3.0"],
        "build_commands": [["pio", "run", "--project-dir", "/workspace/project", "--environment", "<registered-environment>"]],
        "output_artifacts": ["bin", "hex", "elf"],
        "build_profiles": {
            "environment": "platformio",
            "profiles": [
                _profile("platformio-uno-r3", "arduino-uno-r3", "Uno R3 · PlatformIO", platformio_environment="uno"),
                _profile("platformio-esp32-devkit", "esp32-devkit-v1", "ESP32 DevKit · PlatformIO", platformio_environment="esp32dev"),
                _profile("platformio-esp32-s3", "esp32-s3-devkitc-1", "ESP32-S3 DevKitC-1 · PlatformIO", platformio_environment="esp32-s3-devkitc-1"),
            ],
        },
        "manifest": {"release_source": "https://github.com/platformio/platformio-core/releases/tag/v6.2.0"},
        "board_keys": ["arduino-uno-r3", "esp32-devkit-v1", "esp32-s3-devkitc-1"],
    },
    {
        "name": "ESP-IDF",
        "version": "6.1.1",
        "framework": "ESP-IDF",
        "toolchain": "idf.py",
        "compiler_version": None,
        "toolchain_location": "/opt/esp/idf",
        "required_dependencies": ["ESP-IDF managed tools for 6.1.1"],
        "build_commands": [["idf.py", "-C", "/workspace/project", "-B", "/workspace/build", "build"]],
        "output_artifacts": ["bin", "elf"],
        "build_profiles": {
            "environment": "esp_idf",
            "profiles": [
                _profile("esp-idf-esp32", "esp32-devkit-v1", "ESP32 DevKit · ESP32", esp_idf_target="esp32"),
                _profile("esp-idf-esp32-s3", "esp32-s3-devkitc-1", "ESP32-S3 DevKitC-1", esp_idf_target="esp32s3"),
            ],
        },
        "manifest": {"release_source": "https://github.com/espressif/esp-idf/releases/tag/v6.1.1"},
        "board_keys": ["esp32-devkit-v1", "esp32-s3-devkitc-1"],
    },
    {
        "name": "Arm GNU Toolchain",
        "version": "15.3.rel1",
        "framework": "STM32 CMake/Make",
        "toolchain": "arm-none-eabi-gcc",
        "compiler_version": "15.3.rel1",
        "toolchain_location": "/opt/arm-gnu-toolchain",
        "required_dependencies": ["STM32CubeF4@1.28.2", "CMSIS device and core headers"],
        "build_commands": [["cmake", "-S", "/workspace/project", "-B", "/workspace/build", "-DCMAKE_TOOLCHAIN_FILE=<registered-toolchain-file>"], ["cmake", "--build", "/workspace/build", "--parallel", "2"]],
        "output_artifacts": ["elf", "hex", "bin", "map"],
        "build_profiles": {
            "environment": "stm32",
            "profiles": [
                _profile("stm32-nucleo-f446re", "nucleo-f446re", "NUCLEO-F446RE · Cortex-M4", cmake_toolchain_file="/opt/arm-gnu-toolchain/share/cmake/arm-none-eabi.cmake"),
            ],
        },
        "manifest": {"release_source": "https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads"},
        "board_keys": ["nucleo-f446re"],
    },
    {
        "name": "MicroPython",
        "version": "1.29.0",
        "framework": "MicroPython",
        "toolchain": "mpy-cross (optional)",
        "compiler_version": "mpy-cross 1.29.0",
        "toolchain_location": "/opt/micropython",
        "required_dependencies": ["Board-specific MicroPython firmware and frozen libraries"],
        "build_commands": [["mpy-cross", "-o", "/workspace/output/<module>.mpy", "/workspace/project/<module>.py"]],
        "output_artifacts": ["mpy"],
        "build_profiles": {
            "environment": "micropython",
            "profiles": [
                _profile("micropython-esp32", "esp32-devkit-v1", "ESP32 DevKit · ESP32 port", compile_mpy=False, firmware_family="ESP32"),
                _profile("micropython-esp32-s3", "esp32-s3-devkitc-1", "ESP32-S3 DevKitC-1", compile_mpy=False, firmware_family="ESP32-S3"),
                _profile("micropython-stm32-f446re", "nucleo-f446re", "NUCLEO-F446RE · STM32 port", compile_mpy=False, firmware_family="STM32"),
                _profile("micropython-pico", "raspberry-pi-pico", "Raspberry Pi Pico · RP2 port", compile_mpy=False, firmware_family="RP2040"),
                _profile("micropython-pico-w", "raspberry-pi-pico-w", "Raspberry Pi Pico W · RP2 port", compile_mpy=False, firmware_family="RP2040"),
                _profile("micropython-pico-2", "raspberry-pi-pico-2", "Raspberry Pi Pico 2 · RP2 port", compile_mpy=False, firmware_family="RP2350"),
            ],
        },
        "manifest": {"release_source": "https://github.com/micropython/micropython/releases/tag/v1.29.0", "source_upload_is_separate": True},
        "board_keys": ["esp32-devkit-v1", "esp32-s3-devkitc-1", "nucleo-f446re", "raspberry-pi-pico", "raspberry-pi-pico-w", "raspberry-pi-pico-2"],
    },
    {
        "name": "Raspberry Pi Pico SDK",
        "version": "2.3.1",
        "framework": "Pico SDK C/C++",
        "toolchain": "CMake + Arm GCC",
        "compiler_version": "GCC 15.3.1",
        "toolchain_location": "/opt/pico-sdk",
        "required_dependencies": ["Raspberry Pi Pico SDK submodules", "Arm embedded toolchain"],
        "build_commands": [["cmake", "-S", "/workspace/project", "-B", "/workspace/build", "-DPICO_SDK_PATH=<registered-sdk-path>", "-DPICO_BOARD=<registered-board>"], ["cmake", "--build", "/workspace/build", "--parallel", "2"]],
        "output_artifacts": ["uf2", "elf", "bin"],
        "build_profiles": {
            "environment": "pico",
            "profiles": [
                _profile("pico-sdk-pico", "raspberry-pi-pico", "Pico · RP2040", pico_sdk_path="/opt/pico-sdk", pico_board="pico"),
                _profile("pico-sdk-pico-w", "raspberry-pi-pico-w", "Pico W · RP2040", pico_sdk_path="/opt/pico-sdk", pico_board="pico_w"),
                _profile("pico-sdk-pico-2", "raspberry-pi-pico-2", "Pico 2 · RP2350", pico_sdk_path="/opt/pico-sdk", pico_board="pico2"),
            ],
        },
        "manifest": {"release_source": "https://github.com/raspberrypi/pico-sdk/releases/tag/2.3.1"},
        "board_keys": ["raspberry-pi-pico", "raspberry-pi-pico-w", "raspberry-pi-pico-2"],
    },
]


def seed_catalog(db: Session) -> None:
    """Insert the starter catalog without overwriting administrator-edited records."""
    boards_by_key: dict[str, Board] = {}
    for values in BOARDS:
        board = db.scalar(select(Board).where(Board.key == values["key"]))
        if board is None:
            board = Board(
                key=values["key"],
                vendor=values["vendor"],
                name=values["name"],
                mcu=values["mcu"],
                metadata_json=values["metadata"],
            )
            db.add(board)
            db.flush()
        boards_by_key[board.key] = board

    for values in SDKS:
        sdk = db.scalar(
            select(SdkRegistry).where(
                SdkRegistry.name == values["name"],
                SdkRegistry.version == values["version"],
                SdkRegistry.framework == values["framework"],
            )
        )
        if sdk is None:
            sdk = SdkRegistry(
                name=values["name"],
                version=values["version"],
                framework=values["framework"],
                toolchain=values["toolchain"],
                compiler_version=values["compiler_version"],
                toolchain_location=values["toolchain_location"],
                required_dependencies=values["required_dependencies"],
                build_commands=values["build_commands"],
                output_artifacts=values["output_artifacts"],
                build_profiles=values["build_profiles"],
                manifest=values["manifest"],
            )
            db.add(sdk)
            db.flush()
        existing_board_ids = set(db.scalars(select(SdkBoardCompatibility.board_id).where(SdkBoardCompatibility.sdk_id == sdk.id)).all())
        for board_key in values["board_keys"]:
            board = boards_by_key[board_key]
            if board.id not in existing_board_ids:
                db.add(SdkBoardCompatibility(sdk_id=sdk.id, board_id=board.id))
    db.commit()
