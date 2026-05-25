"""One-time login to VocabLens. Saves session cookie locally."""
import json
import os
import sys
import getpass
import requests

CONFIG_PATH = os.path.expanduser("~/.vocablens_desktop.json")
DEFAULT_SERVER = "https://vocablens.onrender.com"


def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH) as f:
            return json.load(f)
    return {}


def save_config(config):
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f)
    os.chmod(CONFIG_PATH, 0o600)  # owner-only read/write


def login():
    config = load_config()
    server = config.get("server", DEFAULT_SERVER)

    print("VocabLens Desktop Login")
    print(f"Server: {server}")
    print()

    email = input("Email: ").strip()
    password = getpass.getpass("Password: ")

    session = requests.Session()
    res = session.post(f"{server}/api/auth/login", json={
        "email": email,
        "password": password,
    })

    if res.status_code != 200:
        data = res.json()
        print(f"Login failed: {data.get('error', 'unknown error')}")
        sys.exit(1)

    data = res.json()
    cookies = dict(session.cookies)

    config["server"] = server
    config["cookies"] = cookies
    config["user"] = data["user"]
    save_config(config)

    print(f"Logged in as {data['user']['username']}. Config saved to {CONFIG_PATH}")


if __name__ == "__main__":
    login()
