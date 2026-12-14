from velora import env

config = {
    "default": env("FILESYSTEM_DISK", "local"),
    "disks": {
        "local": {"driver": "local"},
        "memory": {"driver": "memory"},
    },
}
