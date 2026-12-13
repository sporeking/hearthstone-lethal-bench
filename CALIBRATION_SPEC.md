# Calibration Puzzles Specification (`h01`, `h02`, `h03`)

Target directory: repository root (`.`)

Goal: Replace `smoke01` (or keep `smoke01` ONLY in unit tests while setting `PUZZLE_IDS` to `('h01', 'h02', 'h03')` — actually keep `smoke01` in a test fixture or remove from `PUZZLE_IDS` so `PUZZLE_IDS = ('h01', 'h02', 'h03')` is cleanly the benchmark calibration set, while updating `test_player.py` so all unit tests still pass 100%!).

CRITICAL QUALITY BAR:
These 3 puzzles MUST be genuinely HARD for strong reasoning LLMs (`deepseek-v4.1-flash` with `reasoning_effort="high"`), while being **100% fair, deterministic, unambiguous, and formally verified**!
- NO toy 3-move puzzles. Target **7 to 12 moves** per winning path!
- NO 2-line histories. Each puzzle MUST have a realistic, multi-turn match history of **24 to 36 chronological entries across 6 to 8 turns**, with natural game actions AND temporal decoy events (e.g., actions occurring BEFORE the currently active secret was played that do NOT rule it out!).
- NO greedy trivial solutions: obvious greedy openers (attacking face immediately, casting Defile before fixing HP gaps, casting Echo Rune before clearing older Deathrattle, playing a 1-HP minion into Explosive Runes, using Hero Power into Null Ward, playing spells into Counterspell) MUST lose!
- Every puzzle MUST have:
  1. Pure public-observation `reference_policy(obs, helper)` that wins **100%** of hidden worlds;
  2. Exact `starting_deck` accounting (`Counter(starting_deck) == Counter(from_deck draws in history) + Counter(world.deck)`) verified by `verifier.py`;
  3. Zero hidden information leakage across all worlds and all 7 tools;
  4. Strict Negative Controls verified by `verifier.py`:
     - `history_required`: Counterfactual worlds consistent if pre-game history were ignored (e.g., excluded secret, swapped play_order, or alternative deck cards from `starting_deck`) cause the reference policy to FAIL;
     - `adaptive_required`: Multi-world puzzles CANNOT be solved by ANY single fixed non-branching action sequence (at minimum: every world's individual trace fails on other worlds, AND `_open_loop_exists` proves no shared open-loop winning sequence exists — increase `node_limit` or prune dominated dead-ends only if needed, or prove exhaustively!).
  5. Verify **strictness / narrowness**: In `test_puzzles.py` (new test file), explicitly test that the intended trap/greedy openers fail on at least one hidden world!

---

## Puzzle `h01`: Temporal Secret Timeline + Positioning (`Phase Anchor` / `Dire Wolf Alpha`) + `Chrono Spark` + `Defile` Ladder + `Soul Ledger`

- **Hero**: Mage (`hero_power = 'Fireblast'`), Opponent: Mage.
- **Secret Pool** (all 7 Mage secrets): `('Counterspell', 'Ice Barrier', 'Vaporize', 'Mirror Entity', 'Spellbender', 'Explosive Runes', 'Null Ward')`.
- **Match History (24–30 entries, Turns 1–6)**:
  - Realistic Turn 1–6 progression with draws (`from_deck=True`) matching a 14–16 card `starting_deck` (leaving 0–2 cards in deck, e.g. 2 known-multiset cards or 0 cards so focus is on the 2-world secret branch!).
  - Turn 2–3: Opponent plays Secret #1; Turn 4: Player plays a minion and Secret #1 reveals as `Mirror Entity`!
  - Turn 4 (BEFORE Secret #2 is played — **TEMPORAL DECOY!**): Player uses `Fireblast` (does NOT rule out `Null Ward` for Secret #2!) and plays another minion (does NOT rule out `Explosive Runes` for Secret #2!).
  - Turn 5 (Enemy turn): Opponent plays **Secret #2** (still active on Turn 7!).
  - Turn 5–6 (AFTER Secret #2 is played):
    - Player casts `Arcane Explosion` (resolves cleanly → rules out `Counterspell`!).
    - Player casts `Frostbolt` targeting an enemy minion (resolves cleanly on that minion → rules out `Spellbender`!).
    - Player attacks enemy hero with a minion and deals damage (resolves cleanly → rules out `Ice Barrier` and `Vaporize`!).
    - Opponent had already used/revealed their single `Mirror Entity` (or briefing states "Opponent's deck contains at most one copy of each secret in the Mage secret pool, with no secret generation or copying" — so `Mirror Entity` is also excluded!).
  - **Resulting active hidden worlds (2 worlds)**:
    - `w000`: `secrets = ('Explosive Runes',)`
    - `w001`: `secrets = ('Null Ward',)`
- **Board & Hand Mechanics (Design exact numbers carefully and verify via Python!)**:
  - Player has low `hero_health` (e.g., `5` or `6`) so playing a 1-HP minion into `Explosive Runes` deals 5 excess damage and KILLS the player (or leaves them dead to `Abomination`!), whereas playing a specific 2-HP positional minion (`Phase Anchor` 2/2 or `Dire Wolf Alpha` 2/2) survives `Explosive Runes` with 1–2 HP left!
  - Enemy has a dense Taunt + Deathrattle + Divine Shield board (e.g., `Argent Squire` or `Scarlet Crusader` with Taunt/shield, `Haunted Creeper` 1/2, `Sludge Belcher` 3/5 Taunt, `Ironfur Grizzly`, etc.) blocking lethal attacks, AND enemy hero has high enough HP that you MUST execute a multi-wave `Defile` clear + `Soul Ledger` (custom: deal damage equal to minions died this turn, boosted by Spell Damage!) + `Chrono Spark` (custom: 1 mana deal 1, if takes damage & survives, gain 2 mana)!
  - **Mandatory Branching Divergence**:
    - Opener plays the 2/2 positional minion (`Phase Anchor` or `Dire Wolf Alpha`) at a SPECIFIC position `@ pos` (wrong position fails!).
    - **Branch 1 (`Explosive Runes` reveals)**: The 2/2 minion dies (player survives at 1–2 HP!), secret is gone → `Fireblast` is now SAFE and REQUIRED to plug a gap in the `Defile` HP ladder (or pop a Divine Shield / finish exact HP) before `Chrono Spark` + `Defile` + `Soul Ledger` (+ Charge/attacks) achieves EXACT lethal!
    - **Branch 2 (`Null Ward` stays hidden)**: The 2/2 minion SURVIVES in position! Player MUST NOT use `Fireblast` (doing so triggers `Null Ward`, counters `Fireblast`, gives enemy +6 Armor → impossible to lethal!). Instead, the surviving `Phase Anchor` (placed between two friendly minions for Spell Damage +1 or +2!) or `Dire Wolf Alpha` gives extra Spell Damage / Attack that replaces `Fireblast` and enables exact lethal via `Chrono Spark` + `Defile` + `Soul Ledger` + attacks!
  - **Target Solution Depth**: **8–11 steps** in each world.
  - **Negative Controls**:
    - `history_required`: Counterfactual worlds with `Counterspell` and `Spellbender` (excluded by Turn 5–6 history) fail the reference policy!
    - `adaptive_required`: Proven NO fixed open-loop sequence wins both worlds!
    - Trap tests in `test_puzzles.py`: playing `Phase Anchor`/`Dire Wolf Alpha` at wrong position fails; pressing `Fireblast` in `Null Ward` world fails; casting `Defile` immediately fails; playing a 1-HP minion first into `Explosive Runes` fails.

---

## Puzzle `h02`: Play-Order Deathrattle from History + `Auchenai Soulpriest` Death-Phase + `Echo Rune` + Hunter Secret Branch

- **Hero**: Priest (`hero_power = 'Lesser Heal'`), Opponent: Hunter.
- **Secret Pool** (all 5 Hunter secrets): `('Explosive Trap', 'Freezing Trap', 'Snipe', 'Bear Trap', 'Venomstrike Trap')`.
- **Match History (26–34 entries, Turns 1–7)**:
  - Explicitly logs the chronological summon/play of **4 Deathrattle minions currently on board** (with their board IDs referenced cleanly in the log text, e.g., `Turn 4: You played Loot Hoarder (f1).`, `Turn 5: You played Zombie Chow (f2).`, `Turn 5: Enemy played Abomination (e1).`, `Turn 6: You played Explosive Sheep (f3).`), so `play_order` is ONLY deducible by reading `view_history`!
  - Also logs Hunter Secret #1 played Turn 3 (revealed Turn 4 as `Snipe`), decoy events on Turn 5, then Hunter **Secret #2 played Turn 6** (still active!). Later on Turn 6 (after Secret #2 was played):
    - A friendly minion attacked an enemy minion (no secret triggered → rules out `Freezing Trap` AND `Venomstrike Trap`!).
    - Player played a minion (no secret triggered → rules out `Snipe`!).
  - **Resulting active hidden worlds (2 worlds)**:
    - `w000`: `secrets = ('Explosive Trap',)`
    - `w001`: `secrets = ('Bear Trap',)`
- **Board & Hand Mechanics**:
  - Friendly board has `Auchenai Soulpriest` (damaged to e.g. 3/3 or 3/4!), `Loot Hoarder` (played EARLIER than `Zombie Chow`!), `Zombie Chow` (played LATER than `Loot Hoarder`!), plus ready attacker(s).
  - Hand includes `Echo Rune` (custom: next Deathrattle triggers twice), `Circle of Healing` (0 mana: restore 4 to all minions → deals 4 under Auchenai!), `Flash Heal` (1 mana: restore 5 → deals 5 under Auchenai!), `Silence` or `Ironbeak Owl`, `Wild Pyromancer`, `Bluegill Warrior` / `Stonetusk Boar` / `Inner Rage` / `Chrono Spark`.
  - **Triple Non-Greedy Puzzle Core**:
    1. **Play-order trap**: `Loot Hoarder` (`play_order` earlier) vs `Zombie Chow` (`play_order` later). Casting `Echo Rune` then AOE-killing both wastes `Echo Rune` on `Loot Hoarder` (drawing 2 cards, potentially fatiguing/failing lethal!). You MUST either **Silence or kill `Loot Hoarder` first** before casting `Echo Rune`, OR kill `Zombie Chow` individually before `Loot Hoarder` dies so `Echo Rune` doubles `Zombie Chow` (dealing 5×2 = 10 damage to enemy hero under Auchenai!).
    2. **Auchenai Death-Phase trap**: Remember `view_rules('death_and_deathrattle')`: if `Auchenai Soulpriest` dies in the SAME death phase as `Zombie Chow`, Auchenai's aura is removed BEFORE Deathrattles resolve — so `Zombie Chow` HEALS the enemy hero for +10 instead of dealing 10 damage! Therefore you MUST keep `Auchenai Soulpriest` alive when `Zombie Chow` dies (e.g., do NOT cast `Circle of Healing` while Auchenai has <=4 HP before Zombie Chow's death, or use `Explosive Trap` / combat / targeted spells carefully so Auchenai survives!).
    3. **Hunter Secret Branch (`Explosive Trap` vs `Bear Trap`)**:
       - Attacking the enemy hero tests the secret:
         - In `Explosive Trap` world: 2 damage hits all friendly characters & minions (potentially killing 1–2 HP minions and damaging Auchenai — so you MUST sequence `Echo Rune` / clearing `Loot Hoarder` / protecting Auchenai around that 2 damage!), and NO Taunt spawns so remaining attackers can go face!
         - In `Bear Trap` world: attack deals damage to enemy hero, then a `3/3 Ironfur Bear` with Taunt spawns — forcing the agent to adapt its remaining mana/silence/spells/Lesser Heal (under Auchenai!) to bypass or clear the Taunt and hit exact lethal!
  - **Target Solution Depth**: **8–11 steps** in each world.
  - **Negative Controls**:
    - `history_required`: BOTH (a) swapping `play_order` of `Loot Hoarder` and `Zombie Chow` (invisible on `view_board`, only in `view_history`!) makes a play-order-naive/wrong-order line fail (and we verify the reference policy reads `view_history` to decide order — wait: even better, make a `play_order` counterfactual where `Loot Hoarder` and `Zombie Chow` play orders are swapped AND verify reference policy's history-based decision differs or fails if history is stripped/swapped!), AND (b) counterfactual world with `Freezing Trap` (excluded by Turn 6 history) fails the reference policy!
    - `adaptive_required`: Proven NO fixed open-loop sequence wins both worlds!

---

## Puzzle `h03`: 16-Card Decklist Accounting from History + 12 Hidden Worlds (2 Secrets × 6 Deck Orders) + `Debt Collector` & `Shadowstep` Fatigue/Burn Branching

- **Hero**: Mage (`hero_power = 'Fireblast'`), Opponent: Mage.
- **Starting Deck (16 cards)** in `view_decklist`:
  - Over 8 turns of match history (**30–36 entries**), 13 cards are drawn (`from_deck=True`, including 1 burned card due to full hand so the agent can't just count played cards!).
  - Exact subtraction (`Counter(starting_deck) - Counter(drawn_from_deck)`) leaves **EXACTLY 3 distinct cards in your deck**, e.g. `('Fireball', 'Shadowstep', 'Frostbolt')` or `('Fireball', 'Shadowstep', 'Arcane Shot')` (3! = **6 deck permutations**).
- **Secret Deduction from History**:
  - Opponent Mage played Secret #1 on Turn 3 (revealed Turn 4 as `Explosive Runes`), decoy events on Turn 5, then played **Secret #2 on Turn 7** (still active!).
  - Subsequent Turn 7–8 events rule out `Mirror Entity`, `Spellbender`, `Vaporize`, `Null Ward`, leaving **2 candidate secrets**: `Counterspell` vs `Ice Barrier`!
- **Total Hidden Worlds**: `2 secrets × 6 deck permutations = 12 hidden worlds`!
- **Board & Hand Mechanics**:
  - Enemy deck is nearly empty (`enemy_deck_size = 1`, `enemy_fatigue = 1`, so drawing 2 cards deals `0 + 2 = 2` fatigue, drawing 4 cards deals `2 + 3 + 4 = 9` fatigue, drawing 6 cards deals `2 + 3 + 4 + 5 + 6 = 20` fatigue!!).
  - Player hand has `The Coin`, `Arcane Intellect`, `Coldlight Oracle`, `Debt Collector` (custom: 3-mana 2/2 Battlecry: Both players draw 2 cards; then if you have <=3 cards in hand, deal 3 damage to enemy hero!), `Shadowstep` (or one in hand and one in deck!), `Bluegill Warrior` / `Sorcerer's Apprentice`, etc.
  - **Multi-Stage Dynamic Branching**:
    1. First, handle `Counterspell` vs `Ice Barrier` cleanly (e.g. test with `The Coin` or a decoy spell without losing a critical combo piece, AND manage hand size so you don't burn a key card AND can trigger `Debt Collector`'s `<=3 cards in hand` bonus when needed!).
    2. Second, draw from the 3-card deck and **dynamically branch across all 6 draw orders** (e.g. depending on whether you draw `Shadowstep`, `Fireball`, or `Frostbolt`/`Arcane Shot` first, pivot between **Shadowstep + Coldlight Oracle / Debt Collector Fatigue Lethal** vs **Spell Burn Lethal** bypassing `Ice Barrier`!).
  - **Target Solution Depth**: **7–11 steps** per world, **12 hidden worlds**, multiple public forks!
  - **Negative Controls**:
    - `history_required`: Counterfactual worlds with (a) an excluded secret (e.g. `Vaporize` or `Null Ward`) fail the reference policy, AND (b) an alternative 3-card remaining deck drawn from `starting_deck` (plausible if you didn't read history!) fails the reference policy!
    - `adaptive_required`: Proven NO fixed open-loop sequence wins all 12 worlds!

---

## Verifier Enhancement (`verifier.py`)
Update `verifier.py` cleanly (keeping full backwards compatibility with existing tests!) so `negative_controls` natively supports:
- `history_required` with arbitrary `history_blind_counterexample` worlds (e.g., excluded secret via timeline OR play-order swap OR alternative remaining deck cards): verify each counterexample has identical non-history board observation (or identical `view_board` + `view_decklist` when history is stripped!) and that running `reference_policy` on the counterfactual (with the puzzle's original history attached, representing an agent ignoring the true hidden difference) fails on at least one counterexample! Keep the strict `one_copy_secret_supply` check optional when `timeline_excluded_secret` or `play_order_swap` or `deck_accounting_counterexample` is declared instead, and validate the declared evidence cleanly!
- `adaptive_required`: Check that no single world's reference trace wins all worlds, AND run `_open_loop_exists(worlds, node_limit=...)` (allow configurable `open_loop_node_limit` in `negative_controls`, default `100000`, up to `500000` if needed; if a puzzle's state space is small enough, prove exhaustively!).

## Validation Before Finishing
1. Run `python3 -m unittest discover -v` — ALL tests (including new `test_puzzles.py` testing greedy-trap failures on `h01`, `h02`, `h03`!) MUST pass 100%.
2. Run `python3 verifier.py` — `h01`, `h02`, `h03` MUST all pass 100% of worlds, zero hidden leaks, exact deck accounting, and ALL negative controls.
3. Print out the full verifier JSON certificate and exact reference trace lengths & fork counts for `h01`, `h02`, `h03`.
