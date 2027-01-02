"""Dialogue rules for the slice, kept apart from drawing.

The viewer asks this module to open a scene, turn a page, or choose a
reply. Talking never spends hours or changes reputation. Only an
explicit game action, such as marriage or buying food, does that.
"""

from charter_and_cinders.slice.data import (
    slice_config,
    slice_dialogue,
    slice_replies,
    slice_story,
    trait_by_name,
)

# Village folk the slice can talk to today. Guild agent and druid stay
# in the text files until those characters are enabled.
TALK_NPCS = ("reeve", "tavern_keeper", "smith", "spouse")

ROLE_NAMES = {
    "reeve": "Reeve",
    "tavern_keeper": "Tavern keeper",
    "smith": "Smith",
    "guild_agent": "Guild agent",
    "druid": "Druid",
    "spouse": "Spouse",
    "chronicle": "Chronicle",
}

HISTORY_LIMIT = 100
BODY_WIDTH = 88
BODY_LINES = 3
INPUT_GUARD_SECONDS = 0.25


def fill_placeholders(text, values):
    """Replace {name} and the other story placeholders."""
    filled = str(text)
    for key, value in values.items():
        filled = filled.replace("{" + key + "}", str(value))
    return filled


def wrap_lines(text, width=BODY_WIDTH):
    """Wrap at whole words. Keep paragraph breaks. Never drop text."""
    width = max(1, int(width))
    paragraphs = str(text).split("\n")
    lines = []
    for paragraph in paragraphs:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = ""
        for word in words:
            if len(word) > width:
                if current:
                    lines.append(current)
                    current = ""
                for start in range(0, len(word), width):
                    chunk = word[start:start + width]
                    if len(chunk) == width:
                        lines.append(chunk)
                    else:
                        current = chunk
                continue
            trial = word if not current else current + " " + word
            if len(trial) <= width:
                current = trial
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines or [""]


def paginate(text, width=BODY_WIDTH, lines_per_page=BODY_LINES):
    """Split wrapped text into pages of a fixed number of lines."""
    wrapped = wrap_lines(text, width)
    pages = []
    for start in range(0, len(wrapped), lines_per_page):
        pages.append(wrapped[start:start + lines_per_page])
    return pages or [[""]]


def reading_seconds(text, low, high):
    """How long Auto or a bark should wait, from the wireframe formula."""
    count = len(str(text))
    return max(low, min(high, 2 + 0.06 * count))


def has_living_child(game):
    """True when this house has at least one living child."""
    for child in getattr(game, "children", None) or []:
        if child.get("alive", True):
            return True
    return False


def _is_child_line(text):
    """Spouse lines that mention a child, such as the married greeting."""
    lowered = str(text).lower()
    return "little one" in lowered or "{child_name}" in text or "{child_sex}" in text


def pick_line(game, npc, key):
    """Pick one of Rhona's lines at random for this NPC and situation."""
    block = slice_dialogue().get(npc) or {}
    lines = list(block.get(key) or [])
    if not lines:
        return ""
    if len(lines) == 1:
        chosen = lines[0]
    else:
        chosen = game.rng.choice(lines)
    # Keep the random draw, then swap a child line if no child is alive.
    if npc == "spouse" and _is_child_line(chosen) and not has_living_child(game):
        others = [line for line in lines if not _is_child_line(line)]
        if others:
            chosen = others[0]
    return fill_placeholders(chosen, placeholder_values(game))


def placeholder_values(game, extra=None):
    """Values for {name}, {house} and the other dialogue placeholders."""
    player = game.player or {}
    child_gender = player.get("child_gender")
    if child_gender == "female":
        child_sex = "daughter"
    elif child_gender == "male":
        child_sex = "son"
    else:
        child_sex = "child"
    values = {
        "name": player.get("name") or "",
        "house": game.house_name,
        "ancestor": player.get("parent") or "",
        "settlement": game.settlement.name,
        "child_sex": child_sex,
        "child_name": player.get("child_name") or "",
        "cost": slice_config()["marriage"]["coin_cost"],
    }
    if extra:
        values.update(extra)
    return values


def speaker_name(game, npc, spouse_name=None):
    """Name plate text: a role, or 'Agnes | Spouse' for a generated person."""
    if npc == "spouse":
        name = spouse_name or (game.player or {}).get("spouse") or "Spouse"
        label = f"{name} | Spouse"
        return label[:40]
    if npc == "player":
        player = game.player or {}
        return f"{player.get('name', '')} {game.house_name} (You)"[:40]
    return ROLE_NAMES.get(npc, npc)[:40]


def gender_for_name(name):
    """Guess male or female from the story name lists, or None."""
    if not name:
        return None
    names = slice_story().get("first_names") or {}
    if name in (names.get("female") or []):
        return "female"
    if name in (names.get("male") or []):
        return "male"
    return None


def spouse_name_from_save(game):
    """The living player's spouse name, from the player or a marriage deed."""
    player = game.player or {}
    if player.get("spouse"):
        return player["spouse"]
    for deed in player.get("deeds") or []:
        text = str(deed)
        if text.startswith("marrying "):
            return text[len("marrying "):]
    return None


def spouse_record_from_player(player):
    """The spouse of this character, or None if they had no living spouse."""
    if not player or not player.get("married"):
        return None
    name = player.get("spouse")
    if not name:
        for deed in player.get("deeds") or []:
            text = str(deed)
            if text.startswith("marrying "):
                name = text[len("marrying "):]
                break
    if not name:
        return None
    gender = player.get("spouse_gender")
    if gender not in ("male", "female"):
        gender = gender_for_name(name)
    if gender not in ("male", "female") and player.get("gender") in ("male", "female"):
        gender = "female" if player["gender"] == "male" else "male"
    if gender not in ("male", "female"):
        gender = "female"
    return {"name": name, "gender": gender, "alive": True}


def parent_spouse_from_family(game):
    """Rebuild the dead parent's spouse from the family record.

    Match by generation, not by name: a child can share an ancestor's name.
    """
    player = game.player or {}
    if player.get("alive"):
        target = int(game.generation) - 1
    else:
        # On the death screen the dead player is the pending heir's parent.
        target = int(game.generation)
    if target < 1:
        return None
    for person in game.family or []:
        if person.get("generation") != target:
            continue
        spouse = person.get("spouse")
        if not spouse:
            return None
        gender = gender_for_name(spouse)
        if gender is None:
            parent_gender = gender_for_name(person.get("name"))
            gender = "female" if parent_gender == "male" else "male"
        return {"name": spouse, "gender": gender, "alive": True}
    return None


def restore_legacy_dialogue(game):
    """Fill spouse names and dialogue flags that older saves never stored.

    A married heir must already know their own spouse, so Talk uses the
    married lines. The heir's first village visit can still play once,
    spoken by the named spouse of the character who just died.
    """
    player = game.player
    if player is None:
        return
    if player.get("married"):
        name = spouse_name_from_save(game)
        if name and not player.get("spouse"):
            player["spouse"] = name
        if player.get("spouse") and player.get("spouse_gender") not in ("male", "female"):
            guessed = gender_for_name(player["spouse"])
            if guessed is None and player.get("gender") in ("male", "female"):
                guessed = "female" if player["gender"] == "male" else "male"
            player["spouse_gender"] = guessed
        if player.get("spouse") and player.get("alive"):
            met = list(game.met_npcs or [])
            if "spouse" not in met:
                met.append("spouse")
            game.met_npcs = met
    if game.parent_spouse:
        return
    if player.get("alive"):
        if game.generation > 1:
            record = parent_spouse_from_family(game)
            if record:
                game.parent_spouse = record
        return
    # Death screen: the next heir is greeted by this dead character's spouse.
    game.parent_spouse = spouse_record_from_player(player)


def living_parent_spouse(game):
    """The dead parent's spouse, if that person is still alive."""
    record = getattr(game, "parent_spouse", None)
    if not record:
        return None
    if not record.get("alive", True):
        return None
    if not record.get("name"):
        return None
    return record


def reply_menu(menu, npc):
    """Reply list for one menu, or an empty list."""
    block = slice_replies().get(menu) or {}
    return list(block.get(npc) or [])


def marriage_menu(game, candidate):
    """Which marriage reply list to use, checking coin before reputation."""
    cost = slice_config()["marriage"]["coin_cost"]
    if game.player["coin"] < cost:
        return "no_coin"
    if game.player["reputation"] < game.marriage_reputation_needed():
        return "low_rep"
    return "confirm"


def marriage_facts(game, candidate):
    """Numbers and labels for the Court/Marry facts plate."""
    cfg = slice_config()
    cost = cfg["marriage"]["coin_cost"]
    need_rep = game.marriage_reputation_needed()
    coin = int(game.player["coin"])
    reputation = int(game.player["reputation"])
    trait = candidate.get("trait")
    trait_info = trait_by_name(trait) if trait else None
    charming = game.player.get("trait") == "Charming"
    return {
        "name": candidate.get("name") or "",
        "age": candidate.get("age") or cfg["player"]["start_age"],
        "trait": trait or "None",
        "effect": (trait_info or {}).get("effect") or "",
        "gender": candidate.get("gender") or "female",
        "coin": coin,
        "coin_need": cost,
        "coin_ok": coin >= cost,
        "coin_short": max(0, cost - coin),
        "reputation": reputation,
        "reputation_need": need_rep,
        "reputation_ok": reputation >= need_rep,
        "reputation_short": max(0, need_rep - reputation),
        "after_coin": max(0, coin - cost),
        "hours": cfg["time"]["marry_hours"],
        "charming": charming,
        "ready": coin >= cost and reputation >= need_rep,
    }


def get_tavern_rumour(game):
    """Return the rumour text for today, and whether it is a repeat.

    At most one new rumour is given per in-game day. The same rumour is
    repeated later that day, with the label 'No new rumours today.'
    """
    rumours = list((slice_dialogue().get("tavern_keeper") or {}).get("rumours") or [])
    if not rumours:
        return "No new rumours today.", True
    today = game.day()
    heard = list(getattr(game, "heard_rumours", []) or [])
    last_day = getattr(game, "rumour_day", None)
    last_index = getattr(game, "rumour_index", None)
    if last_day == today and last_index is not None and 0 <= int(last_index) < len(rumours):
        text = fill_placeholders(rumours[int(last_index)], placeholder_values(game))
        return text, True
    unused = [i for i in range(len(rumours)) if i not in heard]
    if unused:
        index = unused[0]
        repeated = False
    else:
        # All rumours have been heard: rotate on later days and label the repeat.
        if last_index is None:
            index = 0
        else:
            index = (int(last_index) + 1) % len(rumours)
        repeated = True
    game.rumour_day = today
    game.rumour_index = index
    if index not in heard:
        heard.append(index)
    game.heard_rumours = heard
    text = fill_placeholders(rumours[index], placeholder_values(game))
    return text, repeated


class DialogueController:
    """One open conversation, marriage confirmation, or closed scene."""

    def __init__(self, game):
        self.game = game
        self.active = False
        self.kind = None  # talk, heir, birth, marriage, accept
        self.npc = None
        self.speaker = ""
        self.npc_key = None
        self.pages = []
        self.page_index = 0
        self.replies = []
        self.reply_index = 0
        self.return_to = "settlement"
        self.marriage_from = None
        self.candidate_index = 0
        self.candidate = None
        self.auto = False
        self.auto_paused = False
        self.history_open = False
        self.help_open = False
        self.skip_note = ""
        self.guard_until = 0.0
        self.line_id = ""
        self.pending_action = None
        self.bark = None

    def snapshot(self):
        """Values the drawing code needs. Missing art is handled later."""
        page = self.current_page()
        return {
            "active": self.active,
            "kind": self.kind,
            "npc": self.npc,
            "speaker": self.speaker,
            "speaker_side": "right",
            "page_lines": page,
            "page_index": self.page_index,
            "page_count": max(1, len(self.pages)),
            "replies": list(self.replies) if self.on_reply_page() else [],
            "reply_index": self.reply_index,
            "auto": self.auto,
            "history_open": self.history_open,
            "skip_note": self.skip_note,
            "settlement": self.game.settlement.name,
            "location": location_label(self.npc, self.kind),
            "marriage": marriage_facts(self.game, self.candidate) if self.kind == "marriage" and self.candidate else None,
            "spouse_gender": self._portrait_gender(),
            "history": list(getattr(self.game, "dialogue_history", []) or []),
        }

    def _portrait_gender(self):
        """Portrait gender for the person on screen."""
        if self.candidate and self.candidate.get("gender") in ("male", "female"):
            return self.candidate["gender"]
        if self.kind == "heir" and self.npc == "spouse":
            record = living_parent_spouse(self.game) or {}
            if record.get("gender") in ("male", "female"):
                return record["gender"]
        return spouse_gender(self.game)

    def current_page(self):
        if not self.pages:
            return [""]
        index = max(0, min(self.page_index, len(self.pages) - 1))
        return self.pages[index]

    def on_reply_page(self):
        return bool(self.replies) and self.page_index >= len(self.pages) - 1

    def open_talk(self, npc, first=False, heir=False, return_to="settlement"):
        """Open a full scene for one NPC."""
        self._clear_scene()
        self.active = True
        self.kind = "heir" if heir else "talk"
        self.npc = npc
        self.return_to = return_to
        met = npc in (self.game.met_npcs or [])
        married_spouse = npc == "spouse" and bool((self.game.player or {}).get("married"))
        if heir and npc == "spouse":
            self._show_line(npc, "heir", replies=reply_menu("heir", "spouse"), extra_spouse=True)
        elif heir:
            self._show_line(npc, "heir", replies=reply_menu("talk_topics", npc))
        elif married_spouse:
            # After the wedding the spouse is already known. Use the married
            # lines, never the courtship first meeting or "Walk with me".
            greeting = pick_line(self.game, npc, "married_greeting")
            self._show_text(
                npc, greeting, key="married_greeting", replies=reply_menu("talk_topics", npc)
            )
        elif first or not met:
            self._show_line(npc, "first_meet", replies=reply_menu("first_meet", npc))
        else:
            greeting = pick_line(self.game, npc, "greeting")
            self._show_text(npc, greeting, key="greeting", replies=reply_menu("talk_topics", npc))
        self._mark_met(npc)
        self._remember_page()

    def open_birth(self):
        """Spouse speaks after a child is born, once the menu is safe."""
        pending = self.game.pending_birth
        if not pending:
            return False
        extra = {
            "child_name": pending.get("name") or "",
            "child_sex": "daughter" if pending.get("gender") == "female" else "son",
        }
        text = fill_placeholders(
            pick_raw_line(self.game, "spouse", "child_born"),
            placeholder_values(self.game, extra),
        )
        self._clear_scene()
        self.active = True
        self.kind = "birth"
        self.npc = "spouse"
        self.return_to = "settlement"
        self._show_text("spouse", text, key="child_born", replies=[])
        self.game.pending_birth = None
        self._remember_page()
        return True

    def open_marriage(self, candidate_index, came_from="settlement"):
        """Court/Marry confirmation. Never marries on this call."""
        candidates = self.game.court_candidates_ready()
        if not candidates:
            return False
        index = max(0, min(int(candidate_index), len(candidates) - 1))
        candidate = candidates[index]
        menu = marriage_menu(self.game, candidate)
        if menu == "no_coin":
            line_key = "court_no_coin"
            replies = reply_menu("marriage", "no_coin")
        elif menu == "low_rep":
            line_key = "court_low_rep"
            replies = reply_menu("marriage", "low_rep")
        else:
            line_key = "first_meet"
            replies = reply_menu("marriage", "confirm")
        extra = {"name": candidate["name"], "cost": slice_config()["marriage"]["coin_cost"]}
        text = fill_placeholders(pick_raw_line(self.game, "spouse", line_key), placeholder_values(self.game, extra))
        filled_replies = []
        for reply in replies:
            item = dict(reply)
            item["label"] = fill_placeholders(reply.get("label", ""), placeholder_values(self.game, extra))
            filled_replies.append(item)
        self._clear_scene()
        self.active = True
        self.kind = "marriage"
        self.npc = "spouse"
        self.candidate_index = index
        self.candidate = candidate
        self.marriage_from = came_from
        self.return_to = came_from
        self.speaker = candidate["name"][:40]
        self._show_text("spouse", text, key=line_key, replies=filled_replies, speaker=self.speaker)
        self._remember_page()
        return True

    def open_accept(self):
        """Short line after a successful marriage."""
        text = pick_line(self.game, "spouse", "court_accept")
        self._clear_scene()
        self.active = True
        self.kind = "accept"
        self.npc = "spouse"
        self.return_to = "map"
        name = self.game.player.get("spouse") or "Spouse"
        self._show_text("spouse", text, key="court_accept", replies=[], speaker=name[:40])
        self._mark_met("spouse")
        self._remember_page()

    def advance(self):
        """Continue to the next page, or close a final page with no replies."""
        if not self.active or self.history_open:
            return None
        if self.page_index < len(self.pages) - 1:
            self.page_index += 1
            self._remember_page()
            return "page"
        if self.replies:
            return "replies"
        return self.close()

    def choose(self, index):
        """Activate reply `index` (0-based). Unavailable replies do nothing."""
        if not self.active or not self.on_reply_page():
            return None
        if index < 0 or index >= len(self.replies):
            return None
        reply = self.replies[index]
        if reply.get("unavailable"):
            return None
        self.reply_index = index
        self._add_history(speaker_name(self.game, "player"), reply.get("label", ""))
        if self.kind == "marriage":
            return self._choose_marriage(reply)
        if reply.get("farewell") or reply.get("goto") == "close":
            return self.close()
        action = reply.get("action")
        if action:
            self.pending_action = action
            closed = self.close()
            return action if closed else closed
        goto = reply.get("goto")
        if goto == "low_rep|high_rep":
            if self.game.player["reputation"] < self.game.marriage_reputation_needed():
                goto = "low_rep"
            else:
                goto = "high_rep"
        if goto == "rumours":
            return self._show_rumour()
        if goto:
            self._show_line(self.npc, goto, replies=reply_menu("talk_topics", self.npc))
            self._remember_page()
            return "goto"
        return self.close()

    def toggle_auto(self):
        self.auto = not self.auto
        self.auto_paused = False

    def skip_seen(self):
        """Skip consecutive pages the house has already read. Stop at a choice."""
        if not self.active or self.on_reply_page():
            return "stop"
        if not self._page_seen():
            self.skip_note = "Not read yet"
            return "unseen"
        skipped = 0
        while self.page_index < len(self.pages) - 1:
            nxt = self.page_index + 1
            if not self._page_seen(nxt):
                break
            self.page_index = nxt
            skipped += 1
            self._remember_page()
        if self.on_reply_page() or self.page_index >= len(self.pages) - 1:
            return "stop"
        return "skipped" if skipped else "stop"

    def close(self):
        """Leave the scene. Marriage already done is not undone."""
        kind = self.kind
        self.active = False
        self.history_open = False
        self.help_open = False
        self.auto = False
        result = "closed"
        if kind == "accept":
            result = "married_home"
        self.kind = None
        return result

    def move_reply(self, delta):
        if not self.on_reply_page() or not self.replies:
            return
        self.reply_index = (self.reply_index + delta) % len(self.replies)

    def show_bark(self, npc, text, speaker=None):
        """A light, non-blocking remark over the map or settlement."""
        line = fill_placeholders(text, placeholder_values(self.game))
        name = speaker or speaker_name(self.game, npc)
        self.bark = {
            "npc": npc,
            "speaker": name,
            "text": line,
            "seconds": reading_seconds(line, 5, 8),
        }
        self.game.add_log(f"{name}: {line}")
        self._add_history(name, line)
        return self.bark

    def clear_bark(self):
        self.bark = None

    def _choose_marriage(self, reply):
        if reply.get("action") == "marry":
            return "marry"
        return self.close()

    def _show_rumour(self):
        text, repeated = get_tavern_rumour(self.game)
        if repeated:
            text = "No new rumours today.\n" + text
        self._show_text("tavern_keeper", text, key="rumours", replies=reply_menu("talk_topics", "tavern_keeper"))
        self._remember_page()
        return "rumour"

    def _show_line(self, npc, key, replies=None, extra_spouse=False):
        text = pick_line(self.game, npc, key)
        speaker = None
        if extra_spouse:
            record = living_parent_spouse(self.game) or {}
            speaker = (record.get("name") or "Spouse")[:40]
        self._show_text(npc, text, key=key, replies=replies or [], speaker=speaker)

    def _show_text(self, npc, text, key, replies, speaker=None):
        self.npc = npc
        self.npc_key = key
        self.speaker = speaker or speaker_name(
            self.game,
            npc,
            spouse_name=(self.candidate or {}).get("name") if self.candidate else None,
        )
        self.pages = paginate(text)
        self.page_index = 0
        self.replies = self._filled_replies(replies or [])
        self.reply_index = 0
        self.skip_note = ""
        self.line_id = f"{npc}:{key}:{text}"
        self._add_history(self.speaker, text)
        self.game.add_log(f"{self.speaker}: {text}")

    def _mark_met(self, npc):
        met = list(self.game.met_npcs or [])
        if npc not in met:
            met.append(npc)
        self.game.met_npcs = met

    def _page_token(self, page_index=None):
        index = self.page_index if page_index is None else page_index
        return f"{self.line_id}|{index}"

    def _page_seen(self, page_index=None):
        seen = list(getattr(self.game, "seen_pages", []) or [])
        return self._page_token(page_index) in seen

    def _remember_page(self):
        seen = list(getattr(self.game, "seen_pages", []) or [])
        token = self._page_token()
        if token not in seen:
            seen.append(token)
        self.game.seen_pages = seen[-200:]

    def _add_history(self, speaker, text):
        history = list(getattr(self.game, "dialogue_history", []) or [])
        history.append({"speaker": str(speaker), "text": str(text)})
        self.game.dialogue_history = history[-HISTORY_LIMIT:]

    def _filled_replies(self, replies):
        """Substitute placeholders in reply labels before they are shown."""
        extra = {}
        if self.candidate:
            extra["name"] = self.candidate.get("name") or ""
            extra["cost"] = slice_config()["marriage"]["coin_cost"]
        values = placeholder_values(self.game, extra)
        filled = []
        for reply in replies:
            item = dict(reply)
            item["label"] = fill_placeholders(reply.get("label", ""), values)
            filled.append(item)
        return filled

    def _clear_scene(self):
        self.pages = []
        self.page_index = 0
        self.replies = []
        self.reply_index = 0
        self.pending_action = None
        self.history_open = False
        self.skip_note = ""
        self.candidate = None


def pick_raw_line(game, npc, key):
    """Pick a line without filling placeholders yet."""
    block = slice_dialogue().get(npc) or {}
    lines = block.get(key) or [""]
    if len(lines) == 1:
        return lines[0]
    return game.rng.choice(list(lines))


def spouse_gender(game):
    """Spouse portrait gender. Older saves omit the field."""
    player = game.player or {}
    if player.get("spouse_gender") in ("male", "female"):
        return player["spouse_gender"]
    if player.get("spouse"):
        guessed = gender_for_name(player["spouse"])
        if guessed in ("male", "female"):
            return guessed
    record = living_parent_spouse(game)
    if record and record.get("gender") in ("male", "female"):
        return record["gender"]
    if player.get("gender") == "male":
        return "female"
    return "male"


def location_label(npc, kind):
    """Short place name for the top bar."""
    if kind == "marriage":
        return "Court/Marry"
    labels = {
        "reeve": "Town square",
        "tavern_keeper": "Tavern",
        "smith": "Forge",
        "spouse": "Cottage",
        "guild_agent": "Guildhall",
        "druid": "Grove",
    }
    return labels.get(npc, "Town square")


def settlement_entry_scene(game):
    """Which full scene, if any, should open when the player enters the village.

    Priority: heir greeting, then the founder's first meeting, then a
    pending birth. Repeat visits use a light bark instead.
    """
    if game.player is None or not game.player.get("alive"):
        return None
    if game.generation > 1 and not game.heir_greeting_done:
        if living_parent_spouse(game):
            return {"kind": "heir", "npc": "spouse"}
        return {"kind": "heir", "npc": "reeve"}
    if not game.settlement_visited:
        return {"kind": "first", "npc": "reeve"}
    if game.pending_birth and game.player.get("married"):
        return {"kind": "birth", "npc": "spouse"}
    return None
