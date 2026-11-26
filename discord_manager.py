"""
Manages one background Discord client per saved account.

Each account gets its own thread running its own asyncio event loop and its
own discord.Client (discord.py-self). This lets several accounts log in and
sit in voice channels independently, controlled from the Flask app.
"""

import asyncio
import threading
import time
import traceback

import discord


class AccountWorker:
    """Runs one account's discord.Client on a dedicated thread + event loop."""

    def __init__(self, account_id: str, token: str, label: str):
        self.account_id = account_id
        self.token = token
        self.label = label

        self.loop: asyncio.AbstractEventLoop | None = None
        self.thread: threading.Thread | None = None
        self.client: discord.Client | None = None

        self.status = "offline"        # offline | connecting | online | in_voice | error
        self.status_detail = ""
        self.user_tag = ""
        self.lock = threading.Lock()

        self._stop_requested = False
        self._target_guild_id: int | None = None
        self._target_channel_id: int | None = None
        self._self_mute = True
        self._self_deaf = True

    # ---------------------------------------------------------- lifecycle --
    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self._stop_requested = False
            self.status = "connecting"
            self.status_detail = ""
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def stop(self):
        with self.lock:
            self._stop_requested = True
            loop = self.loop
            client = self.client
        if loop and client:
            try:
                asyncio.run_coroutine_threadsafe(client.close(), loop)
            except Exception:
                pass
        self.status = "offline"
        self.status_detail = ""

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.client = discord.Client()
        client = self.client

        @client.event
        async def on_ready():
            self.user_tag = str(client.user)
            self.status = "online"
            self.status_detail = f"logged in as {self.user_tag}"

        try:
            self.loop.run_until_complete(client.start(self.token))
        except discord.LoginFailure:
            self.status = "error"
            self.status_detail = "login failed - token is wrong or was reset"
        except Exception as e:
            self.status = "error"
            self.status_detail = f"{e}"
            traceback.print_exc()
        finally:
            if not client.is_closed():
                try:
                    self.loop.run_until_complete(client.close())
                except Exception:
                    pass
            if self.status != "error":
                self.status = "offline"
            self.loop.close()
            self.loop = None

    # ------------------------------------------------------------- voice --
    def list_voice_channels(self, guild_id: int):
        """Return [{id, name}] for a guild, once this account has it cached."""
        if not self.client or not self.client.is_ready():
            return None
        guild = self.client.get_guild(guild_id)
        if guild is None:
            return None
        return [
            {"id": str(ch.id), "name": ch.name}
            for ch in sorted(guild.voice_channels, key=lambda c: c.position)
        ]

    def join_voice(self, guild_id: int, channel_id: int, self_mute: bool, self_deaf: bool):
        if not self.client or not self.client.is_ready() or not self.loop:
            return False, "account is not connected yet"
        guild = self.client.get_guild(guild_id)
        if guild is None:
            return False, "this account can't see that server"
        channel = guild.get_channel(channel_id)
        if channel is None:
            return False, "can't see that voice channel (wrong id or no permission)"

        self._target_guild_id = guild_id
        self._target_channel_id = channel_id
        self._self_mute = self_mute
        self._self_deaf = self_deaf

        async def _join():
            await guild.change_voice_state(channel=channel, self_mute=self_mute, self_deaf=self_deaf)

        fut = asyncio.run_coroutine_threadsafe(_join(), self.loop)
        try:
            fut.result(timeout=10)
        except Exception as e:
            return False, str(e)
        self.status = "in_voice"
        self.status_detail = f"in {channel.name}"
        return True, None

    def leave_voice(self):
        if not self.client or not self.loop or self._target_guild_id is None:
            return
        guild = self.client.get_guild(self._target_guild_id)
        if guild is None:
            return

        async def _leave():
            await guild.change_voice_state(channel=None)

        try:
            asyncio.run_coroutine_threadsafe(_leave(), self.loop).result(timeout=10)
        except Exception:
            pass
        self.status = "online"
        self.status_detail = f"logged in as {self.user_tag}"
        self._target_guild_id = None
        self._target_channel_id = None

    # --------------------------------------------------------- watchdog ----
    def current_voice_channel_id(self):
        if not self.client or not self.client.is_ready() or self._target_guild_id is None:
            return None
        guild = self.client.get_guild(self._target_guild_id)
        me = getattr(guild, "me", None) if guild else None
        voice = getattr(me, "voice", None)
        return voice.channel.id if voice and voice.channel else None

    def rejoin_if_dropped(self):
        """Call periodically: if we were told to hold a channel but got moved/kicked, rejoin."""
        if self._target_guild_id is None or self._target_channel_id is None:
            return
        current = self.current_voice_channel_id()
        if current != self._target_channel_id:
            self.join_voice(
                self._target_guild_id, self._target_channel_id, self._self_mute, self._self_deaf
            )

    def snapshot(self):
        return {
            "id": self.account_id,
            "label": self.label,
            "status": self.status,
            "status_detail": self.status_detail,
            "user_tag": self.user_tag,
            "in_voice_channel_id": str(self._target_channel_id) if self._target_channel_id else None,
        }


class Manager:
    """Holds all AccountWorkers and runs the watchdog loop."""

    def __init__(self):
        self.workers: dict[str, AccountWorker] = {}
        self._watchdog_thread = threading.Thread(target=self._watchdog, daemon=True)
        self._watchdog_thread.start()

    def ensure_worker(self, account_id: str, token: str, label: str) -> AccountWorker:
        w = self.workers.get(account_id)
        if w is None:
            w = AccountWorker(account_id, token, label)
            self.workers[account_id] = w
        else:
            w.token = token
            w.label = label
        return w

    def remove(self, account_id: str):
        w = self.workers.pop(account_id, None)
        if w:
            w.stop()

    def _watchdog(self):
        while True:
            for w in list(self.workers.values()):
                try:
                    if w.status == "in_voice":
                        w.rejoin_if_dropped()
                except Exception:
                    traceback.print_exc()
            time.sleep(30)


manager = Manager()
