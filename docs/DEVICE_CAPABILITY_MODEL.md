# Device Capability Model

Implemented in `backend/app/hardware/capabilities.py` (`CAPABILITY_REGISTRY`, 23 standardized capabilities):
1. `on_off`, 2. `brightness`, 3. `color_control`, 4. `color_temperature`, 5. `temperature_sensor`, 6. `humidity_sensor`, 7. `motion_sensor`, 8. `occupancy_sensor`, 9. `contact_sensor`, 10. `lock`, 11. `cover`, 12. `fan_control`, 13. `thermostat`, 14. `energy_monitoring`, 15. `power_monitoring`, 16. `water_leak_detection`, 17. `smoke_detection`, 18. `air_quality`, 19. `camera`, 20. `media_playback`, 21. `scene_control`, 22. `battery_level`, 23. `custom_capability`.

Every `Device` stores `integration_id`, `native_device_id`, `manufacturer`, `model`, `firmware_version`, `capabilities`, `supported_commands`, `health_status`, and `metadata_json`. Unsupported commands are rejected before dispatch; high-risk actions (`lock/unlock`, `alarm/disarm`, garage `cover/open_cover`) require `confirmed=True`.
