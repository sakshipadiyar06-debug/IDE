import hashlib
import logging
import uuid

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Project, ProjectFile
from app.storage.object_store import ObjectStorage, ObjectStorageError

logger = logging.getLogger(__name__)

TEMPLATES: dict[str, dict[str, str]] = {
    "arduino": {
        "Firmware.ino": """void setup() {
  Serial.begin(115200);
}

void loop() {
  // Add your firmware logic here.
}
""",
    },
    "platformio": {
        "platformio.ini": """[env:uno]
platform = atmelavr
board = uno
framework = arduino

[env:esp32dev]
platform = espressif32
board = esp32dev
framework = arduino

[env:esp32-s3-devkitc-1]
platform = espressif32
board = esp32-s3-devkitc-1
framework = arduino
""",
        "src/main.cpp": """#include <Arduino.h>

void setup() {
  Serial.begin(115200);
}

void loop() {
  // Add your firmware logic here.
  delay(1000);
}
""",
    },
    "esp_idf": {
        "CMakeLists.txt": """cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(firmware_starter)
""",
        "main/CMakeLists.txt": "idf_component_register(SRCS \"main.c\" INCLUDE_DIRS \".\")\n",
        "main/main.c": """#include <stdio.h>
#include \"freertos/FreeRTOS.h\"
#include \"freertos/task.h\"

void app_main(void) {
    while (1) {
        printf(\"Cloud Firmware Studio starter\\n\");
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
""",
    },
    "stm32": {
        "Makefile": """BUILD_DIR ?= ../build
CC = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
CFLAGS = -mcpu=cortex-m4 -mthumb -mfloat-abi=hard -mfpu=fpv4-sp-d16 -Os -ffunction-sections -fdata-sections -Wall -Wextra -std=c11
LDFLAGS = -T STM32F446RETx_FLASH.ld -Wl,--gc-sections -Wl,-Map=$(BUILD_DIR)/firmware.map --specs=nosys.specs
SOURCES = src/main.c startup_stm32f446xx.S

.PHONY: all clean
all: $(BUILD_DIR)/firmware.elf $(BUILD_DIR)/firmware.hex $(BUILD_DIR)/firmware.bin

$(BUILD_DIR)/firmware.elf: $(SOURCES) STM32F446RETx_FLASH.ld
\tmkdir -p $(BUILD_DIR)
\t$(CC) $(CFLAGS) $(SOURCES) $(LDFLAGS) -o $@

$(BUILD_DIR)/firmware.hex: $(BUILD_DIR)/firmware.elf
\t$(OBJCOPY) -O ihex $< $@

$(BUILD_DIR)/firmware.bin: $(BUILD_DIR)/firmware.elf
\t$(OBJCOPY) -O binary $< $@

clean:
\trm -rf $(BUILD_DIR)
""",
        "src/main.c": """#include <stdint.h>

#define RCC_AHB1ENR (*(volatile uint32_t *)0x40023830u)
#define GPIOA_MODER (*(volatile uint32_t *)0x40020000u)
#define GPIOA_ODR   (*(volatile uint32_t *)0x40020014u)

int main(void) {
    RCC_AHB1ENR |= 1u;
    GPIOA_MODER = (GPIOA_MODER & ~(3u << 10)) | (1u << 10);
    for (;;) {
        GPIOA_ODR ^= (1u << 5);
        for (volatile uint32_t delay = 0; delay < 600000u; ++delay) { }
    }
}
""",
        "startup_stm32f446xx.S": """.syntax unified
.cpu cortex-m4
.thumb
.global g_pfnVectors
.global Reset_Handler
.section .isr_vector,\"a\",%progbits
g_pfnVectors:
  .word _estack
  .word Reset_Handler
  .rept 14
  .word Default_Handler
  .endr

.section .text.Reset_Handler,\"ax\",%progbits
.type Reset_Handler,%function
Reset_Handler:
  ldr r0, =_sidata
  ldr r1, =_sdata
  ldr r2, =_edata
1:
  cmp r1, r2
  bcs 2f
  ldr r3, [r0], #4
  str r3, [r1], #4
  b 1b
2:
  ldr r1, =_sbss
  ldr r2, =_ebss
  movs r3, #0
3:
  cmp r1, r2
  bcs 4f
  str r3, [r1], #4
  b 3b
4:
  bl main
5:
  b 5b

.section .text.Default_Handler,\"ax\",%progbits
.type Default_Handler,%function
Default_Handler:
  b Default_Handler
""",
        "STM32F446RETx_FLASH.ld": """ENTRY(Reset_Handler)
_estack = ORIGIN(RAM) + LENGTH(RAM);
MEMORY
{
  FLASH (rx)  : ORIGIN = 0x08000000, LENGTH = 512K
  RAM   (xrw) : ORIGIN = 0x20000000, LENGTH = 128K
}
SECTIONS
{
  .isr_vector : { KEEP(*(.isr_vector)) } > FLASH
  .text : { *(.text*) *(.rodata*) . = ALIGN(4); _etext = .; } > FLASH
  _sidata = LOADADDR(.data);
  .data : { . = ALIGN(4); _sdata = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
  .bss : { . = ALIGN(4); _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
}
""",
    },
    "pico": {
        "CMakeLists.txt": """cmake_minimum_required(VERSION 3.13)
include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)
project(firmware_starter C CXX ASM)
pico_sdk_init()
add_executable(firmware_starter src/main.c)
target_link_libraries(firmware_starter pico_stdlib)
pico_add_extra_outputs(firmware_starter)
""",
        "src/main.c": """#include <stdio.h>
#include \"pico/stdlib.h\"

int main(void) {
    stdio_init_all();
    while (true) {
        printf(\"Cloud Firmware Studio starter\\n\");
        sleep_ms(1000);
    }
}
""",
    },
    "micropython": {
        "boot.py": "# Optional startup configuration for your MicroPython board.\n",
        "main.py": """from time import sleep

while True:
    print("Cloud Firmware Studio starter")
    sleep(1)
""",
    },
}


def seed_project_template(db: Session, project: Project, template: str, storage: ObjectStorage) -> list[str]:
    if template == "blank":
        return []
    files = TEMPLATES.get(project.environment)
    if files is None:
        raise ValueError("No starter template is registered for this environment")
    max_files = get_settings().max_project_files
    if len(files) > max_files:
        raise ValueError("Starter template exceeds the configured project file limit")

    if len(files) > max_files:
        raise ValueError("Starter template exceeds the configured project file limit")
    created_keys: list[str] = []
    directories: dict[str, ProjectFile] = {}
    try:
        for path, text in files.items():
            parent_id = None
            parent_path = ""
            segments = path.split("/")
            for segment in segments[:-1]:
                parent_path = f"{parent_path}/{segment}".strip("/")
                directory = directories.get(parent_path)
                if directory is None:
                    directory = ProjectFile(
                        project_id=project.id,
                        parent_id=parent_id,
                        path=parent_path,
                        name=segment,
                        is_directory=True,
                        size_bytes=0,
                    )
                    directories[parent_path] = directory
                    db.add(directory)
                    db.flush()
                parent_id = directory.id

            content = text.encode("utf-8")
            if len(content) > get_settings().max_project_file_bytes:
                raise ValueError(f"Starter file '{path}' exceeds the configured file size limit")
            file_id = uuid.uuid4()
            object_key = f"{project.id}/{file_id}"
            storage.put(object_key, content)
            created_keys.append(object_key)
            db.add(ProjectFile(
                id=file_id,
                project_id=project.id,
                parent_id=parent_id,
                path=path,
                name=segments[-1],
                is_directory=False,
                object_key=object_key,
                size_bytes=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
            ))
        return created_keys
    except Exception:
        for key in created_keys:
            try:
                storage.delete(key)
            except ObjectStorageError:
                logger.warning("Could not clean up a partially created starter project file")
        raise
