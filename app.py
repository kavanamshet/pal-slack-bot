"""Pal: a Slack work friend that only knows what you hand it. Scopes: chat:write, commands."""
import os, sqlite3, time, threading

DB = sqlite3.connect(os.environ.get("PAL_DB", "pal.db"), check_same_thread=False)
DB.execute("""CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, user TEXT, text TEXT,
  status TEXT, due INTEGER, channel TEXT, msg_id TEXT)""")
LOCK = threading.Lock()

def q(sql, *args):
    with LOCK, DB:
        return DB.execute(sql, args).fetchall()

def plain(t): return {"type": "plain_text", "text": t}
def section(t): return {"type": "section", "text": {"type": "mrkdwn", "text": t}}
def safe(t): return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
def button(label, action, value="x"):
    return {"type": "button", "text": plain(label), "action_id": action, "value": str(value)}
def item_buttons(i):
    return {"type": "actions", "elements": [button("Done 🎉", "done", i),
            button("Ask me tomorrow", "later", i), button("Let it go", "drop", i)]}

def modal(kind, text=""):
    box = {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 500}
    if text:
        box["initial_value"] = text[:500]
    blocks = [{"type": "input", "block_id": "text", "element": box,
               "label": plain("What's on your mind?" if kind == "park" else "What went well?")}]
    if kind == "park":
        blocks.append({"type": "input", "block_id": "when", "label": plain("When should I check in?"),
            "element": {"type": "datetimepicker", "action_id": "v",
                        "initial_date_time": int(time.time()) + 3 * 3600}})
    return {"type": "modal", "callback_id": kind, "title": plain("Park it" if kind == "park" else "Save a win"),
            "submit": plain("Save"), "close": plain("Cancel"), "blocks": blocks}

def home(user):
    blocks = [section("*Hi, I'm Pal.* Park something that's bugging you and I'll check in once, "
                      "when you choose. I can't read your channels or DMs."),
              {"type": "actions", "elements": [button("Park something", "open_park"), button("Save a win", "open_win")]},
              {"type": "header", "text": plain("Still open")}]
    opened = q("SELECT id,text FROM items WHERE user=? AND status='open' ORDER BY due LIMIT 20", user)
    for i, text in opened:
        blocks += [section(safe(text)), item_buttons(i)]
    if not opened:
        blocks.append(section("Nothing on your plate here."))
    blocks.append({"type": "header", "text": plain("Your wins")})
    wins = q("SELECT text FROM items WHERE user=? AND status='win' ORDER BY id DESC LIMIT 10", user)
    blocks += [section("🏆 " + safe(t)) for (t,) in wins] or [section("Your first one goes here.")]
    wipe = button("Forget everything", "forget")
    wipe["style"] = "danger"
    wipe["confirm"] = {"title": plain("Delete all?"), "text": plain("This removes your items and pending check-ins."),
                       "confirm": plain("Delete"), "deny": plain("Keep")}
    blocks.append({"type": "actions", "elements": [wipe]})
    return {"type": "home", "blocks": blocks}

def publish(client, user):
    client.views_publish(user_id=user, view=home(user))

def schedule(client, user, item, text, due):
    r = client.chat_scheduleMessage(channel=user, post_at=due, text="Checking in: " + safe(text),
        blocks=[section(f"Hey, you parked this. How's it going?\n>>> {safe(text)}"), item_buttons(item)])
    q("UPDATE items SET due=?, channel=?, msg_id=? WHERE id=?", due, r["channel"], r["scheduled_message_id"], item)

def cancel(client, channel, msg_id):
    if msg_id:
        try:
            client.chat_deleteScheduledMessage(channel=channel, scheduled_message_id=msg_id)
        except Exception:
            pass  # already sent, or due within 60 seconds

def submit(client, user, kind, values):
    """Returns a dict of field errors, or None on success."""
    text = values["text"]["v"]["value"].strip()
    if not text:
        return {"text": "Write a few words first."}
    if kind == "win":
        q("INSERT INTO items(user,text,status) VALUES(?,?,'win')", user, text)
    else:
        due = values["when"]["v"]["selected_date_time"]
        if not time.time() + 90 < due < time.time() + 119 * 86400:
            return {"when": "Pick a time from 2 minutes to 119 days ahead."}
        with LOCK, DB:
            item = DB.execute("INSERT INTO items(user,text,status) VALUES(?,?,'open')", (user, text)).lastrowid
        try:
            schedule(client, user, item, text, due)
        except Exception:
            q("DELETE FROM items WHERE id=?", item)
            return {"when": "Slack couldn't schedule that. Try another time."}
    publish(client, user)

def act(client, user, action, item):
    """Handles Done / Tomorrow / Let it go. Only the owner can change an item."""
    rows = q("SELECT text,channel,msg_id FROM items WHERE id=? AND user=? AND status='open'", item, user)
    if not rows:
        return "That one is already closed."
    text, channel, msg_id = rows[0]
    cancel(client, channel, msg_id)
    if action == "later":
        schedule(client, user, item, text, int(time.time()) + 86400)
        reply = "Okay, I'll ask again this time tomorrow."
    elif action == "done":
        q("UPDATE items SET status='win' WHERE id=?", item)
        reply = "Nice one. Added to your wins."
    else:
        q("DELETE FROM items WHERE id=?", item)
        reply = "Gone. Not every worry needs finishing."
    publish(client, user)
    return reply

def forget(client, user):
    for channel, msg_id in q("SELECT channel,msg_id FROM items WHERE user=? AND status='open'", user):
        cancel(client, channel, msg_id)
    q("DELETE FROM items WHERE user=?", user)
    publish(client, user)

def register(app):
    @app.event("app_home_opened")
    def on_home(event, client):
        if event.get("tab") == "home":
            publish(client, event["user"])

    def opener(kind):
        def handler(ack, body, client):
            ack()
            text = body.get("message", {}).get("text", "")
            client.views_open(trigger_id=body["trigger_id"], view=modal(kind, text))
        return handler

    for kind in ("park", "win"):
        app.action("open_" + kind)(opener(kind))
        app.shortcut(kind + "_global")(opener(kind))
        app.shortcut(kind + "_message")(opener(kind))

        def on_submit(ack, body, view, client):
            errors = submit(client, body["user"]["id"], view["callback_id"], view["state"]["values"])
            if errors:
                ack(response_action="errors", errors=errors)
            else:
                ack()
        app.view(kind)(on_submit)

    def on_item(ack, body, action, client):
        ack()
        reply = act(client, body["user"]["id"], action["action_id"], int(action["value"]))
        box = body.get("container", {})
        if box.get("type") == "message":
            client.chat_update(channel=box["channel_id"], ts=box["message_ts"], text=reply, blocks=[section(reply)])

    for name in ("done", "later", "drop"):
        app.action(name)(on_item)

    @app.action("forget")
    def on_forget(ack, body, client):
        ack()
        forget(client, body["user"]["id"])

if __name__ == "__main__":
    from slack_bolt import App
    from slack_bolt.adapter.socket_mode import SocketModeHandler
    app = App(token=os.environ["SLACK_BOT_TOKEN"])
    register(app)
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
