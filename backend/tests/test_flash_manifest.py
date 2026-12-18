import unittest
import uuid
from types import SimpleNamespace

from app.services.flash_manifest import build_flash_manifest


def _artifact(name: str, artifact_type: str, size: int = 1024):
    return SimpleNamespace(
        id=uuid.uuid4(),
        name=name,
        artifact_type=artifact_type,
        size_bytes=size,
        sha256="a" * 64,
    )


def _job(environment: str, board_key: str, mcu: str, target: str | None = None):
    board = SimpleNamespace(
        key=board_key,
        name=board_key,
        mcu=mcu,
        metadata_json={"architecture": "test"},
    )
    project = SimpleNamespace(
        id=uuid.uuid4(),
        environment=environment,
        board=board,
    )
    job = SimpleNamespace(
        id=uuid.uuid4(),
        toolchain_snapshot={
            "board_name": board_key,
            "sdk_name": "Test SDK",
            "sdk_version": "1.0.0",
            "esp_idf_target": target,
        },
    )
    return job, project


class FlashManifestTests(unittest.TestCase):
    def test_esp32_classic_offsets(self) -> None:
        job, project = _job("esp_idf", "esp32-devkit-v1", "ESP32-WROOM-32", "esp32")
        artifacts = [
            _artifact("firmware.bin", "bin"),
            _artifact("partition-table.bin", "bin"),
            _artifact("bootloader.bin", "bin"),
            _artifact("firmware.elf", "elf"),
        ]
        manifest = build_flash_manifest(job, project, artifacts)
        self.assertEqual(manifest["protocol"], "esptool-serial")
        by_role = {item["role"]: item["offset"] for item in manifest["images"]}
        self.assertEqual(by_role["bootloader"], "0x1000")
        self.assertEqual(by_role["partition_table"], "0x8000")
        self.assertEqual(by_role["application"], "0x10000")
        self.assertEqual(manifest["images"][0]["role"], "bootloader")

    def test_esp32_s3_bootloader_offset_is_zero(self) -> None:
        job, project = _job("esp_idf", "esp32-s3-devkitc-1", "ESP32-S3", "esp32s3")
        artifacts = [
            _artifact("bootloader.bin", "bin"),
            _artifact("partition-table.bin", "bin"),
            _artifact("app.bin", "bin"),
        ]
        manifest = build_flash_manifest(job, project, artifacts)
        by_role = {item["role"]: item["offset"] for item in manifest["images"]}
        self.assertEqual(by_role["bootloader"], "0x0")
        self.assertEqual(by_role["application"], "0x10000")

    def test_pico_uses_uf2_copy(self) -> None:
        job, project = _job("pico", "raspberry-pi-pico", "RP2040")
        manifest = build_flash_manifest(job, project, [_artifact("blink.uf2", "uf2")])
        self.assertEqual(manifest["protocol"], "rp2040-uf2")
        self.assertEqual(manifest["transport"], "usb-mass-storage")
        self.assertEqual(manifest["images"][0]["role"], "uf2-image")

    def test_stm32_base_address(self) -> None:
        job, project = _job("stm32", "nucleo-f446re", "STM32F446RE")
        manifest = build_flash_manifest(job, project, [_artifact("firmware.bin", "bin")])
        self.assertEqual(manifest["protocol"], "stm32-uart-dfu")
        self.assertEqual(manifest["images"][0]["offset"], "0x08000000")

    def test_micropython_marks_existing_firmware_required(self) -> None:
        job, project = _job("micropython", "esp32-devkit-v1", "ESP32-WROOM-32")
        manifest = build_flash_manifest(job, project, [_artifact("main.mpy", "mpy")])
        self.assertEqual(manifest["protocol"], "micropython-repl-upload")
        self.assertTrue(manifest["requires_existing_firmware"])


if __name__ == "__main__":
    unittest.main()
