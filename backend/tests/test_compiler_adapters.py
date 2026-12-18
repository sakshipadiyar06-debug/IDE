import unittest

from app.compiler.adapters.common import AdapterError
from app.compiler.contracts import BuildProfile
from app.compiler.manager import CompilerManager

PINNED_IMAGE = "ghcr.io/example/toolchain@sha256:" + ("a" * 64)


class CompilerManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = CompilerManager()

    def test_rejects_unpinned_image(self) -> None:
        profile = BuildProfile(
            key="arduino-uno-r3",
            environment="arduino",
            toolchain_image="ghcr.io/example/arduino:latest",
            board_key="arduino-uno-r3",
            board_fqbn="arduino:avr:uno",
        )
        with self.assertRaises(AdapterError):
            self.manager.create_plan("arduino", {"Firmware.ino"}, profile)

    def test_arduino_plan(self) -> None:
        profile = BuildProfile(
            key="arduino-uno-r3",
            environment="arduino",
            toolchain_image=PINNED_IMAGE,
            board_key="arduino-uno-r3",
            board_fqbn="arduino:avr:uno",
        )
        plan = self.manager.create_plan("arduino", {"Firmware.ino", "helpers.h"}, profile)
        self.assertEqual(plan.compile_commands[0][0], "arduino-cli")
        self.assertIn("hex", plan.artifact_types)

    def test_platformio_plan_requires_src(self) -> None:
        profile = BuildProfile(
            key="pio-esp32",
            environment="platformio",
            toolchain_image=PINNED_IMAGE,
            board_key="esp32-devkit-v1",
            platformio_environment="esp32dev",
        )
        with self.assertRaises(AdapterError):
            self.manager.create_plan("platformio", {"platformio.ini", "main.cpp"}, profile)
        plan = self.manager.create_plan("platformio", {"platformio.ini", "src/main.cpp"}, profile)
        self.assertEqual(plan.compile_commands[0][0], "pio")

    def test_esp_idf_plan(self) -> None:
        profile = BuildProfile(
            key="esp-idf-esp32s3",
            environment="esp_idf",
            toolchain_image=PINNED_IMAGE,
            board_key="esp32-s3-devkitc-1",
            esp_idf_target="esp32s3",
        )
        plan = self.manager.create_plan("esp_idf", {"CMakeLists.txt", "main/main.c"}, profile)
        self.assertEqual(plan.compile_commands[0][-1], "esp32s3")
        self.assertEqual(plan.compile_commands[1][-1], "build")

    def test_stm32_requires_startup_and_linker(self) -> None:
        profile = BuildProfile(
            key="stm32-nucleo-f446re",
            environment="stm32",
            toolchain_image=PINNED_IMAGE,
            board_key="nucleo-f446re",
            cmake_toolchain_file="/opt/arm-gnu-toolchain/share/cmake/arm-none-eabi.cmake",
        )
        with self.assertRaises(AdapterError):
            self.manager.create_plan("stm32", {"Makefile", "src/main.c"}, profile)
        plan = self.manager.create_plan(
            "stm32",
            {"Makefile", "src/main.c", "startup_stm32f446xx.S", "STM32F446RETx_FLASH.ld"},
            profile,
        )
        self.assertEqual(plan.compile_commands[0][0], "make")

    def test_pico_plan(self) -> None:
        profile = BuildProfile(
            key="pico-sdk-pico",
            environment="pico",
            toolchain_image=PINNED_IMAGE,
            board_key="raspberry-pi-pico",
            pico_sdk_path="/opt/pico-sdk",
            pico_board="pico",
        )
        plan = self.manager.create_plan("pico", {"CMakeLists.txt", "src/main.c"}, profile)
        self.assertIn("uf2", plan.artifact_types)

    def test_micropython_file_transfer_mode(self) -> None:
        profile = BuildProfile(
            key="micropython-esp32",
            environment="micropython",
            toolchain_image=PINNED_IMAGE,
            board_key="esp32-devkit-v1",
            compile_mpy=False,
        )
        plan = self.manager.create_plan("micropython", {"boot.py", "main.py"}, profile)
        self.assertTrue(plan.deployment_required)
        self.assertEqual(plan.compile_commands, ())

    def test_rejects_path_traversal(self) -> None:
        profile = BuildProfile(
            key="arduino-uno-r3",
            environment="arduino",
            toolchain_image=PINNED_IMAGE,
            board_key="arduino-uno-r3",
            board_fqbn="arduino:avr:uno",
        )
        with self.assertRaises(AdapterError):
            self.manager.create_plan("arduino", {"../Firmware.ino"}, profile)


if __name__ == "__main__":
    unittest.main()
