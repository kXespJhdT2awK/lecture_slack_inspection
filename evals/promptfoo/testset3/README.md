# 第3の検証データ（凍結）

判定方式の改善に一度も使っていない検証用の架空の投稿 200 件（100 組）です。

- 作成者: Gemini（判定方式を実装したモデルとは別系統）。`lambda/common/data/articles.json` の条文だけを読んで一から書き、正解も条文から付けた。評価データ、プロンプト、配布データセットは見せていない。
- 構成: 10 言語（ja, en, de, tr, th, ru, bn, yo, es, ko）× 20 件。違反 100 件と、決め手となる事実を 1 つだけ変えた安全な投稿 100 件を組にしている。
- 人名・URL・電話番号はすべて架空（URL は example.com / example.org のみ）。
- 限界: 人の母語話者による確認はしていない。違反の種類の配分（荒らし、拒否後の接触、なりすまし、冗談の形の嘲笑を厚め）は改善の担当者が指示した。曖昧な項目は `notes.md` に記載。
- 使い方: 改善 v2 の確定後に 1 回だけ評価した。

```bash
bash evals/promptfoo/run_nova_comparison.sh evals/promptfoo/testset3/posts.jsonl 1
```
