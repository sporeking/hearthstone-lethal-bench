# Hearthstone v2 Benchmark Specification (Engine, Tools, Verifier, Runner)

Target directory: repository root (`.`)

Requirements:
- Python 3.10+, standard library ONLY (no third-party dependencies).
- 100% deterministic, immutable state transitions (`step()` returns a new `Game`).
- Zero hidden information leakage across hidden worlds sharing the same public history.

## 1. Files to Create in Current Directory

1. `engine.py`: Core deterministic Hearthstone v2 rules engine, card catalog, and structured rulebook.
2. `player.py`: Player-visible tool schemas (6 tools), tool executor, and interactive CLI (`python3 player.py <puzzle_id>`).
3. `provider.py`: OpenCode Go chat completion client (standard library only):
   - `MODEL = "deepseek-v4.1-flash"`, `HOST = "opencode.ai"`, `CHAT_PATH = "/zen/go/v1/chat/completions"`, `KEY_NAME = "OPENCODE_GO_API_KEY"`.
   - Reads key from `os.environ` or `~/.llmenv` (parsing `export OPENCODE_GO_API_KEY=...` or `OPENCODE_GO_API_KEY=...` via `shlex.split`).
   - `complete(messages, tools=None, *, session_id: str, max_tokens=16384, timeout=240, reasoning_effort="high")`: sends POST JSON payload `{"model": MODEL, "messages": messages, "max_tokens": max_tokens, "reasoning_effort": reasoning_effort, ...}` with headers `Authorization: Bearer <key>`, `Content-Type: application/json`, `x-opencode-session: session_id`, `User-Agent: llm-homework-hearthstone-v2/1.0`.
   - Returns `{"message": message, "model": data["model"], "usage": data.get("usage") or {}, "finish_reason": choice.get("finish_reason")}`.
   - Raises `ProviderError` (safe message without leaking keys/prompts/bodies) on non-200 or network/parse error.
4. `verifier.py`: Dual-layer verifier:
   - Verifies every puzzle's initial state invariants:
     - All hidden worlds have identical initial public observations across all read-only tools (`view_board`, `view_history`, `view_decklist`, `view_rules`, `search_cards`, `card_info`).
     - If `starting_deck` is configured on a puzzle, verifies `Counter(starting_deck) == Counter(drawn_from_deck_in_history) + Counter(world.deck)` (exact deck accounting invariant!).
     - No duplicate physical worlds.
     - Every card mentioned in `starting_deck`, `hand`, `friendly`, `enemy`, `deck`, `secrets`, `secret_pool` exists in `_CARDS`.
   - Verifies every puzzle's `reference_policy` (a callable `policy(obs, helper) -> str` that ONLY sees public observations — NEVER hidden secrets or deck order!) wins 100% of hidden worlds!
   - Computes metrics per puzzle: world count, public fork count, min/max reference steps, root legal move count.
   - Runs automated **Negative Controls** for each puzzle:
     - `history_required`: if True, checks that either (a) paired/counterfactual worlds without pre-game history are indistinguishable and have conflicting winning paths, OR (b) running the puzzle's `no_history_trap_worlds` / checking that the reference policy or a history-blind policy cannot distinguish/solve when pre-game history is stripped. Specifically, support a clean per-puzzle `negative_controls` hook or declarative spec:
       - `history_required`: if True and `history_blind_counterexample` (or extra worlds consistent when history is ignored) is provided, verify that the reference policy fails on at least one world that is eliminated ONLY by pre-game history! (That rigorously proves reading history is necessary, not optional!)
       - `adaptive_required`: if True (when worlds > 1), verify that NO single fixed open-loop action sequence (including each individual world's reference trace) wins all hidden worlds!
   - Also provides a clean CLI `python3 verifier.py` printing a JSON certificate and exiting non-zero if any check fails.
5. `run.py`: Multi-world branching LLM runner:
   - Initial prompt ONLY sends `SYSTEM` + concise `briefing(pid)` — does **NOT** embed `Initial board` JSON in the user prompt! The agent MUST call `view_board`, `view_history`, `card_info`, `view_rules`, `view_decklist` itself.
   - `SYSTEM` prompt clearly instructs:
     - Win this single turn before ending your turn in EVERY hidden world consistent with the briefing and public match history.
     - You MUST actively inspect the environment using your free information tools (`view_board`, `view_history`, `card_info`, `search_cards`, `view_decklist`, `view_rules`) before acting. Never guess unfamiliar or sandbox-custom card rules or match timeline.
     - Do not overthink before inspecting the board, history, and relevant card/rule details — gather the needed facts with information tools first.
     - Send at most ONE `act` call per response (you may batch multiple read-only information tool calls in a single response). Moves are final and must match an exact string from `legal_moves`.
   - `MAX_CALLS = 48` per observation path, `max_tokens = 16384`, `timeout = 240`.
   - Separately records outcomes: `'win'`, `'loss'`, `'stopped'`, `'limit'`, `'truncated'` (when `finish_reason == 'length'` and `calls == []`), `'provider_error'`.
   - Logs complete JSONL traces and per-puzzle/overall `summary.json` including `tool_calls` breakdown and token usage.
   - CLI supports `--out <new_dir>`, `--puzzles <id...>`, `--workers <int>`, `--max-tokens <int>`.
6. `replay.py`: Offline trace verifier that replays every `.jsonl` trace in a run directory against fresh `make_game()` instances and verifies every tool call, tool reply, final outcome, and `summary.json` matches.
7. `puzzles.py`: Clean declarative `Puzzle` dataclass + registry `PUZZLE_IDS`, `branch_ids`, `briefing`, `make_game`, `get_puzzle`, with 1 smoke-test puzzle `smoke01` (using positioning + Defile + secret history + custom card) so `verifier.py`, `test_engine.py`, and `test_player.py` all pass right away.
8. `test_engine.py` & `test_player.py`: Comprehensive `unittest` suite testing EVERY mechanic, edge case, interaction, play-order deathrattle, Auchenai+death phase, Crazed Alchemist+aura, Defile chain, Pyromancer, Grim Patron, Frothing Berserker, all 12 secrets, all custom cards, positioning, silence, Shadowstep, fatigue, decklist accounting, mocked `run.py` + `replay.py` roundtrip, and zero hidden-info leakage!

---

## 2. Detailed Engine Specification (`engine.py`)

### 2.1 Card Catalog
Every card is a frozen `Card` dataclass with:
`cost: int`, `kind: str` (`'minion' | 'spell' | 'secret' | 'hero_power'`), `text: str`, `attack: int = 0`, `health: int = 0`, `charge: bool = False`, `rush: bool = False`, `taunt: bool = False`, `divine_shield: bool = False`, `windfury: bool = False`, `poisonous: bool = False`, `reborn: bool = False`, `spell_damage: int = 0`, `custom: bool = False`, `secret_class: str = ''`, `tags: tuple[str, ...] = ()`.

Include ALL of the following cards:

**Classic/Expansion Spells**:
1. `The Coin` (0): Gain 1 Mana Crystal this turn only (up to 10).
2. `Inner Rage` (0): Deal 1 damage to a minion and give it +2 Attack. (Note: Spell Damage increases the damage; if minion survives, it gets +2 Attack.)
3. `Silence` (0): Silence a minion.
4. `Shadowstep` (0): Return a friendly minion to your hand. It costs (2) less (minimum 0).
5. `Circle of Healing` (0): Restore 4 Health to ALL minions. (Under Auchenai Soulpriest, deals 4 + Spell Damage to ALL minions!)
6. `Arcane Shot` (1): Deal 2 damage to a character.
7. `Flash Heal` (1): Restore 5 Health to a character. (Under Auchenai Soulpriest, deals 5 + Spell Damage to that character!)
8. `Whirlwind` (1): Deal 1 damage to ALL minions.
9. `Frostbolt` (2): Deal 3 damage to a character and Freeze it.
10. `Arcane Explosion` (2): Deal 1 damage to all enemy minions.
11. `Defile` (2): Deal 1 damage to all minions. If any die, cast this again (up to 14 casts total). (Each cast deals 1 + current friendly Spell Damage, then runs full death processing including Deathrattles and Reborn before checking whether any minion died in that cast!)
12. `Betrayal` (2): Force an enemy minion to deal its effective Attack damage to the minions adjacent to it. (Damage source is that enemy minion — NOT affected by Spell Damage, DOES apply that enemy minion's Poisonous if unsilenced!)
13. `Windfury` (2): Give a minion Windfury.
14. `Arcane Intellect` (3): Draw 2 cards.
15. `Frost Nova` (3): Freeze all enemy minions.
16. `Fireball` (4): Deal 6 damage to a character.
17. `Polymorph` (4): Transform a minion into a 1/1 Sheep.
18. `Cone of Cold` (4): Freeze a minion and the minions next to it, and deal 1 damage to them. (Affected by Spell Damage.)
19. `Meteor` (6): Deal 15 damage to a minion and 3 damage to adjacent ones. (Affected by Spell Damage.)

**Sandbox-Original Custom Cards (`custom=True`)** — anti-contamination cards:
20. `Chrono Spark` (1, spell, target=minion): Sandbox Card. Deal 1 damage to a minion (affected by Spell Damage). If it takes at least 1 damage (not absorbed by Divine Shield) and survives, gain 2 Mana Crystals this turn (up to 10).
21. `Echo Rune` (1, spell, no target): Sandbox Card. The next Deathrattle that resolves this turn triggers twice. (Does not stack if already active; consumed when the next Deathrattle triggers.)
22. `Soul Ledger` (2, spell, no target): Sandbox Card. Deal damage to the enemy hero equal to the number of minions that died this turn (affected by Spell Damage).
23. `Mirror Shard` (2, spell, target=friendly minion, requires friendly board < 7): Sandbox Card. Summon a 1/1 copy of a friendly minion with Charge at the rightmost position. Keeps the source minion's unsilenced card abilities and keywords (except silenced state: if source is silenced, copy is also silenced), with base stats 1/1 and Charge.
24. `Phase Anchor` (2, minion, 2/2): Sandbox Card. Adjacent minions have Spell Damage +1. (Each living friendly minion adjacent to an unsilenced Phase Anchor contributes +1 Spell Damage to your spells.)
25. `Debt Collector` (3, minion, 2/2): Sandbox Card. Battlecry: Both players draw 2 cards. Then if you have 3 or fewer cards in hand, deal 3 damage to the enemy hero.
26. `Null Ward` (3, secret, secret_class='Mage'): Sandbox Card. Mage Secret: When your opponent uses their Hero Power, Counter it and gain 6 Armor.

**Minions**:
27. `Stonetusk Boar` (1, 1/1, charge=True): Charge.
28. `Zombie Chow` (1, 2/3): Deathrattle: Restore 5 Health to the enemy hero. (If friendly Auchenai Soulpriest is alive on board when this Deathrattle resolves, deals 5 damage to enemy hero instead! Note: if it belongs to enemy, enemy's Auchenai applies to enemy's Deathrattle; if it belongs to friendly, friendly Auchenai applies.)
29. `Argent Squire` (1, 1/1, divine_shield=True): Divine Shield.
30. `Abusive Sergeant` (1, 2/1): Battlecry: Give a minion +2 Attack this turn.
31. `Elven Archer` (1, 1/1): Battlecry: Deal 1 damage to a character.
32. `Northshire Cleric` (1, 1/3): Whenever a minion is healed (restores >=1 Health), draw a card. (Triggers for its controller.)
33. `Bluegill Warrior` (2, 2/1, charge=True): Charge.
34. `Bloodmage Thalnos` (2, 1/1, spell_damage=1): Spell Damage +1. Deathrattle: Draw a card.
35. `Loot Hoarder` (2, 2/1): Deathrattle: Draw a card.
36. `Haunted Creeper` (2, 1/2): Deathrattle: Summon two 1/1 Spectral Spiders.
37. `Dire Wolf Alpha` (2, 2/2): Adjacent minions have +1 Attack.
38. `Flametongue Totem` (2, 0/3): Adjacent minions have +2 Attack.
39. `Wild Pyromancer` (2, 3/2): After you cast a spell, deal 1 damage to ALL minions. (Triggers only if spell was NOT countered and Pyromancer is still alive and unsilenced after the spell completes. Note: Pyromancer's damage is NOT affected by Spell Damage.)
40. `Sorcerer's Apprentice` (2, 3/2): Your spells cost (1) less (minimum 0).
41. `Explosive Sheep` (2, 1/1): Deathrattle: Deal 2 damage to all minions.
42. `Crazed Alchemist` (2, 2/2): Battlecry: Swap the Attack and Health of a minion (uses current effective Attack and Health as new base Health and base Attack, then auras re-apply!).
43. `Ironbeak Owl` (2, 2/1): Battlecry: Silence a minion.
44. `Kobold Geomancer` (2, 2/2, spell_damage=1): Spell Damage +1.
45. `Acolyte of Pain` (3, 1/3): Whenever this minion takes damage, draw a card. (Triggers for its controller; Divine Shield blocks damage so does not trigger.)
46. `Frothing Berserker` (3, 2/4): Whenever ANY minion takes damage, gain +1 Attack. (Permanent +1 base_attack per damaged minion instance.)
47. `Coldlight Oracle` (3, 2/2): Battlecry: Each player draws 2 cards (friendly draws 2, then enemy draws 2).
48. `Ironfur Grizzly` (3, 3/3, taunt=True): Taunt.
49. `Wolfrider` (3, 3/1, charge=True): Charge.
50. `Emperor Cobra` (3, 2/3, poisonous=True): Poisonous.
51. `Scarlet Crusader` (3, 3/1, divine_shield=True): Divine Shield.
52. `Auchenai Soulpriest` (4, 3/5): Your cards and powers that restore Health now deal damage instead.
53. `Chillwind Yeti` (4, 4/5): No card text.
54. `Sen'jin Shieldmasta` (4, 3/5, taunt=True): Taunt.
55. `Defender of Argus` (4, 2/3): Battlecry: Give adjacent friendly minions +1/+1 and Taunt.
56. `Bone Wraith` (4, 2/5, taunt=True, reborn=True): Taunt. Reborn.
57. `Restless Mummy` (4, 3/2, rush=True, reborn=True): Rush. Reborn.
58. `Grim Patron` (5, 3/3): Whenever this minion survives damage, summon another 3/3 Grim Patron to its right (if board < 7).
59. `Abomination` (5, 4/4, taunt=True): Taunt. Deathrattle: Deal 2 damage to ALL characters.
60. `Sludge Belcher` (5, 3/5, taunt=True): Taunt. Deathrattle: Summon a 1/2 Slime with Taunt.
61. `Vilebrood Skitterer` (5, 1/3, rush=True, poisonous=True): Rush. Poisonous.
62. `Booty Bay Bodyguard` (5, 5/4, taunt=True): Taunt.
63. `Boulderfist Ogre` (6, 6/7): No card text.
64. `Stormwind Champion` (7, 6/6): Your other minions have +1/+1.
65. `Leper Gnome` (1, 2/1): Deathrattle: Deal 2 damage to the enemy hero.

**Tokens**:
66. `Sheep` (1, 1/1): Token. No card text.
67. `Spectral Spider` (1, 1/1): Token. No card text.
68. `Slime` (1, 1/2, taunt=True): Token. Taunt.
69. `Spellbender Token` (1, 1/3): Token. No card text.
70. `Ironfur Bear` (3, 3/3, taunt=True): Token. Taunt.
71. `Venom Cobra` (3, 2/3, poisonous=True): Token. Poisonous.

**Secrets (12 deterministic secrets)**:
- Mage (7): `Counterspell`, `Ice Barrier`, `Vaporize`, `Mirror Entity`, `Spellbender`, `Explosive Runes`, `Null Ward` (custom).
- Hunter (5): `Explosive Trap`, `Freezing Trap`, `Snipe`, `Bear Trap`, `Venomstrike Trap`.

**Hero Powers (3)**:
- `Fireblast` (2): Deal 1 damage to any character. (Affected by Spell Damage? NO, in Hearthstone Hero Powers are NOT affected by Spell Damage — document this in `view_rules`!)
- `Lesser Heal` (2): Restore 2 Health to any character. (Under Auchenai Soulpriest, deals 2 damage instead! Not affected by Spell Damage.)
- `Life Tap` (2): Draw a card and take 2 damage. (No target: `power`.)

### 2.2 Detailed Rules & Resolution Semantics
Document EVERY one of these in `RULES` accessible via `view_rules(topic)`:
- Topics: `turn_and_lethal`, `positioning`, `death_and_deathrattle`, `triggers_and_chains`, `auras_and_stat_swap`, `secrets`, `keywords_and_fatigue`, `deck_and_history`.
- **Attack resolution**:
  1. Check `Freezing Trap` first (triggers on ANY friendly minion attack; returns attacker to hand with `cost_mod += 2` or destroys if hand has 10 cards, cancels attack!).
  2. If target is `enemy hero`: check `Vaporize` (destroys attacker, cancels attack), `Ice Barrier` (+8 enemy armor), `Explosive Trap` (2 damage to friendly hero and all friendly minions, resolve deaths; if attacker died, attack stops!). Check secrets in the order listed in `game.secrets`.
  3. If target is an enemy minion: check `Venomstrike Trap` (summon 2/3 Venom Cobra for enemy if board < 7).
  4. If attacker is still alive and in play and attack wasn't cancelled: mark `attacks_used += 1`, deal attacker's effective Attack to target (and if target is minion, simultaneous retaliation damage from target's effective Attack to attacker; apply Poisonous if either dealt >=1 damage to a minion), run `_resolve_deaths()`.
  5. After hero attack resolves (and enemy hero is still alive, i.e., `outcome == 'ongoing'`): check `Bear Trap` (summon 3/3 Ironfur Bear with Taunt for enemy if board < 7).
- **Minion play resolution (`play hX Name [@ pos] [-> target]`)**:
  1. Pay effective mana cost (`max(0, card.cost + hand_card.cost_mod)`), remove from hand.
  2. Place minion on friendly board at `pos` (default 0 if empty), assign next `play_order`, sync auras.
  3. Resolve Battlecry (if any and target valid) + `_resolve_deaths()`.
  4. If `outcome == 'ongoing'`: trigger "after opponent plays a minion" enemy secrets in order (`Mirror Entity`, `Snipe`, `Explosive Runes`), resolving deaths after each! Note: if the played minion already died during Battlecry (rare), `Mirror Entity`/`Snipe`/`Explosive Runes` do not trigger on a dead minion. For `Explosive Runes`: if minion has Divine Shield, shield pops and excess = `max(0, 6 - minion.health)` is dealt to friendly hero; otherwise deal 6 to minion and excess `max(0, 6 - minion_hp_before)` to friendly hero!
- **Spell play resolution (`play hX Name [-> target]`)**:
  1. Pay effective spell mana cost (`max(0, card.cost + hand_card.cost_mod - num_unsilenced_friendly_sorcerers_apprentice)`), remove from hand.
  2. Check `Counterspell`: if present, reveal & remove it, log countered, STOP (spell has no effect and Wild Pyromancer does NOT trigger!).
  3. If spell targets a minion (friendly or enemy), check `Spellbender`: if present and enemy board < 7, reveal & remove it, summon a `1/3 Spellbender Token` on enemy board, redirect `target` to that token! (Note: `Mirror Shard` targets a friendly minion, so Spellbender CAN redirect it too—wait, only if Spellbender checks any minion-targeted spell, which matches real Hearthstone!).
  4. Execute spell effect (with `_resolve_deaths()` inside Defile waves and after spell effect).
  5. If `outcome == 'ongoing'`, check `Wild Pyromancer`: for each friendly unsilenced Wild Pyromancer still alive on board (in ascending `play_order`), deal 1 damage to ALL minions, then run `_resolve_deaths()`.
- **Hero Power resolution (`power [-> target]`)**:
  1. Pay 2 mana, set `power_available = False`.
  2. Check `Null Ward`: if present, reveal & remove it, give enemy +6 Armor, STOP (Hero Power is countered!).
  3. Execute Hero Power + `_resolve_deaths()`.
- **Crazed Alchemist + Aura rule**:
  - Compute minion's current effective `(eff_atk, eff_hp)`.
  - Set `base_attack = eff_hp`, `base_max_health = eff_atk`, `health = eff_atk`, `aura_hp_applied = 0` (then immediately sync auras so Stormwind/Dire Wolf/Flametongue re-apply on top!). If `eff_atk == 0`, minion dies immediately during `_resolve_deaths()`.
- **Healing + Northshire Cleric + Auchenai**:
  - `_heal(target, amount, controller_side, is_spell=False)`:
    - If `auchenai_active(controller_side)`: deal damage instead! (If `is_spell` and `controller_side == 'friendly'`, Spell Damage applies to the converted damage—exact Hearthstone rule for Auchenai + Flash Heal / Circle of Healing!)
    - Else: if target is hero, restore `min(amount, 30 - hero_health)`. If target is minion, `restored = min(amount, max_health - minion.health)`. If `restored > 0`, increase health by `restored` and trigger all unsilenced `Northshire Cleric`s on board (in ascending `play_order`, drawing 1 card for their respective controller!).
- **Minion Damage + Triggers**:
  - `_damage_minions_batch(targets_and_amounts, ...)`:
    - For simultaneous AOE (Whirlwind, Arcane Explosion, Defile wave, Pyromancer, Explosive Sheep, Abomination, Cone of Cold, Meteor, Betrayal, Explosive Trap, Circle of Healing under Auchenai):
    - Apply damage to all affected minions first (respecting Divine Shield: pops shield, 0 damage taken), record which minions took >=1 damage and which survived (`health > 0`), then fire on-damage triggers in ascending `play_order`:
      - For each `Acolyte of Pain` that took damage: controller draws 1 card.
      - For each `Grim Patron` that took damage AND has `health > 0`: summon a new 3/3 `Grim Patron` to its right if side board < 7.
      - For each living unsilenced `Frothing Berserker` on board: gain `+1 base_attack` per minion that took damage in the batch!
    - Then run `_resolve_deaths()`.
- **Fatigue (both sides)**:
  - Track `fatigue: int = 0` (friendly) and `enemy_fatigue: int = 0` (enemy), plus `deck: tuple[str, ...]` (friendly) and `enemy_deck_size: int = 0` (enemy — when enemy draws and `enemy_deck_size > 0`, decrement `enemy_deck_size` and increment `enemy_hand_size` up to 10; when `enemy_deck_size == 0`, increment `enemy_fatigue` and deal `enemy_fatigue` damage to `enemy hero` through enemy armor!).
  - This enables clean, 100% deterministic Fatigue Lethal puzzles via `Coldlight Oracle` / `Debt Collector` / enemy `Acolyte of Pain` / enemy `Loot Hoarder`!

### 2.3 Tool Schemas (`player.py`)
6 tools:
1. `view_board`: `{}` -> returns public board JSON (NO `play_order`, NO `deck_multiset`, NO secret names; includes `mana`, `hero_health`, `hero_armor`, `enemy_health`, `enemy_armor`, `hero_power`, `power_available`, `fatigue`, `enemy_fatigue`, `deck_size`, `enemy_deck_size`, `enemy_hand_size`, `secret_count`, `minions_died_this_turn`, `echo_rune_active`, `friendly_spell_damage`, `friendly` [list with `pos`, `id`, `name`, `attack`, `base_attack`, `health`, `max_health`, `ready`, `attacks_left`, `taunt`, `divine_shield`, `frozen`, `windfury`, `poisonous`, `reborn`, `silenced`, `charge`, `rush`, `spell_damage`], `enemy` [same], `hand` [`id`, `name`, `cost`, `base_cost`], `outcome`, `legal_moves`).
2. `view_history`: `{"turn": int (optional), "query": str (optional), "offset": int (optional), "limit": int (optional)}` -> returns `{"total": int, "returned": int, "events": [...]}`.
3. `card_info`: `{"name": str}` (required `name`!) -> returns exact card details for that card (NO empty-arg full-catalog dump!).
4. `search_cards`: `{"query": str (optional), "kind": str (optional), "secret_class": str (optional), "custom_only": bool (optional)}` -> searches catalog and returns compact list `[{"name", "cost", "kind", "custom"}]` (max 25 results; forces agent to call `card_info` for exact text!).
5. `view_decklist`: `{}` -> returns `{"starting_deck": dict[str, int] | None, "enemy_secret_pool": list[str], "note": str}`. (Does NOT directly give remaining deck — agent deduces remaining deck from `starting_deck` + `view_history`!)
6. `view_rules`: `{"topic": str (optional)}` -> if empty, lists all topic keys with 1-line descriptions; if topic provided, returns the exact rule text.
7. `act`: `{"move": str}` (required `move`) -> executes ONE legal move, returns `{"events": [...new history events...], "board": board(next_game)}`.

(Okay, that's 7 crisp tools: `view_board`, `view_history`, `card_info`, `search_cards`, `view_decklist`, `view_rules`, `act`. Super clean and agent-native!)

### 2.4 Testing & Verification Requirements
Before finishing:
1. Run `python3 -m unittest discover -v` — must pass 100%.
2. Run `python3 verifier.py` — `smoke01` must pass 100% of worlds, zero hidden leakage, decklist accounting invariant, and negative controls.
3. Ensure `test_player.py` includes a mocked end-to-end test of `run.py` -> `replay.py` roundtrip verification (verifying branching worlds, tool call logging, and replay passing).
