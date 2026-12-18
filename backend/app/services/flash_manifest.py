from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.models import BuildArtifact, BuildJob, Project

# Default Espressif flash layouts for IDF/PlatformIO/Arduino images.
# Note: bootloader offset differs between classic ESP32 (0x1000) and ESP32-S3 (0x0).
ESP_OFFSETS: dict[str, dict[str, str]] = {
    "esp32": {
        "bootloader": "0x1000",
        "partition_table": "0x8000",
        "ota_data": "0xd000",
        "application": "0x10000",
    },
    "esp32s3": {
        "bootloader": "0x0",
        "partition_table": "0x8000",
        "ota_data": "0xd000",
        "application": "0x10000",
    },
}


def _classify_esp_image(name: str, offsets: dict[str, str]) -> tuple[str, str | None]:
    lowered = name.lower()
    if "bootloader" in lowered:
        return "bootloader", offsets["bootloader"]
    if "partition" in lowered:
        return "partition_table", offsets["partition_table"]
    if "ota_data" in lowered:
        return "ota_data", offsets["ota_data"]
    if lowered.endswith(".bin"):
        return "application", offsets["application"]
    return "debug", None


def _esp_variant(board_key: str, mcu: str, target: str | None) -> str:
    combined = " ".join(part for part in (board_key, mcu, target or "") if part).lower()
    if "s3" in combined:
        return "esp32s3"
    return "esp32"


def build_flash_manifest(
    job: BuildJob,
    project: Project,
    artifacts: list[BuildArtifact],
) -> dict[str, Any]:
    """Build an explicit, board-family-aware flashing manifest for the browser client."""
    snapshot = job.toolchain_snapshot or {}
    board = project.board
    board_key = board.key if board else ""
    board_name = snapshot.get("board_name") or (board.name if board else "Unknown board")
    mcu = board.mcu if board else ""
    metadata = (board.metadata_json if board and isinstance(board.metadata_json, dict) else {})
    architecture = str(metadata.get("architecture") or "")
    environment = project.environment

    images: list[dict[str, Any]] = []
    warnings: list[str] = []

    if environment == "micropython":
        protocol = "micropython-repl-upload"
        transport = "web-serial"
        flash_mode = "file-transfer"
        requires_existing_firmware = True
        reset_strategy = "soft-reset"
        recommended_baud = 115200
        browser_driver_status = "planned"
        warnings.append(
            "MicroPython scripts are transferred to a board already running MicroPython firmware. "
            "Bytecode (.mpy) artifacts do not replace the board firmware image."
        )
        for artifact in artifacts:
            images.append({
                "artifact_id": str(artifact.id),
                "name": artifact.name,
                "artifact_type": artifact.artifact_type,
                "role": "bytecode" if artifact.artifact_type == "mpy" else "source",
                "offset": None,
                "size_bytes": artifact.size_bytes,
                "sha256": artifact.sha256,
                "download_path": f"/api/v1/artifacts/{artifact.id}/download",
            })

    elif "esp32" in board_key.lower() or "esp32" in mcu.lower():
        variant = _esp_variant(board_key, mcu, snapshot.get("esp_idf_target"))
        offsets = ESP_OFFSETS[variant]
        protocol = "esptool-serial"
        transport = "web-serial"
        flash_mode = "multi-image-offsets"
        requires_existing_firmware = False
        reset_strategy = "hard-reset-rts"
        recommended_baud = 460800
        browser_driver_status = "protocol-adapter-required"
        role_order = {"bootloader": 0, "partition_table": 1, "ota_data": 2, "application": 3, "debug": 4}
        has_bootloader = False
        has_partition_table = False

        for artifact in artifacts:
            if artifact.artifact_type == "bin":
                role, offset = _classify_esp_image(artifact.name, offsets)
                if role == "bootloader":
                    has_bootloader = True
                elif role == "partition_table":
                    has_partition_table = True
            else:
                role, offset = "debug", None
            images.append({
                "artifact_id": str(artifact.id),
                "name": artifact.name,
                "artifact_type": artifact.artifact_type,
                "role": role,
                "offset": offset,
                "size_bytes": artifact.size_bytes,
                "sha256": artifact.sha256,
                "download_path": f"/api/v1/artifacts/{artifact.id}/download",
            })
        images.sort(key=lambda item: role_order.get(str(item["role"]), 9))
        if not has_bootloader or not has_partition_table:
            warnings.append(
                f"Expected bootloader ({offsets['bootloader']}) and partition table ({offsets['partition_table']}) "
                f"alongside the application image ({offsets['application']}) for {variant.upper()} full flashing."
            )

    elif environment == "pico" or "rp2040" in mcu.lower() or "rp2350" in mcu.lower():
        protocol = "rp2040-uf2"
        transport = "usb-mass-storage"
        flash_mode = "uf2-copy"
        requires_existing_firmware = False
        reset_strategy = "auto-reboot-after-uf2"
        recommended_baud = 115200
        browser_driver_status = "download-uf2"
        warnings.append(
            "Hold BOOTSEL while connecting the Pico over USB, then copy the downloaded .uf2 file to the RPI-RP2 drive."
        )
        for artifact in artifacts:
            images.append({
                "artifact_id": str(artifact.id),
                "name": artifact.name,
                "artifact_type": artifact.artifact_type,
                "role": "uf2-image" if artifact.artifact_type == "uf2" else "debug",
                "offset": "0x10000000" if artifact.artifact_type == "bin" else None,
                "size_bytes": artifact.size_bytes,
                "sha256": artifact.sha256,
                "download_path": f"/api/v1/artifacts/{artifact.id}/download",
            })

    elif environment == "stm32" or "stm32" in mcu.lower():
        protocol = "stm32-uart-dfu"
        transport = "web-serial-or-webusb"
        flash_mode = "base-address"
        requires_existing_firmware = False
        reset_strategy = "manual-or-dfu-detach"
        recommended_baud = 115200
        browser_driver_status = "protocol-adapter-required"
        for artifact in artifacts:
            images.append({
                "artifact_id": str(artifact.id),
                "name": artifact.name,
                "artifact_type": artifact.artifact_type,
                "role": "application" if artifact.artifact_type in {"bin", "hex"} else "debug",
                "offset": "0x08000000" if artifact.artifact_type == "bin" else None,
                "size_bytes": artifact.size_bytes,
                "sha256": artifact.sha256,
                "download_path": f"/api/v1/artifacts/{artifact.id}/download",
            })

    else:
        protocol = "avr-stk500"
        transport = "web-serial"
        flash_mode = "hex-upload"
        requires_existing_firmware = False
        reset_strategy = "dtr-pulse"
        recommended_baud = 115200
        browser_driver_status = "protocol-adapter-required"
        for artifact in artifacts:
            images.append({
                "artifact_id": str(artifact.id),
                "name": artifact.name,
                "artifact_type": artifact.artifact_type,
                "role": "application" if artifact.artifact_type in {"hex", "bin"} else "debug",
                "offset": "0x0" if artifact.artifact_type in {"hex", "bin"} else None,
                "size_bytes": artifact.size_bytes,
                "sha256": artifact.sha256,
                "download_path": f"/api/v1/artifacts/{artifact.id}/download",
            })

    return {
        "build_id": str(job.id),
        "project_id": str(project.id),
        "environment": environment,
        "board_key": board_key,
        "board_name": board_name,
        "mcu": mcu,
        "architecture": architecture,
        "sdk_name": snapshot.get("sdk_name"),
        "sdk_version": snapshot.get("sdk_version"),
        "protocol": protocol,
        "transport": transport,
        "flash_mode": flash_mode,
        "requires_existing_firmware": requires_existing_firmware,
        "reset_strategy": reset_strategy,
        "recommended_baud": recommended_baud,
        "browser_driver_status": browser_driver_status,
        "images": images,
        "warnings": warnings,
    }
