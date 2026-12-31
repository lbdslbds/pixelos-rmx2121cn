# Unofficial, non-A/B realme X7 Pro CN.
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base_telephony.mk)
$(call inherit-product, device/realme/RMX2121CN/device.mk)
$(call inherit-product, vendor/custom/config/common_full_phone.mk)

PRODUCT_NAME := custom_RMX2121CN
PRODUCT_DEVICE := RMX2121CN
PRODUCT_BRAND := realme
PRODUCT_MANUFACTURER := realme
PRODUCT_MODEL := RMX2121
