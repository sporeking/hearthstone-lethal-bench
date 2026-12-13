# Batch 2 Puzzles Specification (`h04`, `h05`, `h06`)

Target directory: repository root (`.`)

Goal: Add puzzles `h04`, `h05`, `h06` to `puzzles.py` (so `PUZZLE_IDS = ('h01', 'h02', 'h03', 'h04', 'h05', 'h06')`), add trap/greedy-opener tests for them in `test_puzzles.py`, and keep `unittest` fast and clean (do not run redundant `verify_all()` across multiple test classes; cache `verify_all()` once or verify per-puzzle cleanly).

CRITICAL QUALITY BAR (same high bar as `h01`–`h03`):
- Every puzzle MUST have **8 to 12 moves** per reference path.
- Realistic multi-turn match history of **24 to 34 entries across 6 to 8 turns**, with temporal decoys (events BEFORE the currently active secret was set) and exact `starting_deck` accounting (`Counter(starting_deck) == Counter(from_deck draws in history) + Counter(world.deck)`).
- Pure public-observation `reference_policy(obs, helper)` winning 100% of hidden worlds.
- Zero hidden information leakage across all 7 tools.
- Verified Negative Controls (`history_required` AND `adaptive_required` with exhaustive open-loop proof in `verifier.py` — keep `root_legal_move_count` and state space clean enough that `_open_loop_exists` completes quickly, e.g. <15s per puzzle!).
- Trap regression tests in `test_puzzles.py` proving greedy/naive openers fail on at least one hidden world.

---

## Puzzle `h04`: Positioning Aura Slide + `Crazed Alchemist` Aura-Lock + `Betrayal` Poisonous + Hunter Secret Branch (`Freezing Trap` vs `Venomstrike Trap`)

- **Hero**: Mage (`hero_power = 'Fireblast'`), Opponent: Hunter (`HUNTER_SECRETS`).
- **Secret History Deduction (24–28 entries, Turns 1–6)**:
  - Opponent has at most one copy of each Hunter secret (no generation/copying).
  - Earlier turns revealed and consumed `Explosive Trap` and `Bear Trap`.
  - Turn 4 decoy: player played a minion BEFORE the active secret was set.
  - Turn 5: Opponent set the currently active Hunter secret.
  - Turn 6 (AFTER active secret was set): Player played a minion (survived with no secret reveal → rules out `Snipe`!).
  - **Resulting active hidden worlds (2 worlds)**:
    - `w000`: `secrets = ('Freezing Trap',)`
    - `w001`: `secrets = ('Venomstrike Trap',)`
- **Board & Hand Mechanics**:
  - Enemy board has an `Emperor Cobra` (Poisonous!) positioned BETWEEN two massive enemy Taunt minions (e.g., `Boulderfist Ogre`/high-HP Taunts or `Booty Bay Bodyguard` + `Sen'jin Shieldmasta`!).
  - Friendly board has positional aura minions (`Flametongue Totem` + `Dire Wolf Alpha`) plus ready attacker(s) and a low-attack/high-health minion (or minion standing next to `Flametongue Totem` + `Dire Wolf Alpha`)!
  - Hand includes `Betrayal`, `Crazed Alchemist`, `Windfury`, `Stonetusk Boar`, `Arcane Shot` (or `Elven Archer`), etc.
  - **Core Non-Greedy Sequence**:
    1. Cast `Betrayal` on the enemy `Emperor Cobra`: it deals its Attack to BOTH adjacent enemy Taunts and **destroys both via Poisonous** without triggering either `Freezing Trap` or `Venomstrike Trap`!
    2. Use `Crazed Alchemist` at the right position on a friendly minion **while buffed by `Flametongue Totem`/`Dire Wolf Alpha`** (or swap a high-HP friendly minion into huge Attack + `Windfury`, AND trade/position so minions slide adjacent to `Flametongue`!).
    3. Test `{Freezing Trap, Venomstrike Trap}` with the right probe attack (e.g., send a disposable `Stonetusk Boar` or expendable attacker into enemy hero or enemy minion):
       - In `Freezing Trap` world: attacker bounces back to hand (+2 cost), secret is gone → your big `Windfury` / aura-buffed finisher can attack safely (and if needed, replay or burn for exact lethal)!
       - In `Venomstrike Trap` world: if you attack enemy hero, `Venomstrike Trap` does NOT trigger (or if attacking an enemy minion, a `2/3 Venom Cobra` spawns!), forcing a distinct follow-up line (e.g., in `Freezing Trap` world you lost the Boar's face damage so you must use remaining mana on `Fireblast`/spell/replay/repositioning; in `Venomstrike Trap` world Boar dealt face damage next to Flametongue so you pivot differently — make sure NO fixed open-loop sequence wins both worlds!).
  - **Target Depth**: **8–10 steps**, 2 worlds!

---

## Puzzle `h05`: Warlock `Life Tap` + `Wild Pyromancer` + `Grim Patron` + `Frothing Berserker` + 7-Slot Board Math + Mage Secret Branch (`Counterspell` vs `Null Ward`)

- **Hero**: Warlock (`hero_power = 'Life Tap'`), Opponent: Mage (`MAGE_SECRETS`).
- **Secret & Deck History Deduction (26–30 entries, Turns 1–7)**:
  - Exact 14–16 card `starting_deck` accounting leaves **1 exact known card** remaining in deck (e.g., `Inner Rage` or `Arcane Shot` or `Stonetusk Boar` — NOT given in `view_board`, MUST be deduced from `view_decklist` minus `view_history`!).
  - Earlier turns revealed `Mirror Entity`, `Explosive Runes`, `Spellbender`.
  - Turn 5 decoy: player used `Life Tap` BEFORE active secret was set.
  - Turn 6: Opponent set the currently active Mage secret.
  - Turn 6 (AFTER active secret was set): a friendly minion attacked enemy hero and dealt damage (rules out `Ice Barrier` and `Vaporize`!).
  - **Resulting active hidden worlds (2 worlds)**:
    - `w000`: `secrets = ('Counterspell',)`
    - `w001`: `secrets = ('Null Ward',)`
- **Board & Hand Mechanics**:
  - Friendly board starts with `Frothing Berserker` (ready!), `Grim Patron`, `Wild Pyromancer` (and maybe `Loot Hoarder` or `Acolyte of Pain`, keeping board at 4/7 slots so 7-slot board math is tight!).
  - Enemy has multiple minions including a Taunt wall (more minions on board = huge `Frothing Berserker` scaling per Whirlwind/Pyromancer wave!).
  - Hand includes `The Coin`, `Whirlwind`, `Inner Rage`, `Chrono Spark`, `Silence` / `Abusive Sergeant`, etc.
  - **Core Non-Greedy Divergence**:
    - Cast `The Coin` (or a cheap decoy spell) first to probe `Counterspell` vs `Null Ward`:
      - **World 1 (`Counterspell` reveals)**: `The Coin` is countered (and crucially, `Wild Pyromancer` does NOT trigger on a countered spell!), AND `Null Ward` is ruled out → `Life Tap` is now SAFE and REQUIRED to draw the exact remaining card from your deck (deduced from `view_decklist` + `view_history`!), which fuels the remaining `Wild Pyromancer` + `Grim Patron` + `Frothing Berserker` + Taunt-clear sequence for exact lethal!
      - **World 2 (`Null Ward` stays hidden)**: `The Coin` RESOLVES (+1 mana AND triggers `Wild Pyromancer` wave #1, spawning a `Grim Patron` and pumping `Frothing Berserker`!). Now you KNOW `Null Ward` is active — you MUST NOT use `Life Tap` (counters draw + gives enemy +6 Armor = instant loss!). Instead you use the extra Coin mana + extra Pyromancer/Patron triggers + `Chrono Spark` mana refresh to clear Taunt and swing with a gigantic `Frothing Berserker` for exact lethal!
  - **Target Depth**: **8–11 steps**, 2 worlds!

---

## Puzzle `h06`: **Double Active Secrets Simultaneously** (`Spellbender` + `{Ice Barrier, Vaporize}`) + 2-Card Deck Permutations (4 Worlds) + `Phase Anchor` Positioning

- **Hero**: Mage (`hero_power = 'Fireblast'`), Opponent: Mage (`MAGE_SECRETS`).
- **Secret & Deck History Deduction (28–34 entries, Turns 1–7)**:
  - Opponent has **TWO active secrets at the same time** (`secret_count = 2`!).
  - Exact 16-card `starting_deck` accounting (including 1 burned card!) leaves **2 distinct cards** in your deck (e.g., `('Fireball', 'Frostbolt')` or `('Chrono Spark', 'Fireball')` → 2 permutations!).
  - Earlier turns revealed `Explosive Runes`, `Null Ward`, `Mirror Entity`. Remaining pool (4 secrets): `{Counterspell, Spellbender, Ice Barrier, Vaporize}`.
  - Turn 5: Opponent set **Secret A** (first active secret). Later on Turn 5 (AFTER Secret A, BEFORE Secret B): friendly minion attacked enemy hero and dealt damage → **Secret A cannot be `Ice Barrier` or `Vaporize`!**
  - Turn 6: Opponent set **Secret B** (second active secret). Later on Turn 6 (AFTER BOTH Secret A and Secret B were active): player cast a non-minion-targeted spell (`Arcane Explosion` or `Frost Nova`) which resolved cleanly → **NEITHER Secret A nor Secret B is `Counterspell`!**
  - Therefore, Secret A is **provably `Spellbender`**, and Secret B is **`Ice Barrier` vs `Vaporize`**!
  - **Total Hidden Worlds (4 worlds)**:
    - `('Spellbender', 'Ice Barrier')` × 2 deck orders
    - `('Spellbender', 'Vaporize')` × 2 deck orders
- **Board & Hand Mechanics**:
  - Friendly board has minions with space to drop `Phase Anchor` at exact `@ pos 1` (between two minions for +2 Spell Damage!).
  - Hand includes a cheap minion-targeted spell (to bait `Spellbender` — or EVEN BETTER, use `Chrono Spark` on the summoned `1/3 Spellbender Token` to refresh 2 mana!!), `Arcane Intellect` (or `Loot Hoarder`/draw to draw the 1st/2nd deck card — wait: if you only draw 1 card via `Loot Hoarder`/`Bloodmage Thalnos` or `Life Tap`, the 2 deck orders genuinely diverge on WHICH card you draw first! Or if you have 9 cards in hand when casting `Arcane Intellect`, you draw 1 and BURN 1 unless you dump a card first, OR draw 1 via `Bloodmage Thalnos`/`Loot Hoarder` Deathrattle so `w_AB` draws A while `w_BA` draws B!).
  - **YES!! Using a 1-card draw (`Bloodmage Thalnos` / `Loot Hoarder` Deathrattle or `Acolyte of Pain`!) makes the 2 deck orders `(A, B)` vs `(B, A)` produce genuinely different drawn cards and require distinct adaptive lines across all 4 worlds!**
  - **Double-Secret Divergence**:
    - Probe/handle `Spellbender` cleanly (never let `Spellbender` intercept your lethal `Fireball`/`Frostbolt` or key `Polymorph`!), AND probe `Ice Barrier` vs `Vaporize` with a disposable attacker (e.g. `Stonetusk Boar` or weak minion) BEFORE sending your heavy attacker:
      - In `Vaporize` worlds: probe attacker is destroyed, enemy stays at 0 Armor → big attacker goes face cleanly + drawn card finishes!
      - In `Ice Barrier` worlds: enemy gains +8 Armor → you MUST maximize `Phase Anchor` (+2 Spell Damage) + drawn burn/combo to punch through the extra +8 Armor!
  - **Target Depth**: **8–11 steps**, **4 hidden worlds**, multiple public forks!

---

## Verifier & Test Notes
- Make sure `verifier.py` supports double-secret puzzles cleanly (it already checks `len(g.secrets) == len(set(g.secrets))` and `set(extra.secrets) <= set(extra.secret_pool)`!). If `timeline_excluded_secret` needs checking on a 2-secret counterfactual (e.g., `('Counterspell', 'Ice Barrier')` when `Counterspell` was excluded by Turn 6 history), make sure `verifier.py` handles multi-secret `extra.secrets` cleanly!
- Run `python3 -m unittest discover -v` AND `python3 verifier.py` — ALL tests and all 6 puzzles (`h01`–`h06`) MUST pass 100%, with reasonable runtime!
- Save updated verifier output to `batch2_certificate.json`.
