import os
import time

import state
from bot import bot as discord_bot
from config import DISCORD_BOT_TOKEN

if __name__ == "__main__":
    print("🌿 Digital Terrarium starting...")
    # Production migration waits for a verified private restore marker.
    # Never create a fresh world while a backup is being uploaded.
    if state.REQUIRE_STATE:
        marker = os.path.join(state.STATE_DIR, ".restore-ready")
        while not os.path.isfile(marker):
            print("Waiting for verified Terrarium state restore...", flush=True)
            time.sleep(5)
    state.load_state()
    try:
        discord_bot.run(DISCORD_BOT_TOKEN)
    except KeyboardInterrupt:
        print("\n👋 Terrarium stopped gracefully.")
    finally:
        state.save_state()
