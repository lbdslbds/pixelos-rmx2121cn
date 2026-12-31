# Parse the actual product files with a recorder for the Soong/Kati entry points.
# Not a replacement for breakfast, Soong or VINTF.
SRC_TARGET_DIR := build/make/target
TARGET_COPY_OUT_RAMDISK := ramdisk
inherit-product = $(eval inherited += $(1))
LOCAL_DIR := device/realme/RMX2121CN
include $(LOCAL_DIR)/AndroidProducts.mk
include $(PRODUCT_MAKEFILES)
include $(LOCAL_DIR)/device.mk
include $(LOCAL_DIR)/BoardConfig.mk
.PHONY: check
check:
	@test "$(PRODUCT_NAME)" = custom_RMX2121CN
	@test "$(PRODUCT_DEVICE)" = RMX2121CN
	@test "$(TARGET_KERNEL_VERSION)" = 4.14
	@test "$(BOARD_BOOT_HEADER_VERSION)" = 2
	@test "$(BOARD_KERNEL_PAGESIZE)" = 2048
	@test "$$(( $(BOARD_KERNEL_BASE) + $(BOARD_KERNEL_OFFSET) ))" = "$$((0x40080000))"
	@test "$$(( $(BOARD_KERNEL_BASE) + $(BOARD_RAMDISK_OFFSET) ))" = "$$((0x47c80000))"
	@test "$$(( $(BOARD_KERNEL_BASE) + $(BOARD_DTB_OFFSET) ))" = "$$((0x4bc80000))"
	@test "$(BOARD_SUPER_PARTITION_SIZE)" = 8388608000
	@test "$(BOARD_MAIN_SIZE)" = 8386510848
	@test "$(PRODUCT_EXTRA_VNDK_VERSIONS)" = 31
	@test "$(TARGET_ARCH):$(TARGET_2ND_ARCH)" = arm64:arm
	@grep -q '"$(TARGET_CPU_VARIANT_RUNTIME)"' sources/build/soong/cc/config/arm64_device.go
	@grep -q '"$(TARGET_2ND_CPU_VARIANT_RUNTIME)"' sources/build/soong/cc/config/arm_device.go
	@test "$(words $(inherited))" = 4
	@for p in $(inherited); do test -s "$$p" || test -s "sources/$$p" || exit 1; done
	@for p in $(BOARD_MAIN_PARTITION_LIST); do grep -q "^$$p " $(TARGET_RECOVERY_FSTAB) || exit 1; done
	@grep -q 'fileencryption=aes-256-xts:aes-256-cts:v1' $(TARGET_RECOVERY_FSTAB)
	@grep -q 'custom_.*target' sources/vendor/custom/build/envsetup.sh
	@grep -q 'FSCRYPT_KEY_SPEC_TYPE_DESCRIPTOR' sources/system/vold/KeyUtil.cpp
	@grep -q 'path="prebuilts/vndk/v31"' sources/manifest/default.xml
	@test -d sources/system/sepolicy/private/compat/31.0
	@printf '%s\n' '$(PRODUCT_NAME)' '$(BOARD_MKBOOTIMG_ARGS)' '$(BOARD_MAIN_PARTITION_LIST)'
