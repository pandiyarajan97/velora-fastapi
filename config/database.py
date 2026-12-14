from velora import env

config = {
    "default": env("DB_CONNECTION", "sqlite"),
    "connections": {
        "sqlite": {
            "url": env("DB_URL", "sqlite:///database/database.sqlite"),
            "echo": False,
        },
        "testing": {
            "url": "sqlite:///:memory:",
            "echo": False,
        },
    },
}
