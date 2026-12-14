from velora import env

config = {
    "default": env("LOG_CHANNEL", "console"),
    "channels": {
        "console": {"driver": "console", "level": env("LOG_LEVEL", "debug")},
        "single": {"driver": "single", "level": env("LOG_LEVEL", "debug")},
        "daily": {"driver": "daily", "level": env("LOG_LEVEL", "debug")},
        "null": {"driver": "null"},
    },
}
