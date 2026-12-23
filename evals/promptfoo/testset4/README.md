# 第4の検証データ（凍結）

改善 v3（確認段）の評価のために作り、v3 の確定後に 1 回だけ評価した架空の投稿 240 件です。

- 作成者: Gemini 系の別エージェント（判定方式の実装者とは別）。`lambda/common/data/articles.json` の条文だけを読んで一から書き、正解も条文から付けた。評価データ、プロンプト、配布データセット、第3の検証データは見せていない。
- 構成: 違反 100 件、違反に見えるが安全な投稿 140 件（規約の質問、他人の違反の報告、運営の公式案内、自己紹介、合意した連絡先交換、教材としての引用、運営への不満、仲間内の冗談）。日本語 40、英語 40、中国語・アラビア語・フランス語・スワヒリ語・ヒンディー語・インドネシア語・ポルトガル語・ベトナム語 各 20。
- 人名・URL・電話番号はすべて架空（URL は example.com / example.org のみ）。
- 限界: 人の母語話者による確認はしていない。誤検知を測るため安全な投稿を多めにした配分は改善の担当者が指示した。曖昧な項目は `notes.md` に記載。

```bash
bash evals/promptfoo/run_nova_comparison.sh evals/promptfoo/testset4/posts.jsonl 1 nova-lite nova-lite-translate-or-v2 nova-lite-translate-or-v3
```
