# 炉石传说部分可观测组合斩杀评测集（Hearthstone v2）

本目录为作业三个人模块（9 题，共 34 个隐藏世界），聚焦单一高难维度：**工具介导的部分可观测复杂单回合斩杀规划（Tool-Mediated Partial-Information Compositional Lethal）**。

相较于被 `deepseek-v4.1-flash (high)` 拿满 8/8 的早期 v1 原型（未纳入本仓库），v2 在以下四个方面进行了实质升级：
1. **纯工具化信息获取（对齐现代 Agent Benchmark 最佳实践）**：初始 User Prompt 仅提供简短任务简报，不内嵌场面、历史或卡牌规则；Agent 必须自主调用 7 个工具按需获取状态、历史、卡组与细则。
2. **高组合复杂度规则引擎**（`engine.py`，Python 3.10+ 标准库零依赖）：扩展至 71 张卡（含 6 张防背题沙盒原创卡 + 12 种确定性奥秘 + 3 种职业英雄技能），完整支持站位光环、亵渎链、狂野炎术师、奴隶主/暴乱狂战士、按入场序结算的亡语与死亡阶段、奥金尼治疗转伤、炼金师攻血互换、沉默、暗影步、复生、剧毒、突袭与双方疲劳斩杀。
3. **长程带噪历史与卡组手推**：每题包含 27–34 条跨 6–8 回合的真实时序对局日志（含旧奥秘与干扰时序），不直接泄露 `play_order` 或牌库剩余计数，要求 Agent 通过 `view_history` 和 `view_decklist` 自行完成奥秘排除、亡语入场序判别与残牌核算。
4. **双层形式化验证与负例对照**（`verifier.py`）：对全部 9 题、34 个隐藏世界形式化证明零隐藏信息泄漏、纯公开观测参考策略 100% 必胜、精确卡组核算、历史必要性反例与无开环固定脚本穷举证明（[full_certificate.json](full_certificate.json)）。

## 题目总览（9 题 / 34 个隐藏世界）

| 题号 | 对局 | 隐藏世界 | 参考步数 | 公共分叉 | 核心考察机制与历史推理 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `h01` | 法师 vs 法师 | 2 | 8–9 | 1 | 时序奥秘排除（`Explosive Runes` vs `Null Ward`）+ `Phase Anchor` 站位 + `Chrono Spark` + `Defile` 阶梯 + `Soul Ledger` |
| `h02` | 牧师 vs 猎人 | 2 | 10–11 | 1 | 历史亡语入场序 + `Auchenai` 死亡阶段光环 + `Echo Rune` + 猎人双奥秘（`Explosive Trap` vs `Bear Trap`） |
| `h03` | 法师 vs 法师 | 12 | 8–10 | 7 | 16 张卡组扣减 13 次抽/爆牌手推 3 残牌（6 排列）× 双奥秘（`Counterspell` vs `Ice Barrier`）+ `Debt Collector` 手牌阈值 + 疲劳斩杀 |
| `h04` | 法师 vs 猎人 | 2 | 8 | 1 | `Betrayal` 剧毒清双嘲讽 + 突袭探奥秘（`Freezing` vs `Venomstrike`）+ 站位滑移 + `Crazed Alchemist` 光环锁攻 + `Windfury` |
| `h05` | 术士 vs 法师 | 2 | 8–9 | 1 | 残牌核算 + `Counterspell` vs `Null Ward`（`Life Tap` 禁手）+ 76 血 `Frothing Berserker`/`Grim Patron`/`Wild Pyromancer` 7 格演算 |
| `h06` | 法师 vs 法师 | 4 | 6–8 | 5 | **双在场奥秘**（`Spellbender` + `Ice Barrier`/`Vaporize`）× 双牌序 + `Chrono Spark` 骗扰咒 + `Phase Anchor` 站位 + `Leper Gnome` 亡语对称 |
| `h07` | 牧师 vs 猎人 | 2 | 7–10 | 1 | `Snipe` vs `Freezing Trap` + 战吼先于狙击结算 + `Shadowstep`（回手猫头鹰 vs 回手野猪）+ 复生/剧毒/突袭过墙 |
| `h08` | 法师 vs 法师 | 2 | 6–7 | 1 | **双在场奥秘**（`Counterspell` + `Explosive Runes`/`Null Ward`）+ 历史亡语入场序防致命疲劳 + `Defile` 后置 `Phase Anchor` |
| `h09` | 法师 vs 法师 | 6 | 8–10 | 7 | **全 6 张防背题自定义沙盒卡起手** + 17 张卡组手推 3 残牌（3 排列）× 双奥秘（`Explosive Runes` vs `Null Ward`）+ `Mirror Shard` 复制麻风侏儒 |

## 可选题组 · [历史推理十题](history/README.md)

[HX01–HX10](history/README.md) 包含 **10 道题、39 份公开历史、117 条路径**。同一题的初始盘面和本回合反馈一致，改变此前回合的记录，检验 Agent 能否根据证据调整策略。例如 [HX07](history/HX07.md) 中，抽到火球术可以直接获胜，抽到沉默则需要回查两只自爆绵羊的入场顺序。

```bash
python3 player.py HX07
python3 verifier.py --history
python3 -m unittest test_history -v
```

运行模型时通过 `run.py --puzzles` 显式选择 HX 题号。[题目索引、完整命令与评分方法](history/README.md) 包含逐题的历史遮蔽结果。默认运行、原版证书和已有基线仍覆盖 h01–h09 共 9 题、34 个隐藏世界。

## 工具接口（`player.py`）

1. `view_board()`：查看当前场面（含站位 `pos`、不含隐藏 `play_order`/`deck`/`secrets`）、手牌与精确 `legal_moves`。
2. `view_history(turn, query, offset, limit)`：按回合/关键词/分页检索跨回合公开对局日志。
3. `card_info(name)`：按准确英文卡名查询单张卡牌/奥秘/衍生物/英雄技能细则（禁止一键倾倒全库）。
4. `search_cards(query, kind, secret_class, custom_only)`：轻量检索卡池目录（仅返回名称、费用、类别与自定义标记）。
5. `view_decklist()`：返回己方初始完整卡组构筑与对手职业奥秘池（残牌需结合历史自行推算）。
6. `view_rules(topic)`：查阅 8 个主题的确定性沙盒结算细则。
7. `act(move)`：执行单步合法操作，返回本步新增公开事件与更新场面。

## 运行环境与复现命令

- **依赖**：Python 3.10+，仅使用标准库，无需安装任何第三方包。
- **凭证**：实跑基线需在环境变量或 `~/.llmenv` 中配置 `OPENCODE_GO_API_KEY`。

```bash
# 1. 运行核心单元测试、陷阱测试与负例测试
python3 -m unittest test_engine test_player test_puzzles.TrapTests test_puzzles.NegativeControlTests -v

# 2. 生成并核验全部 9 题的形式化证明证书（约 6–7 分钟，含穷举无开环证明）
python3 verifier.py > full_certificate.json

# 3. 人工交互试玩任意一道题
python3 player.py h01

# 4. 实跑 deepseek-v4.1-flash (high) 全量 9 题基线（输出目录须为新目录）
python3 run.py --out runs/my-baseline --workers 3

# 5. 离线回放核验所有轨迹与汇总分数（零网络依赖）
python3 replay.py runs/full-ds41-native
python3 replay.py runs/full-ds41-v1
python3 replay.py runs/calibration-ds41-v2
```

完整基线实验分析见 [基线记录.md](基线记录.md)。
