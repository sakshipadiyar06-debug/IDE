import { api, type FlashManifest } from "../api";

export type FlashPreparationResult = {
  manifest: FlashManifest;
  verifiedFiles: {
    artifactId: string;
    name: string;
    role: string;
    offset: string | null;
    sizeBytes: number;
    sha256: string;
    verified: boolean;
  }[];
  nextStepMessage: string;
  cliCommandHint: string;
};

async function sha256Hex(buffer: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest))
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

function buildCliHint(manifest: FlashManifest): string {
  const flashable = manifest.images.filter((image) => image.role !== "debug");
  if (manifest.protocol === "esptool-serial") {
    const chip = manifest.board_key.includes("s3") || manifest.mcu.toLowerCase().includes("s3") ? "esp32s3" : "esp32";
    const pairs = flashable
      .filter((image) => image.offset)
      .map((image) => `${image.offset} ${image.name}`)
      .join(" ");
    return `esptool.py --chip ${chip} --baud ${manifest.recommended_baud} write_flash ${pairs || "<offset> <firmware.bin>"}`;
  }
  if (manifest.protocol === "rp2040-uf2") {
    const uf2 = flashable.find((image) => image.artifact_type === "uf2");
    return uf2
      ? `Hold BOOTSEL, plug in the Pico, and copy ${uf2.name} onto the RPI-RP2 drive.`
      : "Download the build artifacts and flash according to the Pico SDK documentation.";
  }
  if (manifest.protocol === "stm32-uart-dfu") {
    const bin = flashable.find((image) => image.artifact_type === "bin");
    return bin
      ? `st-flash write ${bin.name} 0x08000000`
      : "Use STM32CubeProgrammer or OpenOCD with the downloaded firmware image.";
  }
  if (manifest.protocol === "avr-stk500") {
    const hex = flashable.find((image) => image.artifact_type === "hex");
    return hex
      ? `avrdude -p atmega328p -c arduino -P <PORT> -b ${manifest.recommended_baud} -D -U flash:w:${hex.name}:i`
      : "Flash the downloaded firmware using your board's Arduino/AVR uploader.";
  }
  return "mpremote connect <PORT> cp main.py :main.py";
}

/**
 * Fetches the authoritative flash manifest, downloads every non-debug artifact
 * into browser memory, and validates SHA-256 checksums before any USB transfer.
 *
 * This module never fakes a successful hardware flash. Browser wire-protocol
 * adapters (e.g. esptool-js for ESP32/S3) plug into this verified payload.
 */
export async function prepareVerifiedFlashPayload(
  buildId: string,
  onProgress?: (message: string) => void,
): Promise<FlashPreparationResult> {
  onProgress?.("Fetching board-specific flashing manifest…");
  const manifest = await api.getFlashManifest(buildId);
  const targetImages = manifest.images.filter((image) => image.role !== "debug");
  const verifiedFiles: FlashPreparationResult["verifiedFiles"] = [];

  for (const image of targetImages) {
    onProgress?.(`Downloading and verifying ${image.name}…`);
    const bytes = await api.fetchArtifactBytes(image.artifact_id);
    const actualHash = await sha256Hex(bytes);
    if (actualHash !== image.sha256) {
      throw new Error(`Checksum mismatch for ${image.name}. Flash aborted for safety.`);
    }
    verifiedFiles.push({
      artifactId: image.artifact_id,
      name: image.name,
      role: image.role,
      offset: image.offset,
      sizeBytes: bytes.byteLength,
      sha256: actualHash,
      verified: true,
    });
  }

  let nextStepMessage: string;
  if (manifest.protocol === "rp2040-uf2") {
    nextStepMessage =
      "All UF2 checksums verified. Direct Web Serial flashing is not used for RP2040 BOOTSEL mode—download the .uf2 file and copy it to the RPI-RP2 drive.";
  } else if (manifest.protocol === "micropython-repl-upload") {
    nextStepMessage =
      "MicroPython uses file transfer over REPL to a board already running MicroPython firmware. Use the Artifacts panel to download or run mpremote.";
  } else {
    nextStepMessage =
      `Verified ${verifiedFiles.length} image(s) for ${manifest.board_name} (${manifest.protocol}). `
      + "Wire-level browser flashing driver is not bundled yet; no bytes were written to the board. "
      + "Use the verified download or the CLI command below, or open the Serial Monitor after flashing.";
  }

  return {
    manifest,
    verifiedFiles,
    nextStepMessage,
    cliCommandHint: buildCliHint(manifest),
  };
}
