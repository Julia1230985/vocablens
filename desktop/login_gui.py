"""Login dialog using tkinter — no terminal needed."""
import json
import os
import tkinter as tk
from tkinter import messagebox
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
    os.chmod(CONFIG_PATH, 0o600)


def is_logged_in():
    config = load_config()
    return bool(config.get("cookies"))


def show_login_dialog(on_success=None):
    """Show a login/register window. Calls on_success() when done."""
    config = load_config()
    server = config.get("server", DEFAULT_SERVER)

    win = tk.Tk()
    win.title("VocabLens")
    win.geometry("360x340")
    win.resizable(False, False)
    win.configure(bg="#F6F4F1")

    # Center on screen
    win.update_idletasks()
    x = (win.winfo_screenwidth() // 2) - 180
    y = (win.winfo_screenheight() // 2) - 170
    win.geometry(f"+{x}+{y}")

    mode = {"current": "login"}

    title_label = tk.Label(win, text="Welcome to VocabLens", font=("SF Pro Text", 18, "bold"),
                           bg="#F6F4F1", fg="#3A3632")
    title_label.pack(pady=(24, 4))

    sub_label = tk.Label(win, text="Log in to sync your vocabulary", font=("SF Pro Text", 12),
                         bg="#F6F4F1", fg="#9B9590")
    sub_label.pack(pady=(0, 16))

    frame = tk.Frame(win, bg="#F6F4F1")
    frame.pack(padx=32, fill="x")

    username_frame = tk.Frame(frame, bg="#F6F4F1")
    tk.Label(username_frame, text="Username", font=("SF Pro Text", 11), bg="#F6F4F1", fg="#9B9590",
             anchor="w").pack(fill="x")
    username_entry = tk.Entry(username_frame, font=("SF Pro Text", 14), relief="solid", bd=1)
    username_entry.pack(fill="x", pady=(2, 8))

    tk.Label(frame, text="Email", font=("SF Pro Text", 11), bg="#F6F4F1", fg="#9B9590",
             anchor="w").pack(fill="x")
    email_entry = tk.Entry(frame, font=("SF Pro Text", 14), relief="solid", bd=1)
    email_entry.pack(fill="x", pady=(2, 8))

    tk.Label(frame, text="Password", font=("SF Pro Text", 11), bg="#F6F4F1", fg="#9B9590",
             anchor="w").pack(fill="x")
    pass_entry = tk.Entry(frame, show="*", font=("SF Pro Text", 14), relief="solid", bd=1)
    pass_entry.pack(fill="x", pady=(2, 12))

    error_label = tk.Label(frame, text="", font=("SF Pro Text", 11), bg="#F6F4F1", fg="#C4807A")
    error_label.pack(fill="x")

    def do_submit():
        email = email_entry.get().strip()
        password = pass_entry.get()
        error_label.config(text="")

        if not email or not password:
            error_label.config(text="All fields required")
            return

        session = requests.Session()

        if mode["current"] == "register":
            username = username_entry.get().strip()
            if not username:
                error_label.config(text="Username required")
                return
            res = session.post(f"{server}/api/auth/register", json={
                "username": username, "email": email, "password": password,
            })
        else:
            res = session.post(f"{server}/api/auth/login", json={
                "email": email, "password": password,
            })

        data = res.json()
        if data.get("error"):
            error_label.config(text=data["error"])
            return

        config = {
            "server": server,
            "cookies": dict(session.cookies),
            "user": data["user"],
        }
        save_config(config)

        win.destroy()
        if on_success:
            on_success()

    btn = tk.Button(frame, text="Log In", font=("SF Pro Text", 14, "bold"),
                    bg="#8B7E74", fg="white", relief="flat", cursor="hand2",
                    command=do_submit)
    btn.pack(fill="x", pady=(8, 8), ipady=6)

    def toggle_mode():
        if mode["current"] == "login":
            mode["current"] = "register"
            title_label.config(text="Create Account")
            sub_label.config(text="Sign up to start learning")
            btn.config(text="Sign Up")
            switch_label.config(text="Already have an account? Log in")
            username_frame.pack(in_=frame, before=email_entry.master.winfo_children()[0],
                                fill="x")
            # Repack username before email
            for w in frame.winfo_children():
                w.pack_forget()
            username_frame.pack(fill="x")
            tk.Label(frame, text="Email", font=("SF Pro Text", 11), bg="#F6F4F1", fg="#9B9590",
                     anchor="w").pack(fill="x")
            email_entry.pack(fill="x", pady=(2, 8))
            tk.Label(frame, text="Password", font=("SF Pro Text", 11), bg="#F6F4F1", fg="#9B9590",
                     anchor="w").pack(fill="x")
            pass_entry.pack(fill="x", pady=(2, 12))
            error_label.pack(fill="x")
            btn.pack(fill="x", pady=(8, 8), ipady=6)
            switch_label.pack()
        else:
            mode["current"] = "login"
            title_label.config(text="Welcome to VocabLens")
            sub_label.config(text="Log in to sync your vocabulary")
            btn.config(text="Log In")
            switch_label.config(text="Don't have an account? Sign up")
            username_frame.pack_forget()

    switch_label = tk.Label(frame, text="Don't have an account? Sign up",
                            font=("SF Pro Text", 11), bg="#F6F4F1", fg="#8B7E74",
                            cursor="hand2")
    switch_label.pack()
    switch_label.bind("<Button-1>", lambda e: toggle_mode())

    # Start in login mode — hide username
    username_frame.pack_forget()

    email_entry.focus_set()
    pass_entry.bind("<Return>", lambda e: do_submit())

    win.mainloop()
